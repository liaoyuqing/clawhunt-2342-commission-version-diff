"""Every diff/preview query is pinned to the caller's organisation."""
from __future__ import annotations

from tests.helpers import (
    ORG,
    make_line,
    make_payment,
    make_rule_table,
    make_version,
)

DIFF_URL = "/api/admin/commission/versions/diff"


def _two_versions(db_session):
    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    make_line(db_session, table.id, base.id, "ITEM-A", tiers=[(0, 300)])
    make_line(db_session, table.id, target.id, "ITEM-A", tiers=[(0, 500)])
    return table, base, target


def test_request_without_org_header_is_refused(client, db_session):
    """No tenant header means no tenant scope, so the request is refused."""
    _, base, target = _two_versions(db_session)
    resp = client.get(
        DIFF_URL, params={"base": base.id, "target": target.id}, headers={"X-Org-Id": ""}
    )
    assert resp.status_code == 400, resp.text
    assert "X-Org-Id" in resp.text


def test_version_of_another_org_is_invisible(client, db_session):
    """A known uuid from another org cannot be resolved, let alone diffed."""
    _, base, target = _two_versions(db_session)
    resp = client.get(
        DIFF_URL,
        params={"base": base.id, "target": target.id},
        headers={"X-Org-Id": "org-other", "X-Site-Id": "site-other"},
    )
    assert resp.status_code == 422, resp.text
    assert "不存在" in resp.text


def test_payment_records_of_another_org_never_enter_the_preview(client, db_session):
    """The window is filtered by org, so a foreign collection is not counted."""
    from datetime import datetime, timedelta

    _, base, target = _two_versions(db_session)
    make_payment(db_session, "C-OWN", "S-OWN", 100000, days_ago=1)
    # Same shaped record, different organisation: it must not be previewed.
    from app.commission.models.commission_rule_version import CommissionPaymentRecord
    db_session.add(CommissionPaymentRecord(
        contract_id="C-FOREIGN",
        staff_id="S-FOREIGN",
        amount_fen=100000,
        paid_at=datetime.utcnow() - timedelta(days=1),
        org_id="org-other",
        site_id="site-demo",
    ))
    db_session.commit()
    resp = client.get(DIFF_URL, params={"base": base.id, "target": target.id})
    assert resp.status_code == 200, resp.text
    preview = resp.json()["impact_preview"]
    assert preview["record_count"] == 1, "only the caller's own record is counted"
    assert preview["affected_contract_count"] == 1


def test_malformed_org_header_is_refused(client, db_session):
    """A header is not trusted as-is: it must look like a tenant slug."""
    _, base, target = _two_versions(db_session)
    resp = client.get(
        DIFF_URL,
        params={"base": base.id, "target": target.id},
        headers={"X-Org-Id": "org-demo' OR 1=1 --"},
    )
    assert resp.status_code == 400, resp.text
    assert "格式非法" in resp.text


def test_malformed_site_header_is_refused(client, db_session):
    """The site header goes through the same shape check."""
    _, base, target = _two_versions(db_session)
    resp = client.get(
        DIFF_URL,
        params={"base": base.id, "target": target.id},
        headers={"X-Org-Id": "org-demo", "X-Site-Id": "x" * 80},
    )
    assert resp.status_code == 400, resp.text
    assert "格式非法" in resp.text


def test_sample_set_request_is_also_tenant_scoped(client, db_session):
    """The POST variant resolves both versions inside the caller's org too."""
    _, base, target = _two_versions(db_session)
    resp = client.post(
        DIFF_URL,
        json={"base": base.id, "target": target.id, "sample_set": [{"amount_fen": 100000}]},
        headers={"X-Org-Id": "org-other"},
    )
    assert resp.status_code == 422, resp.text