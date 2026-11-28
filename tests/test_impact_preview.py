"""AC2: impact_preview is read-only and reports staff/contract impact."""
from __future__ import annotations

from app.commission.repo.commission_calc_record_repo import count_comm_calc_records
from tests.helpers import ORG, make_calc_record, make_line, make_payment, make_rule_table, make_version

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

def test_payment_window_is_streamed_and_capped(client, db_session):
    """The preview window is read in batches and stops at a hard ceiling.

    A tenant whose collection history is far larger than expected must not be
    able to turn a preview into an out-of-memory failure: the iterator stops at
    max_records, and rows outside the window are never pulled at all.
    """
    from datetime import datetime, timedelta

    from app.commission.repo.commission_calc_record_repo import iter_payment_records

    for index in range(5):
        make_payment(db_session, f"C{index}", f"S{index}", 100000, days_ago=1)
    make_payment(db_session, "C-OLD", "S-OLD", 100000, days_ago=400)

    cutoff = datetime.utcnow() - timedelta(days=90)
    streamed = list(iter_payment_records(
        db_session, cutoff, org_id=ORG, batch_size=2, max_records=3,
    ))
    assert len(streamed) == 3, "the iterator must stop at max_records"
    assert all(row.contract_id != "C-OLD" for row in streamed)

    everything = list(iter_payment_records(
        db_session, cutoff, org_id=ORG, batch_size=2, max_records=100,
    ))
    assert len(everything) == 5, "rows outside the window stay out of the batch"

    # The window is tenant-scoped: another org's records never enter the preview.
    other = list(iter_payment_records(
        db_session, cutoff, org_id="org-other", batch_size=2, max_records=100,
    ))
    assert other == []