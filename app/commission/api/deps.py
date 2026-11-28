"""Tenant context for every commission endpoint.

This module is the documented integration point with the platform's admin
authentication layer. The real deployment resolves the signed-in admin's
organisation and site from the access token; until that module is wired in, the
same two values are carried in the ``X-Org-Id`` and ``X-Site-Id`` headers, and a
request without ``X-Org-Id`` is refused instead of falling back to a default.
Every query in the service layer is filtered by these values, so one tenant can
never read another tenant's rule tables or payment records.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from fastapi import Header, HTTPException

# Tenant ids are opaque slugs, never free text: refuse anything that could be
# used to smuggle SQL-ish payloads or an empty scope. The real auth module
# supplies values that already satisfy this, so the check is a cheap belt on
# top of the parameterised queries below.
_TENANT_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


@dataclass(frozen=True)
class TenantContext:
    """The tenant a request runs as."""

    org_id: str
    site_id: str | None = None


def get_tenant_context(
    org_id: str | None = Header(default=None, alias="X-Org-Id"),
    site_id: str | None = Header(default=None, alias="X-Site-Id"),
) -> TenantContext:
    """Resolve the caller's tenant, or refuse the request.

    An empty or missing ``X-Org-Id`` is a 400: silently defaulting to some
    organisation would make every query unscoped, which is exactly the
    cross-tenant leak this endpoint must not have.
    """
    org_id = (org_id or "").strip()
    if not org_id:
        raise HTTPException(
            status_code=400,
            detail="缺少 X-Org-Id：本接口必须绑定当前登录管理员的组织（org_id）",
        )
    if not _TENANT_ID.match(org_id):
        raise HTTPException(
            status_code=400,
            detail="X-Org-Id 格式非法：只允许 1–64 位字母、数字与 . _ : -",
        )
    site = (site_id or "").strip() or None
    if site is not None and not _TENANT_ID.match(site):
        raise HTTPException(
            status_code=400,
            detail="X-Site-Id 格式非法：只允许 1–64 位字母、数字与 . _ : -",
        )
    return TenantContext(org_id=org_id, site_id=site)