"""Every diff/preview query is pinned to the tenant named by the signed token."""
from __future__ import annotations

import time

from tests.conftest import auth_headers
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


def _params(base, target):
    return {"base": base.id, "target": target.id}


def test_request_without_token_is_refused(client, db_session):
    """No token means no tenant, so the request is refused before any query."""
    _, base, target = _two_versions(db_session)
    resp = client.get(DIFF_URL, params=_params(base, target), headers={"Authorization": ""})
    assert resp.status_code == 401, resp.text
    assert "Authorization" in resp.text


def test_plain_tenant_header_is_not_enough(client, db_session):
    """A client cannot put itself into a tenant just by naming one in a header."""
    _, base, target = _two_versions(db_session)
    resp = client.get(
        DIFF_URL,
        params=_params(base, target),
        headers={"Authorization": "", "X-Org-Id": ORG, "X-Site-Id": "site-demo"},
    )
    assert resp.status_code == 401, resp.text


def test_tampered_signature_is_refused(client, db_session):
    """Flipping one character of the signature invalidates the whole token."""
    _, base, target = _two_versions(db_session)
    good = auth_headers()["Authorization"]
    body, _, signature = good.partition(" ")[2].partition(".")
    forged = f"Bearer {body}.{signature[:-2]}{'aa' if signature[-2:] != 'aa' else 'bb'}"
    resp = client.get(DIFF_URL, params=_params(base, target), headers={"Authorization": forged})
    assert resp.status_code == 401, resp.text
    assert "签名" in resp.text


def test_expired_token_is_refused(client, db_session):
    """An expired token is a 401 even though its signature is valid."""
    _, base, target = _two_versions(db_session)
    resp = client.get(
        DIFF_URL,
        params=_params(base, target),
        headers=auth_headers(exp=time.time() - 60),
    )
    assert resp.status_code == 401, resp.text
    assert "过期" in resp.text


def test_token_signed_with_another_secret_is_refused(client, db_session):
    """Only a token signed with the server's key is accepted."""
    _, base, target = _two_versions(db_session)
    resp = client.get(
        DIFF_URL,
        params=_params(base, target),
        headers=auth_headers(secret="someone-elses-secret"),
    )
    assert resp.status_code == 401, resp.text
    assert "签名无效" in resp.text


def test_version_of_another_org_is_invisible(client, db_session):
    """A valid token for another org cannot resolve this org's version uuid."""
    _, base, target = _two_versions(db_session)
    resp = client.get(
        DIFF_URL,
        params=_params(base, target),
        headers=auth_headers(org_id="org-other", site_id="site-other"),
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
    resp = client.get(DIFF_URL, params=_params(base, target))
    assert resp.status_code == 200, resp.text
    preview = resp.json()["impact_preview"]
    assert preview["record_count"] == 1, "only the caller's own record is counted"
    assert preview["affected_contract_count"] == 1


def test_sample_set_request_is_also_tenant_scoped(client, db_session):
    """The POST variant resolves both versions inside the caller's org too."""
    _, base, target = _two_versions(db_session)
    resp = client.post(
        DIFF_URL,
        json={"base": base.id, "target": target.id, "sample_set": [{"amount_fen": 100000}]},
        headers=auth_headers(org_id="org-other"),
    )
    assert resp.status_code == 422, resp.text


def test_missing_server_secret_refuses_to_verify(client, db_session, monkeypatch):
    """With no AUTH_TOKEN_SECRET configured the endpoint refuses (500), never
    falling back to a secret baked into the source tree."""
    from app.core.config import Settings, get_settings

    _, base, target = _two_versions(db_session)
    monkeypatch.setattr(
        "app.commission.api.deps.get_settings",
        lambda: Settings(auth_token_secret=""),
    )
    resp = client.get(DIFF_URL, params=_params(base, target))
    assert resp.status_code == 500, resp.text
    assert "AUTH_TOKEN_SECRET" in resp.text
