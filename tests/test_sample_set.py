"""impact_preview accepts a request-supplied fabricated sample set."""
from __future__ import annotations

from app.commission.repo.commission_calc_record_repo import count_comm_calc_records
from tests.helpers import make_calc_record, make_line, make_rule_table, make_version

DIFF_URL = "/api/admin/commission/versions/diff"


def _two_versions(db_session):
    table = make_rule_table(db_session, "table-a")
    base = make_version(db_session, table.id, 1, "v1")
    target = make_version(db_session, table.id, 2, "v2")
    make_line(db_session, table.id, base.id, "ITEM-A", tiers=[(0, 300)])
    make_line(db_session, table.id, target.id, "ITEM-A", tiers=[(0, 500)])
    return table, base, target


def test_sample_set_replaces_payment_records(client, db_session):
    _, base, target = _two_versions(db_session)
    body = {
        "base": base.id,
        "target": target.id,
        "sample_set": [
            {"contract_id": "C9", "staff_id": "S9", "amount_fen": 100000},
            {"contract_id": "C8", "staff_id": "S8", "amount_fen": 50000},
        ],
    }
    resp = client.post(DIFF_URL, json=body)
    assert resp.status_code == 200, resp.text
    preview = resp.json()["impact_preview"]
    assert preview["source"] == "sample_set"
    assert preview["record_count"] == 2
    assert preview["base_total_fen"] == 4500
    assert preview["target_total_fen"] == 7500
    assert preview["total_delta_fen"] == 3000
    assert preview["affected_staff_count"] == 2
    assert preview["affected_contract_count"] == 2


def test_sample_set_never_writes_calc_records(client, db_session):
    table, base, target = _two_versions(db_session)
    make_calc_record(db_session, table.id, base.id)
    before = count_comm_calc_records(db_session)
    resp = client.post(DIFF_URL, json={
        "base": base.id,
        "target": target.id,
        "sample_set": [{"contract_id": "C9", "staff_id": "S9", "amount_fen": 100000}],
    })
    after = count_comm_calc_records(db_session)
    assert resp.status_code == 200, resp.text
    assert before == 1
    assert after == before


def test_malformed_sample_set_returns_422(client, db_session):
    _, base, target = _two_versions(db_session)
    resp = client.post(DIFF_URL, json={
        "base": base.id,
        "target": target.id,
        "sample_set": [{"staff_id": "S9", "amount_fen": 100}],
    })
    assert resp.status_code == 422, resp.text
    assert "sample_set" in resp.text


def test_parse_sample_set_rejects_missing_field():
    """The service-level parser refuses an incomplete record instead of guessing."""
    import pytest

    from app.commission.services.impact_preview import parse_sample_set

    with pytest.raises(ValueError) as excinfo:
        parse_sample_set([{"staff_id": "S9", "amount_fen": 100}])
    assert "contract_id" in str(excinfo.value)


def test_sample_set_rejects_personal_fields(client, db_session):
    """A sample set may only carry transaction fields.

    A caller cannot smuggle a customer name, phone number, e-mail address or
    identity number into the preview: those keys are outside the allow-list, so
    the schema rejects the request with 422 before any rule runs.
    """
    _, base, target = _two_versions(db_session)
    for extra_key in ("customer_name", "phone", "email", "id_card"):
        resp = client.post(DIFF_URL, json={
            "base": base.id,
            "target": target.id,
            "sample_set": [{
                "contract_id": "C-S1",
                "staff_id": "S-S1",
                "amount_fen": 100000,
                extra_key: "placeholder-value",
            }],
        })
        assert resp.status_code == 422, (extra_key, resp.text)


def test_parse_sample_set_rejects_personal_fields():
    """The service-level parser enforces the same allow-list as the schema."""
    import pytest

    from app.commission.services.impact_preview import parse_sample_set

    with pytest.raises(ValueError) as excinfo:
        parse_sample_set([{
            "contract_id": "C-S1",
            "staff_id": "S-S1",
            "amount_fen": 100000,
            "customer_name": "placeholder",
        }])
    assert "customer_name" in str(excinfo.value)
