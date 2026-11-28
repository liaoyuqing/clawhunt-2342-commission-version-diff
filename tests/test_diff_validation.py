"""AC3: cross-rule-table comparison returns 422; same version is empty."""
from __future__ import annotations

from tests.helpers import make_line, make_rule_table, make_version

DIFF_URL = "/api/admin/commission/versions/diff"


def test_different_rule_tables_return_422(client, db_session):
    table_a = make_rule_table(db_session, "table-a")
    table_b = make_rule_table(db_session, "table-b")
    version_a = make_version(db_session, table_a.id, 1, "va")
    version_b = make_version(db_session, table_b.id, 1, "vb")
    make_line(db_session, table_a.id, version_a.id, "ITEM-A", tiers=[(0, 300)])
    make_line(db_session, table_b.id, version_b.id, "ITEM-A", tiers=[(0, 300)])

    resp = client.get(DIFF_URL, params={"base": version_a.id, "target": version_b.id})
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"]
    assert table_a.id in detail
    assert table_b.id in detail


def test_missing_params_return_422(client, db_session):
    table = make_rule_table(db_session, "table-a")
    version = make_version(db_session, table.id, 1, "v1")
    assert client.get(DIFF_URL).status_code == 422
    assert client.get(DIFF_URL, params={"base": version.id}).status_code == 422
    assert client.get(DIFF_URL, params={"target": version.id}).status_code == 422


def test_same_version_diff_is_empty(client, db_session):
    table = make_rule_table(db_session, "table-a")
    version = make_version(db_session, table.id, 1, "v1")
    make_line(db_session, table.id, version.id, "ITEM-A", tiers=[(0, 300)])

    resp = client.get(DIFF_URL, params={"base": version.id, "target": version.id})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["added"] == []
    assert body["removed"] == []
    assert body["changed"] == []
    assert body["priority_changed"] == []
    assert body["impact_preview"]["total_delta_fen"] == 0