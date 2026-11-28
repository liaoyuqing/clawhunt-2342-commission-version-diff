"""Resolve the caller's tenant from a signed bearer token.

This module is the documented integration point with the platform's admin
authentication layer. A request must carry ``Authorization: Bearer <token>``,
where the token is ``<base64url(payload)>.<base64url(HMAC-SHA256(secret, payload))>``.
The payload names the signed-in admin (``sub``), their organisation, an optional
site and an expiry.

The tenant a request runs as is therefore never taken from a plain client
header: it is taken from a payload the caller cannot forge without the signing
key, which is read from the environment (``AUTH_TOKEN_SECRET``). An expired or
tampered token is a 401, and a token without an org is a 401 as well - nothing
falls back to an unscoped or default tenant.

In production the platform's identity service mints the same token; only this
module changes when the real issuer is wired in, because every query in the
service layer is filtered by the TenantContext returned here.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass

from fastapi import Header, HTTPException

from app.core.config import get_settings

# Tenant ids are opaque slugs, never free text: refuse anything that could be
# used to smuggle SQL-ish payloads. The real identity service only ever issues
# slugs, so the check is a cheap belt on top of the parameterised queries.
_TENANT_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


@dataclass(frozen=True)
class TenantContext:
    """The tenant (and admin) a request runs as."""

    org_id: str
    site_id: str | None = None
    subject: str | None = None


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def _sign(body: str, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return _b64encode(digest)


def issue_token(payload: dict, secret: str) -> str:
    """Mint a token. Used by the demo seeder and by the platform identity service."""
    body = _b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    return f"{body}.{_sign(body, secret)}"


def decode_token(token: str, secret: str) -> dict:
    """Verify a token and return its payload, or raise ValueError."""
    parts = token.split(".")
    if len(parts) != 2:
        raise ValueError("token 结构非法")
    body, signature = parts
    if not body or not signature:
        raise ValueError("token 结构非法")
    if not hmac.compare_digest(signature, _sign(body, secret)):
        raise ValueError("签名无效")
    try:
        payload = json.loads(_b64decode(body))
    except (binascii.Error, ValueError, UnicodeDecodeError) as exc:
        raise ValueError("载荷非法") from exc
    if not isinstance(payload, dict):
        raise ValueError("载荷非法")
    expires_at = payload.get("exp")
    if expires_at is not None:
        try:
            expired = float(expires_at) < time.time()
        except (TypeError, ValueError) as exc:
            raise ValueError("过期时间非法") from exc
        if expired:
            raise ValueError("token 已过期")
    return payload


def get_tenant_context(
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> TenantContext:
    """Verify the bearer token and turn it into the caller's tenant.

    Missing, malformed, unsigned, tampered and expired tokens are all 401: no
    header value can put the request into a tenant, so a caller cannot reach
    another organisation's rule tables or collection just by naming it.
    """
    header = (authorization or "").strip()
    if not header:
        raise HTTPException(
            status_code=401,
            detail="缺少 Authorization 头：本接口只接受平台签发的 Bearer token",
        )
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="Authorization 头必须形如 Bearer <token>")
    secret = get_settings().auth_token_secret
    if not secret:
        # No key configured: refuse rather than verify against an empty or
        # hardcoded secret. This is a deployment error, not a client error.
        raise HTTPException(
            status_code=500,
            detail="服务端未配置 AUTH_TOKEN_SECRET，拒绝校验 token",
        )
    try:
        payload = decode_token(token.strip(), secret)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=f"token 校验失败：{exc}") from exc

    org_id = str(payload.get("org_id") or "").strip()
    if not org_id:
        raise HTTPException(status_code=401, detail="token 未声明 org_id")
    if not _TENANT_ID.match(org_id):
        raise HTTPException(status_code=401, detail="token 的 org_id 格式非法")
    site = str(payload.get("site_id") or "").strip() or None
    if site is not None and not _TENANT_ID.match(site):
        raise HTTPException(status_code=401, detail="token 的 site_id 格式非法")
    subject = str(payload.get("sub") or "").strip() or None
    return TenantContext(org_id=org_id, site_id=site, subject=subject)
