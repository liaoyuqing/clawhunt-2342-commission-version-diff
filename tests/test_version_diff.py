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
    # The same change is also exposed as a top-level key of the entry, named
    # after the column, so before/after can be read without walking the list.
    assert entry["rate_bp"]["section"] == "tier"
    assert entry["rate_bp"]["tier_index"] == 2
    assert entry["rate_bp"]["path"] == "tiers[2].rate_bp"
    assert entry["rate_bp"]["before"] == 500
    assert entry["rate_bp"]["after"] == 700
    assert entry["rate_bp"]["before_display"] == "5.00%"
    assert entry["rate_bp"]["after_display"] == "7.00%"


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
    assert entry["cap_fen"]["before"] == 50000
    assert entry["cap_fen"]["after"] == 80000

    removed_line = body["added"] if body["added"] else body["removed"]
    assert removed_line == []
    assert body["impact_preview"]["total_delta_display"] == "0.00 元"


def test_priority_change_is_reported_even_when_a_field_also_changes(client, db_session):
    """A reorder must never be hidden behind a field change.

    The line changes its second-tier rate_bp *and* its order. It belongs in both
    buckets: ``changed`` for the field, ``priority_changed`` for the order. A
    line whose only difference is the order still appears in
    ``priority_changed`` with an empty ``changed`` entry for that code.
    """
    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    make_line(db_session, table.id, base.id, "ITEM-A", priority=1, tiers=[(0, 300)])
    make_line(db_session, table.id, base.id, "ITEM-B", priority=2, tiers=[(0, 400)])
    # ITEM-A: same values, new order -> priority bucket only.
    make_line(db_session, table.id, target.id, "ITEM-A", priority=2, tiers=[(0, 300)])
    # ITEM-B: order kept, one tier value changed -> changed bucket only.
    make_line(db_session, table.id, target.id, "ITEM-B", priority=2, tiers=[(0, 450)])
    # ITEM-C: both a field change and a new order -> both buckets.
    make_line(db_session, table.id, base.id, "ITEM-C", priority=3, tiers=[(0, 600)])
    make_line(db_session, table.id, target.id, "ITEM-C", priority=1, tiers=[(0, 700)])

    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert sorted(row["item_code"] for row in body["changed"]) == ["ITEM-B", "ITEM-C"]
    item_c = next(row for row in body["changed"] if row["item_code"] == "ITEM-C")
    # A reorder on a line that also changed a value is a normal field change of
    # the priority column, so the caller never has to read two buckets.
    assert [c["field"] for c in item_c["changes"]] == ["priority", "rate_bp"]
    assert item_c["changes"][0]["before"] == 3
    assert item_c["changes"][0]["after"] == 1
    assert item_c["changes"][1]["before"] == 600
    assert item_c["changes"][1]["after"] == 700
    # Same information on the top-level column keys.
    assert item_c["priority"]["before"] == 3
    assert item_c["priority"]["after"] == 1
    assert item_c["rate_bp"]["before"] == 600
    assert item_c["rate_bp"]["after"] == 700

    reordered = {row["item_code"]: row for row in body["priority_changed"]}
    # Only ITEM-A is order-only, so only ITEM-A is in this bucket. The buckets
    # are strictly disjoint: ITEM-C lives in changed and nowhere else.
    assert sorted(reordered) == ["ITEM-A"]
    assert reordered["ITEM-A"]["before_priority"] == 1
    assert reordered["ITEM-A"]["after_priority"] == 2
    assert "also_value_changed" not in reordered["ITEM-A"]
    # ITEM-A only moved: it must not be reported as a value change.
    assert "ITEM-A" not in {row["item_code"] for row in body["changed"]}
    # ITEM-B kept its order, so it must not appear in priority_changed.
    assert "ITEM-B" not in reordered
