"""Read access to commission rule tables, versions, lines and tiers."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.commission.models.commission_rule_version import CommissionRuleLine, CommissionRuleVersion


def get_version(
    db: Session,
    version_id: str,
    org_id: str | None = None,
    site_id: str | None = None,
) -> CommissionRuleVersion | None:
    """Load one live version, optionally pinned to a tenant.

    When ``org_id`` (and optionally ``site_id``) is supplied the lookup is
    tenant-scoped at the SQL level, so a version id that belongs to another
    organisation can never be resolved even if the caller knows its uuid.
    """
    stmt = (
        select(CommissionRuleVersion)
        .where(CommissionRuleVersion.id == version_id)
        .where(CommissionRuleVersion.deleted_at.is_(None))
    )
    if org_id is not None:
        stmt = stmt.where(CommissionRuleVersion.org_id == org_id)
    if site_id is not None:
        stmt = stmt.where(CommissionRuleVersion.site_id == site_id)
    return db.execute(stmt).scalar_one_or_none()


def load_lines_with_tiers(db: Session, version_id: str) -> dict:
    """Return {item_code: (rule_line, [tiers])} for one version, aligned by item_code."""
    stmt = (
        select(CommissionRuleLine)
        .options(selectinload(CommissionRuleLine.tiers))
        .where(CommissionRuleLine.rule_version_id == version_id)
        .where(CommissionRuleLine.deleted_at.is_(None))
        .order_by(CommissionRuleLine.priority, CommissionRuleLine.item_code)
    )
    lines = db.execute(stmt).scalars().all()
    return {line.item_code: (line, list(line.tiers)) for line in lines}