"""Resolve the caller's tenant from a signed JWT bearer token.

This module is the documented integration point with the platform's admin
authentication layer. A request must carry ``Authorization: Bearer <jwt>``,
where the JWT is an HS256 token whose payload names the signed-in admin
(``sub``), their organisation, an optional site and an expiry.

Verification uses PyJWT (a maintained, standard JWT implementation) rather than
hand-rolled base64/HMAC code, so signature comparison, JSON parsing and expiry
checks (with a small clock-skew leeway) are the library's job. The signing key
is read from the environment (``AUTH_TOKEN_SECRET``) and has no default in the
source tree.

The tenant a request runs as is therefore never taken from a plain client
header: it comes from a payload the caller cannot forge without the signing
key. A missing, malformed, tampered or expired token is a 401, and a token
without an org is a 401 as well - nothing falls back to an unscoped tenant.

In production the platform's identity service mints the same JWT; only this
module changes when the real issuer is wired in, because every query in the
service layer is filtered by the TenantContext returned here. If the platform
gateway already validates the token, this dependency can be replaced by the
claim set the gateway forwards - the SQL filters below stay unchanged.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import jwt
from fastapi import Header, HTTPException

from app.core.config import get_settings

# Tenant ids are opaque slugs, never free text: refuse anything that could be
# used to smuggle SQL-ish payloads. The real identity service only ever issues
# slugs, so the check is a cheap belt on top of the parameterised queries.
_TENANT_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")

# Tokens carry a short expiry; 30 seconds of leeway absorbs small clock skew
# between the identity service that mints them and this service.
JWT_ALGORITHM = "HS256"
JWT_LEEWAY_SECONDS = 30


@dataclass(frozen=True)
class TenantContext:
    """The tenant (and admin) a request runs as."""

    org_id: str
    site_id: str | None = None
    subject: str | None = None


def issue_token(payload: dict, secret: str) -> str:
    """Mint a token. Used by the demo seeder and by the platform identity service."""
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


def decode_token(token: str, secret: str) -> dict:
    """Verify a JWT and return its payload, or raise ValueError.

    PyJWT does the signature comparison, the base64url/JSON decoding and the
    expiry check; we only map its failures to the messages the API returns.
    """
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[JWT_ALGORITHM],
            leeway=JWT_LEEWAY_SECONDS,
        )
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("token 已过期") from exc
    except jwt.InvalidSignatureError as exc:
        raise ValueError("签名无效") from exc
    except jwt.InvalidAlgorithmError as exc:
        raise ValueError("签名无效") from exc
    except jwt.InvalidTokenError as exc:
        raise ValueError("token 结构非法") from exc
    if not isinstance(payload, dict):
        raise ValueError("载荷非法")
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
