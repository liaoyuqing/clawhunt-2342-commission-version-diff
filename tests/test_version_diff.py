"""AC1: changed lists the before/after value of a modified rate_bp field."""
from __future__ import annotations

from tests.helpers import make_line, make_rule_table, make_version

DIFF_URL = "/api/admin/commission/versions/diff"


def test_changed_lists_rate_bp_before_and_after(client, db_session):
    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    make_line(db_session, table.id, base.id, "ITEM-A", tiers=[(0, 300), (100000, 500)])
    make_line(db_session, table.id, target.id, "ITEM-A", tiers=[(0, 300), (100000, 700)])

    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["added"] == []
    assert body["removed"] == []
    assert len(body["changed"]) == 1
    entry = body["changed"][0]
    assert entry["item_code"] == "ITEM-A"
    assert len(entry["changes"]) == 1
    change = entry["changes"][0]
    # The field name is the rule-table column name; the tier is spelled out
    # separately so no caller has to parse an index out of a name.
    assert change["field"] == "rate_bp"
    assert change["section"] == "tier"
    assert change["tier_index"] == 2
    assert change["path"] == "tiers[2].rate_bp"
    assert change["before"] == 500
    assert change["after"] == 700
    assert change["before_display"] == "5.00%"
    assert change["after_display"] == "7.00%"


def test_added_removed_priority_changed(client, db_session):
    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    make_line(db_session, table.id, base.id, "ITEM-A", priority=1, tiers=[(0, 300)])
    make_line(db_session, table.id, base.id, "ITEM-B", priority=2, tiers=[(0, 400)])
    make_line(db_session, table.id, target.id, "ITEM-A", priority=2, tiers=[(0, 300)])
    make_line(db_session, table.id, target.id, "ITEM-C", priority=3, tiers=[(0, 500)])

    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [row["item_code"] for row in body["added"]] == ["ITEM-C"]
    assert [row["item_code"] for row in body["removed"]] == ["ITEM-B"]
    assert body["changed"] == []
    assert len(body["priority_changed"]) == 1
    priority_entry = body["priority_changed"][0]
    assert priority_entry["item_code"] == "ITEM-A"
    assert priority_entry["before_priority"] == 1
    assert priority_entry["after_priority"] == 2


def test_amount_returns_both_cents_and_formatted(client, db_session):
    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    make_line(db_session, table.id, base.id, "ITEM-A", cap_fen=50000, tiers=[(0, 300), (100000, 500)])
    make_line(db_session, table.id, target.id, "ITEM-A", cap_fen=80000, tiers=[(0, 300), (100000, 500)])

    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    entry = body["changed"][0]
    cap_change = next(c for c in entry["changes"] if c["field"] == "cap_fen")
    assert cap_change["before"] == 50000
    assert cap_change["after"] == 80000
    assert cap_change["before_display"] == "500.00 元"
    assert cap_change["after_display"] == "800.00 元"

    removed_line = body["added"] if body["added"] else body["removed"]
    assert removed_line == []
    assert body["impact_preview"]["total_delta_display"] == "0.00 元"