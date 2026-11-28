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
    assert change["path"] == "tiers[tier_index=2].rate_bp"
    assert change["before"] == 500
    assert change["after"] == 700
    assert change["before_display"] == "5.00%"
    assert change["after_display"] == "7.00%"
    # The same change is also exposed as a top-level key of the entry, named
    # after the column. It is ALWAYS a complete list of every change of that
    # column, so a column changed in several tiers lists them all rather
    # than only the first.
    assert len(entry["rate_bp"]) == 1
    assert entry["rate_bp"][0]["section"] == "tier"
    assert entry["rate_bp"][0]["tier_index"] == 2
    assert entry["rate_bp"][0]["path"] == "tiers[tier_index=2].rate_bp"
    assert entry["rate_bp"][0]["before"] == 500
    assert entry["rate_bp"][0]["after"] == 700
    assert entry["rate_bp"][0]["before_display"] == "5.00%"
    assert entry["rate_bp"][0]["after_display"] == "7.00%"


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
    assert entry["cap_fen"][0]["before"] == 50000
    assert entry["cap_fen"][0]["after"] == 80000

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
    # Same information on the top-level column keys (each a complete list).
    assert item_c["priority"][0]["before"] == 3
    assert item_c["priority"][0]["after"] == 1
    assert item_c["rate_bp"][0]["before"] == 600
    assert item_c["rate_bp"][0]["after"] == 700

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


def test_tier_inserted_in_the_middle_is_structural_not_a_value_change(client, db_session):
    """Inserting a tier must not be reported as false value changes downstream.

    Tiers are aligned on the persisted ``tier_index`` column, and a tier takes
    part in a column-by-column comparison only when it exists on BOTH sides.
    A tier that only exists on one side is reported once as a structural
    ``tier_added`` / ``tier_removed`` change carrying the whole tier, so the
    following tiers are never misread as changed.
    """
    from app.commission.models.commission_rule_version import CommissionRuleTier
    from tests.helpers import ORG, SITE, ACTOR

    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    base_line = make_line(db_session, table.id, base.id, "ITEM-A", tiers=[(0, 300), (100000, 500)])
    target_line = make_line(db_session, table.id, target.id, "ITEM-A", tiers=[(0, 300)])
    # Target gains a tier at position 2 and pushes the old tier 2 to position 3.
    for index, (from_cents, rate_bp) in ((2, (100000, 500)), (3, (200000, 900))):
        db_session.add(CommissionRuleTier(
            rule_line_id=target_line.id, tier_index=index,
            from_cents=from_cents, rate_bp=rate_bp,
            org_id=ORG, site_id=SITE, created_by=ACTOR,
        ))
    db_session.commit()

    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    assert resp.status_code == 200, resp.text
    entry = resp.json()["changed"][0]
    structural = [c for c in entry["changes"] if c.get("change_type")]
    assert len(structural) == 1
    assert structural[0]["change_type"] == "tier_added"
    assert structural[0]["tier_index"] == 3
    assert structural[0]["path"] == "tiers[tier_index=3]"
    assert structural[0]["before"] is None
    assert structural[0]["after"] == {"from_cents": 200000, "rate_bp": 900}
    # The tiers that exist on both sides are equal, so no column change is
    # invented for them.
    assert [c for c in entry["changes"] if c.get("section") == "tier" and not c.get("change_type")] == []


def test_tier_index_is_the_persisted_column_not_a_list_position(client, db_session):
    """A line holding only tier index 2 still reports path tiers[tier_index=2].rate_bp."""
    from app.commission.models.commission_rule_version import CommissionRuleTier
    from tests.helpers import ORG, SITE, ACTOR

    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    base_line = make_line(db_session, table.id, base.id, "ITEM-A")
    target_line = make_line(db_session, table.id, target.id, "ITEM-A")
    for line, rate in ((base_line, 500), (target_line, 700)):
        db_session.add(CommissionRuleTier(
            rule_line_id=line.id, tier_index=2, from_cents=100000, rate_bp=rate,
            org_id=ORG, site_id=SITE, created_by=ACTOR,
        ))
    db_session.commit()

    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    assert resp.status_code == 200, resp.text
    changes = resp.json()["changed"][0]["changes"]
    assert len(changes) == 1
    assert changes[0]["field"] == "rate_bp"
    assert changes[0]["tier_index"] == 2
    assert changes[0]["path"] == "tiers[tier_index=2].rate_bp"
    assert changes[0]["before"] == 500
    assert changes[0]["after"] == 700


def test_same_column_changed_in_two_tiers_is_never_lost(client, db_session):
    """rate_bp changed in tier 1 AND tier 2 must keep BOTH changes.

    The top-level ``rate_bp`` key is a complete list, so it carries BOTH of
    them (tier 1 and tier 2) rather than only the first; ``changes_by_path``
    is the collision-free per-path view. This is the case a bare
    ``entry[field] = change`` would silently drop.
    """
    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    make_line(db_session, table.id, base.id, "ITEM-A", tiers=[(0, 300), (100000, 500)])
    make_line(db_session, table.id, target.id, "ITEM-A", tiers=[(0, 400), (100000, 700)])

    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    assert resp.status_code == 200, resp.text
    entry = resp.json()["changed"][0]

    # changes / changes_by_path both carry the two independent changes.
    assert len(entry["changes"]) == 2
    assert sorted(entry["changes_by_path"]) == ["tiers[tier_index=1].rate_bp", "tiers[tier_index=2].rate_bp"]
    assert entry["changes_by_path"]["tiers[tier_index=1].rate_bp"]["before"] == 300
    assert entry["changes_by_path"]["tiers[tier_index=1].rate_bp"]["after"] == 400
    assert entry["changes_by_path"]["tiers[tier_index=2].rate_bp"]["before"] == 500
    assert entry["changes_by_path"]["tiers[tier_index=2].rate_bp"]["after"] == 700

    # The column key lists BOTH changes in path order, so no change is ever
    # dropped by the convenience key.
    assert [c["path"] for c in entry["rate_bp"]] == ["tiers[tier_index=1].rate_bp", "tiers[tier_index=2].rate_bp"]
    assert [c["before"] for c in entry["rate_bp"]] == [300, 500]
    assert [c["after"] for c in entry["rate_bp"]] == [400, 700]
    assert "rate_bp_all" not in entry
