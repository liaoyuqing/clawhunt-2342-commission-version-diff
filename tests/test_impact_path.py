"""impact_preview reports a changed calculation path, not only a changed amount."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.commission.services.impact_preview import SampleRecord, compute_impact_preview


def _line(cap_fen=None, priority=1):
    return SimpleNamespace(
        priority=priority, discount_factor=1.0, cap_fen=cap_fen,
        alloc_ratio=1.0, conditions={},
    )


def _tier(index=1, from_cents=0, rate_bp=300):
    return SimpleNamespace(tier_index=index, from_cents=from_cents, rate_bp=rate_bp)


def _record(amount_fen=100000, contract="C1", staff="S1"):
    return SampleRecord(
        amount_fen=amount_fen, paid_at=datetime.now(timezone.utc) - timedelta(days=1),
        contract_id=contract, staff_id=staff,
    )


def test_same_final_amount_but_different_calculation_path_is_still_affected():
    """A capped line can pay identical cents at two rates; the path still changed.

    Base pays 3% capped at 4000 fen, target pays 5% capped at the same 4000 fen.
    Every record therefore receives exactly the same money, but the rule that
    produced it changed. Comparing the amount alone would report "no impact",
    which would hide a real rule change from the operator.
    """
    base = {"ITEM-A": (_line(cap_fen=4000), [_tier(rate_bp=300)])}
    target = {"ITEM-A": (_line(cap_fen=4000), [_tier(rate_bp=500)])}
    preview = compute_impact_preview(base, target, [_record(amount_fen=200000)], window_days=90)

    assert preview["base_total_fen"] == preview["target_total_fen"] == 4000
    assert preview["total_delta_fen"] == 0
    assert preview["affected_contract_count"] == 1
    assert preview["affected_staff_count"] == 1


def test_only_the_records_whose_tier_applies_changed_are_counted():
    """The 0-2% record is affected; the record on the untouched 5% tier is not."""
    base_tiers = [_tier(1, 0, 200), _tier(2, 100000, 500)]
    target_tiers = [_tier(1, 0, 300), _tier(2, 100000, 500)]
    records = [
        _record(amount_fen=200000, contract="C1", staff="S1"),
        _record(amount_fen=50000, contract="C2", staff="S2"),
    ]
    preview = compute_impact_preview(
        {"ITEM-A": (_line(), base_tiers)},
        {"ITEM-A": (_line(), target_tiers)},
        records,
        window_days=90,
    )

    assert preview["record_count"] == 2
    assert preview["affected_contract_count"] == 1
    assert preview["affected_item_count"] == 1
    # 200000 * 5% == 10000 either way; 50000 * 2% -> 3% == 1000 -> 1500
    assert preview["per_item_delta_fen"] == {"ITEM-A": 500}


def test_per_item_delta_is_broken_down_by_rule_item():
    """The money delta is attributed to the item_code whose rule changed."""
    preview = compute_impact_preview(
        {"ITEM-A": (_line(), [_tier(rate_bp=300)])},
        {"ITEM-A": (_line(), [_tier(rate_bp=500)])},
        [_record()],
        window_days=90,
    )
    assert preview["per_item_delta_fen"] == {"ITEM-A": 5000 - 3000}
    assert preview["affected_item_count"] == 1
