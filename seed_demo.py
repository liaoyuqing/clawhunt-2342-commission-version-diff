"""Seed a throwaway demo dataset (fabricated data only) for the live smoke test."""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta

from app.commission.api.deps import issue_token
from app.core.config import get_settings
from app.db import Base, get_engine, get_session_factory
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
ACTOR = "seeder"


def main() -> None:
    engine = get_engine()
    Base.metadata.create_all(engine)
    db = get_session_factory()()
    try:
        db.query(CommCalcRecord).delete()
        db.query(CommissionPaymentRecord).delete()
        db.query(CommissionRuleTier).delete()
        db.query(CommissionRuleLine).delete()
        db.query(CommissionRuleVersion).delete()
        db.query(CommissionRuleTable).delete()
        db.commit()

        table = CommissionRuleTable(name="demo_rule_table", org_id=ORG, site_id=SITE, created_by=ACTOR)
        db.add(table)
        db.commit()
        db.refresh(table)

        base = CommissionRuleVersion(
            rule_table_id=table.id, version_no=1, name="base-version",
            org_id=ORG, site_id=SITE, created_by=ACTOR, effective_at=datetime.utcnow(),
        )
        target = CommissionRuleVersion(
            rule_table_id=table.id, version_no=2, name="target-version",
            org_id=ORG, site_id=SITE, created_by=ACTOR, effective_at=datetime.utcnow(),
        )
        db.add_all([base, target])
        db.commit()
        db.refresh(base)
        db.refresh(target)

        base_line = CommissionRuleLine(
            rule_table_id=table.id, rule_version_id=base.id, item_code="ITEM-A", item_name="会员服务",
            conditions={"channel": "direct", "member_level": "gold"}, priority=1,
            discount_factor=1, cap_fen=50000, alloc_ratio=1, org_id=ORG, site_id=SITE, created_by=ACTOR,
        )
        target_line = CommissionRuleLine(
            rule_table_id=table.id, rule_version_id=target.id, item_code="ITEM-A", item_name="会员服务",
            conditions={"channel": "direct", "member_level": "gold"}, priority=1,
            discount_factor=1, cap_fen=80000, alloc_ratio=1, org_id=ORG, site_id=SITE, created_by=ACTOR,
        )
        db.add_all([base_line, target_line])
        db.commit()
        db.refresh(base_line)
        db.refresh(target_line)

        for line, rates in ((base_line, [(0, 300), (100000, 500)]), (target_line, [(0, 300), (100000, 700)])):
            for index, (from_cents, rate_bp) in enumerate(rates, start=1):
                db.add(CommissionRuleTier(
                    rule_line_id=line.id, tier_index=index, from_cents=from_cents, rate_bp=rate_bp,
                    org_id=ORG, site_id=SITE, created_by=ACTOR,
                ))
        db.commit()

        db.add(CommissionPaymentRecord(
            contract_id="CT-1", staff_id="ST-1", amount_fen=100000,
            paid_at=datetime.utcnow() - timedelta(days=1), channel="direct", member_level="gold",
            org_id=ORG, site_id=SITE, created_by=ACTOR,
        ))
        db.add(CommissionPaymentRecord(
            contract_id="CT-2", staff_id="ST-2", amount_fen=50000,
            paid_at=datetime.utcnow() - timedelta(days=2), channel="direct", member_level="gold",
            org_id=ORG, site_id=SITE, created_by=ACTOR,
        ))
        db.commit()

        # One pre-existing settlement record: the read-only assertion in AC2 checks
        # that a diff call leaves this row count untouched.
        db.add(CommCalcRecord(
            rule_table_id=table.id, rule_version_id=base.id, item_code="ITEM-A",
            staff_id="ST-1", contract_id="CT-1", amount_fen=100000, calc_fen=5000,
            org_id=ORG, site_id=SITE, created_by=ACTOR,
        ))
        db.commit()

        other_table = CommissionRuleTable(name="demo_rule_table_b", org_id=ORG, site_id=SITE, created_by=ACTOR)
        db.add(other_table)
        db.commit()
        db.refresh(other_table)
        other_version = CommissionRuleVersion(
            rule_table_id=other_table.id, version_no=1, name="other-version",
            org_id=ORG, site_id=SITE, created_by=ACTOR, effective_at=datetime.utcnow(),
        )
        db.add(other_version)
        db.commit()
        db.refresh(other_version)

        # A signed bearer token for the fabricated admin, exactly the shape the
        # platform identity service issues. Its org/site are what every query
        # is scoped to; the smoke test sends it as Authorization: Bearer <token>.
        secret = get_settings().auth_token_secret
        demo_token = issue_token(
            {
                "sub": "demo-admin",
                "org_id": ORG,
                "site_id": SITE,
                "exp": time.time() + 86400,
            },
            secret,
        )
        other_org_token = issue_token(
            {
                "sub": "other-admin",
                "org_id": "org-other",
                "site_id": "site-other",
                "exp": time.time() + 86400,
            },
            secret,
        )

        payload = {
            "admin_token": demo_token,
            "other_org_token": other_org_token,
            "base_version_id": base.id,
            "target_version_id": target.id,
            "rule_table_id": table.id,
            "other_table_version_id": other_version.id,
            "other_rule_table_id": other_table.id,
        }
        with open("demo-ids.json", "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        # The console/report copy masks the demo tokens: they are signed with a
        # throwaway dev secret and live only in the git-ignored demo-ids.json, so
        # nothing token-shaped is ever committed or pasted into evidence.
        shown = dict(payload)
        for key in ("admin_token", "other_org_token"):
            if key in shown:
                shown[key] = "<redacted: see demo-ids.json>"
        print(json.dumps(shown, ensure_ascii=False, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()