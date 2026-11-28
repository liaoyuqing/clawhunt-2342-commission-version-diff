"""AC2: impact_preview is read-only and reports staff/contract impact."""
from __future__ import annotations

from app.commission.repo.commission_calc_record_repo import count_comm_calc_records
from tests.helpers import make_calc_record, make_line, make_payment, make_rule_table, make_version

DIFF_URL = "/api/admin/commission/versions/diff"


def test_impact_preview_does_not_write_records(client, db_session):
    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    make_line(db_session, table.id, base.id, "ITEM-A", tiers=[(0, 300)])
    make_line(db_session, table.id, target.id, "ITEM-A", tiers=[(0, 500)])
    make_payment(db_session, "C1", "S1", 100000, days_ago=1)
    make_calc_record(db_session, table.id, base.id, amount_fen=100000, calc_fen=3000)

    before = count_comm_calc_records(db_session)
    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    after = count_comm_calc_records(db_session)
    assert resp.status_code == 200, resp.text
    assert before == 1
    assert after == 1
    assert before == after


def test_impact_preview_counts_staff_and_contracts(client, db_session):
    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    make_line(db_session, table.id, base.id, "ITEM-A", tiers=[(0, 300)])
    make_line(db_session, table.id, target.id, "ITEM-A", tiers=[(0, 500)])
    make_payment(db_session, "C1", "S1", 100000, days_ago=1)
    make_payment(db_session, "C2", "S2", 100000, days_ago=2)
    make_payment(db_session, "C3", "S1", 50000, days_ago=3)

    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    assert resp.status_code == 200, resp.text
    preview = resp.json()["impact_preview"]
    assert preview["record_count"] == 3
    assert preview["base_total_fen"] == 7500
    assert preview["target_total_fen"] == 12500
    assert preview["total_delta_fen"] == 5000
    assert preview["total_delta_display"] == "50.00 元"
    assert preview["affected_staff_count"] == 2
    assert preview["affected_contract_count"] == 3


def test_uses_last_90_days_records(client, db_session):
    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    make_line(db_session, table.id, base.id, "ITEM-A", tiers=[(0, 300)])
    make_line(db_session, table.id, target.id, "ITEM-A", tiers=[(0, 500)])
    make_payment(db_session, "C1", "S1", 100000, days_ago=10)
    make_payment(db_session, "C2", "S2", 999000, days_ago=200)

    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    assert resp.status_code == 200, resp.text
    preview = resp.json()["impact_preview"]
    assert preview["window_days"] == 90
    assert preview["record_count"] == 1
    assert preview["base_total_fen"] == 3000
    assert preview["target_total_fen"] == 5000