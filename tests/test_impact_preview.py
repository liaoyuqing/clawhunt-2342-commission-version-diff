"""AC2: impact_preview is read-only and reports staff/contract impact."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.commission.repo.commission_calc_record_repo import count_comm_calc_records
from app.commission.services.impact_preview import MAX_WINDOW_DAYS, compute_impact_preview
from app.core.config import Settings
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
    # The response really does carry the affected party counts the AC names.
    assert preview["affected_staff_count"] == 2
    assert preview["affected_contract_count"] == 3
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

def test_compute_impact_preview_rejects_non_positive_window():
    """A zero or negative window would put the cutoff in the future.

    Every record would then be filtered out and the caller would get a
    misleading empty preview instead of an error, so the service refuses the
    value outright.
    """
    for bad in (0, -1, -90):
        with pytest.raises(ValueError) as excinfo:
            compute_impact_preview({}, {}, [], window_days=bad)
        assert "window_days" in str(excinfo.value)


def test_compute_impact_preview_rejects_a_huge_window():
    """An unbounded window is a request for an arbitrarily large read; it is refused."""
    with pytest.raises(ValueError) as excinfo:
        compute_impact_preview({}, {}, [], window_days=MAX_WINDOW_DAYS + 1)
    assert "window_days" in str(excinfo.value)
    assert str(MAX_WINDOW_DAYS) in str(excinfo.value)
    # The boundary itself is still accepted.
    compute_impact_preview({}, {}, [], window_days=MAX_WINDOW_DAYS)


def test_settings_reject_non_positive_window():
    """The window is configuration, not a request parameter; it is bounded too."""
    Settings(impact_window_days=1)  # the smallest legal value is accepted
    for bad in (0, -1):
        with pytest.raises(ValidationError):
            Settings(impact_window_days=bad)


def test_non_positive_configured_window_returns_422(client, db_session, monkeypatch):
    """A bad configured window must surface as 422, never as a 500.

    The window is read from settings, so a misconfiguration is turned into a
    domain error by build_diff and mapped to HTTP 422 like any other invalid
    diff request.
    """
    from app.commission.services import diff_service

    class _BadSettings:
        impact_window_days = 0
        impact_batch_size = 1000
        impact_max_records = 50000

    monkeypatch.setattr(diff_service, "get_settings", lambda: _BadSettings())

    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    make_line(db_session, table.id, base.id, "ITEM-A", tiers=[(0, 300)])
    make_line(db_session, table.id, target.id, "ITEM-A", tiers=[(0, 500)])

    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    assert resp.status_code == 422, resp.text
    assert "window_days" in resp.json()["detail"]


def test_aware_paid_at_is_compared_against_a_naive_utc_cutoff():
    """An aware timestamp must not blow up or silently drop out of the window.

    The database convention is naive UTC; a driver that hands back an aware
    value is normalised to naive UTC before the comparison, so the same record
    is either counted or not counted for the same reason on every backend.
    """
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from app.commission.services.impact_preview import SampleRecord, compute_impact_preview

    records = [
        SampleRecord(
            amount_fen=100000,
            paid_at=datetime.now(timezone.utc) - timedelta(days=1),
            contract_id="C1",
            staff_id="S1",
        ),
    ]
    # base -> 3%, target -> 5%: a single tier, no conditions, so both lines match.
    base_line = SimpleNamespace(priority=1, discount_factor=1.0, cap_fen=None, alloc_ratio=1.0, conditions={})
    target_line = SimpleNamespace(priority=1, discount_factor=1.0, cap_fen=None, alloc_ratio=1.0, conditions={})
    base_tiers = [SimpleNamespace(from_cents=0, rate_bp=300)]
    target_tiers = [SimpleNamespace(from_cents=0, rate_bp=500)]
    preview = compute_impact_preview({"ITEM-A": (base_line, base_tiers)},
                                     {"ITEM-A": (target_line, target_tiers)},
                                     records, window_days=90)
    assert preview["record_count"] == 1
    assert preview["base_total_fen"] == 3000
    assert preview["target_total_fen"] == 5000
