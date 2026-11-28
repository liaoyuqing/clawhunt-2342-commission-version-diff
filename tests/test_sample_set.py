"""impact_preview accepts a request-supplied fabricated sample set."""
from __future__ import annotations

import pytest

from app.commission.repo.commission_calc_record_repo import count_comm_calc_records
from app.commission.services.impact_preview import MAX_SAMPLE_ROWS, parse_sample_set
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
    """A sample set carries values only; no identifier is ever supplied or echoed."""
    _, base, target = _two_versions(db_session)
    body = {
        "base": base.id,
        "target": target.id,
        "sample_set": [
            {"amount_fen": 100000},
            {"amount_fen": 50000, "channel": "direct", "member_level": "gold"},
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
    # Counts are of sample rows, not of any real staff or contract.
    assert preview["affected_staff_count"] == 2
    assert preview["affected_contract_count"] == 2


def test_sample_set_never_writes_calc_records(client, db_session):
    table, base, target = _two_versions(db_session)
    make_calc_record(db_session, table.id, base.id)
    before = count_comm_calc_records(db_session)
    resp = client.post(DIFF_URL, json={
        "base": base.id,
        "target": target.id,
        "sample_set": [{"amount_fen": 100000}],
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
        "sample_set": [{"amount_fen": 100}],
    })
    assert resp.status_code == 200, resp.text
    # An unknown key is rejected outright, whatever its name.
    resp = client.post(DIFF_URL, json={
        "base": base.id,
        "target": target.id,
        "sample_set": [{"amount_fen": 100, "unexpected": 1}],
    })
    assert resp.status_code == 422, resp.text
    assert "sample_set" in resp.text


def test_sample_set_rejects_identifiers(client, db_session):
    """contract_id / staff_id are refused: the preview is not an existence oracle.

    Letting a caller name a real contract or staff id would turn this endpoint into
    a way to test whether that identifier exists. Sample rows therefore accept value
    fields only, and the ids the preview counts are synthesised locally.
    """
    _, base, target = _two_versions(db_session)
    for identifier in ("contract_id", "staff_id"):
        resp = client.post(DIFF_URL, json={
            "base": base.id,
            "target": target.id,
            "sample_set": [{"amount_fen": 100000, identifier: "X-1"}],
        })
        assert resp.status_code == 422, (identifier, resp.text)


def test_sample_set_rejects_personal_fields(client, db_session):
    """A sample set may only carry transaction values.

    A caller cannot smuggle a customer name, phone number, e-mail address or
    identity number into the preview: those keys are outside the allow-list, so
    the schema rejects the request with 422 before any rule runs.
    """
    _, base, target = _two_versions(db_session)
    for extra_key in ("customer_name", "phone", "email", "id_card"):
        resp = client.post(DIFF_URL, json={
            "base": base.id,
            "target": target.id,
            "sample_set": [{"amount_fen": 100000, extra_key: "placeholder-value"}],
        })
        assert resp.status_code == 422, (extra_key, resp.text)


def test_parse_sample_set_synthesises_identifiers():
    """Ids that the preview counts are made up locally, never taken from input."""
    records = parse_sample_set([{"amount_fen": 100}, {"amount_fen": 200}])
    assert [r.contract_id for r in records] == ["sample-contract-1", "sample-contract-2"]
    assert [r.staff_id for r in records] == ["sample-staff-1", "sample-staff-2"]


def test_parse_sample_set_rejects_missing_field():
    """The service-level parser refuses an incomplete record instead of guessing."""
    with pytest.raises(ValueError) as excinfo:
        parse_sample_set([{"channel": "direct"}])
    assert "amount_fen" in str(excinfo.value)


def test_parse_sample_set_caps_row_count():
    with pytest.raises(ValueError) as excinfo:
        parse_sample_set([{"amount_fen": 100}] * (MAX_SAMPLE_ROWS + 1))
    assert "500" in str(excinfo.value)


def test_parse_sample_set_rejects_personal_fields():
    """The service-level parser enforces the same allow-list as the schema."""
    with pytest.raises(ValueError) as excinfo:
        parse_sample_set([{"amount_fen": 100000, "customer_name": "placeholder"}])
    assert "customer_name" in str(excinfo.value)


def test_parse_sample_set_rejects_control_characters():
    """A label carrying control characters is refused, never carried forward.

    channel/member_level are only compared for equality against a rule
    condition and are never concatenated into SQL or evaluated, so there is no
    injection surface; they are still validated so a malformed sample set fails
    loudly at the boundary instead of flowing into the in-memory calculation.
    """
    with pytest.raises(ValueError) as excinfo:
        parse_sample_set([{"amount_fen": 100, "channel": "di\x01rect"}])
    assert "\u63a7\u5236\u5b57\u7b26" in str(excinfo.value)


def test_parse_sample_set_caps_label_length():
    with pytest.raises(ValueError) as excinfo:
        parse_sample_set([{"amount_fen": 100, "member_level": "x" * 65}])
    assert "64" in str(excinfo.value)


def test_parse_sample_set_rejects_string_amount():
    """A string amount is refused at the boundary, never coerced to an int."""
    with pytest.raises(ValueError) as excinfo:
        parse_sample_set([{"amount_fen": "500"}])
    assert "amount_fen" in str(excinfo.value)


def test_parse_sample_set_rejects_float_and_bool_amount():
    for bad in (500.5, True, None):
        with pytest.raises(ValueError) as excinfo:
            parse_sample_set([{"amount_fen": bad}])
        assert "amount_fen" in str(excinfo.value)


def test_parse_sample_set_rejects_out_of_range_amount():
    with pytest.raises(ValueError) as excinfo:
        parse_sample_set([{"amount_fen": -1}])
    assert "amount_fen" in str(excinfo.value)
    with pytest.raises(ValueError) as excinfo:
        parse_sample_set([{"amount_fen": 1_000_000_000_001}])
    assert "amount_fen" in str(excinfo.value)


def test_parse_sample_set_rejects_non_string_label():
    with pytest.raises(ValueError) as excinfo:
        parse_sample_set([{"amount_fen": 100, "channel": 3}])
    assert "channel" in str(excinfo.value)


def test_api_rejects_string_amount_with_422(client, db_session):
    """A string amount never reaches the calculator: the request is a 422."""
    _, base, target = _two_versions(db_session)
    resp = client.post(DIFF_URL, json={
        "base": base.id,
        "target": target.id,
        "sample_set": [{"amount_fen": "500"}],
    })
    assert resp.status_code == 422, resp.text


def test_api_rejects_bad_paid_at_with_422(client, db_session):
    _, base, target = _two_versions(db_session)
    resp = client.post(DIFF_URL, json={
        "base": base.id,
        "target": target.id,
        "sample_set": [{"amount_fen": 100, "paid_at": "not-a-date"}],
    })
    assert resp.status_code == 422, resp.text
    assert "paid_at" in resp.text

