"""Pure in-memory commission calculation used by impact_preview."""
from __future__ import annotations

from app.commission.models.commission_rule_version import CommissionRuleTier


def resolve_tier(amount_fen: int, tiers: list[CommissionRuleTier]) -> CommissionRuleTier | None:
    """Return the highest tier whose lower bound is covered by the amount."""
    applicable = [t for t in tiers if t.from_cents <= amount_fen]
    if not applicable:
        return None
    return max(applicable, key=lambda t: t.from_cents)


def compute_commission_fen(
    amount_fen: int,
    tiers: list[CommissionRuleTier],
    discount_factor: float = 1.0,
    cap_fen: int | None = None,
    alloc_ratio: float = 1.0,
) -> int:
    """Compute the commission for one amount under a rule line.

    Amounts are integer cents. The rate is basis points (10000 = 100%).
    This function never touches the database or any persistence layer.
    """
    tier = resolve_tier(amount_fen, tiers)
    if tier is None or tier.rate_bp == 0:
        return 0
    gross_fen = amount_fen * float(tier.rate_bp) / 10000.0
    adjusted = gross_fen * float(discount_factor) * float(alloc_ratio)
    if cap_fen is not None:
        adjusted = min(adjusted, float(cap_fen))
    if adjusted < 0:
        adjusted = 0
    return int(round(adjusted))