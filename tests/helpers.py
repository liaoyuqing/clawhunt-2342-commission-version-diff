"""Fabricated test-data builders. No real personal or enterprise data is used."""
from __future__ import annotations

from datetime import datetime, timedelta

from app.commission.models.commission_rule_version import (
    CommCalcRecord,
    CommissionPaymentRecord,
    CommissionRuleLine,
    CommissionRuleTable,
    CommissionRuleTier,
    CommissionRuleVersion,
)

ORG = "org-demo"
SITE = "site-demo"
ACTOR = "tester"


def make_rule_table(db, name: str = "demo_table") -> CommissionRuleTable:
    table = CommissionRuleTable(name=name, org_id=ORG, site_id=SITE, created_by=ACTOR)
    db.add(table)
    db.commit()
    db.refresh(table)
    return table


def make_version(db, table_id: str, version_no: int, name: str = "v") -> CommissionRuleVersion:
    version = CommissionRuleVersion(
        rule_table_id=table_id, version_no=version_no, name=name,
        org_id=ORG, site_id=SITE, created_by=ACTOR, effective_at=datetime.utcnow(),
    )
    db.add(version)
    db.commit()
    db.refresh(version)
    return version


def make_line(
    db,
    table_id: str,
    version_id: str,
    item_code: str,
    item_name: str = "",
    conditions: dict | None = None,
    priority: int = 0,
    discount_factor: float = 1,
    cap_fen: int | None = None,
    alloc_ratio: float = 1,
    tiers: list[tuple[int, int]] | None = None,
) -> CommissionRuleLine:
    line = CommissionRuleLine(
        rule_table_id=table_id,
        rule_version_id=version_id,
        item_code=item_code,
        item_name=item_name,
        conditions=conditions or {},
        priority=priority,
        discount_factor=discount_factor,
        cap_fen=cap_fen,
        alloc_ratio=alloc_ratio,
        org_id=ORG,
        site_id=SITE,
        created_by=ACTOR,
    )
    db.add(line)
    db.commit()
    db.refresh(line)
    for index, (from_cents, rate_bp) in enumerate(tiers or [], start=1):
        db.add(CommissionRuleTier(
            rule_line_id=line.id,
            tier_index=index,
            from_cents=from_cents,
            rate_bp=rate_bp,
            org_id=ORG,
            site_id=SITE,
            created_by=ACTOR,
        ))
    db.commit()
    db.refresh(line)
    return line


def make_payment(
    db,
    contract_id: str,
    staff_id: str,
    amount_fen: int,
    days_ago: int = 0,
    channel: str = "direct",
    member_level: str = "gold",
) -> CommissionPaymentRecord:
    record = CommissionPaymentRecord(
        contract_id=contract_id,
        staff_id=staff_id,
        amount_fen=amount_fen,
        paid_at=datetime.utcnow() - timedelta(days=days_ago),
        channel=channel,
        member_level=member_level,
        org_id=ORG,
        site_id=SITE,
        created_by=ACTOR,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def make_calc_record(
    db,
    table_id: str,
    version_id: str,
    item_code: str = "ITEM-A",
    staff_id: str = "S1",
    contract_id: str = "C1",
    amount_fen: int = 100000,
    calc_fen: int = 3000,
) -> CommCalcRecord:
    record = CommCalcRecord(
        rule_table_id=table_id,
        rule_version_id=version_id,
        item_code=item_code,
        staff_id=staff_id,
        contract_id=contract_id,
        amount_fen=amount_fen,
        calc_fen=calc_fen,
        org_id=ORG,
        site_id=SITE,
        created_by=ACTOR,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record