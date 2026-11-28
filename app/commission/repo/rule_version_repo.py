"""Read access to commission rule tables, versions, lines and tiers."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.commission.models.commission_rule_version import CommissionRuleLine, CommissionRuleVersion


def get_version(db: Session, version_id: str) -> CommissionRuleVersion | None:
    stmt = (
        select(CommissionRuleVersion)
        .where(CommissionRuleVersion.id == version_id)
        .where(CommissionRuleVersion.deleted_at.is_(None))
    )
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