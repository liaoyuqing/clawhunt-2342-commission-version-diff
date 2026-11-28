"""Pydantic response schemas and amount/rate formatting helpers."""
from __future__ import annotations

from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field


def fen_to_display(fen: int) -> str:
    """Format an integer cent amount as a 2-decimal display string, e.g. 1250 -> '12.50 元'."""
    sign = "-" if fen < 0 else ""
    cents = abs(int(fen))
    return f"{sign}{cents // 100}.{cents % 100:02d} 元"


def rate_bp_to_display(rate_bp: int) -> str:
    """Format a basis-point rate, e.g. 500 -> '5.00%'."""
    return f"{float(rate_bp) / 100.0:.2f}%"


def ratio_to_display(ratio: Any) -> str:
    """Format a decimal ratio, e.g. 1 -> '1.0000'."""
    return f"{float(ratio):.4f}"


class TierPayload(BaseModel):
    tier_index: int
    from_cents: int
    from_cents_display: str
    rate_bp: int
    rate_bp_display: str


class RuleLinePayload(BaseModel):
    item_code: str
    item_name: str
    conditions: dict[str, Any] = Field(default_factory=dict)
    priority: int
    discount_factor: float
    discount_factor_display: str
    cap_fen: int | None
    cap_fen_display: str | None
    alloc_ratio: float
    alloc_ratio_display: str
    tiers: list[TierPayload]


class FieldChange(BaseModel):
    """One changed column.

    ``field`` is the rule-table column name and matches the database column:
    ``from_cents``, ``rate_bp``, ``discount_factor``, ``cap_fen``,
    ``alloc_ratio``, or ``conditions.<key>``. ``section`` says which part of the
    rule row it belongs to, ``path`` locates it precisely, and ``tier_index`` is
    set only for tiered columns so the exact tier is never ambiguous.
    """

    field: str
    section: str = "line"
    path: str = ""
    tier_index: Optional[int] = None
    before: Any = None
    after: Any = None
    before_display: Any = None
    after_display: Any = None


class ChangedLine(BaseModel):
    item_code: str
    item_name: str
    changes: list[FieldChange]


class PriorityChangedLine(BaseModel):
    """A line whose position in the evaluation order changed.

    The two buckets are independent dimensions keyed by item_code:
    ``changed`` answers "did any business value change"; ``priority_changed``
    answers "did the order change". ``also_value_changed`` says whether this
    reordered line also has a value change, so a caller reading only this
    bucket knows it must look the line up in changed as well. No line is
    duplicated inside either bucket.
    """

    item_code: str
    before_priority: int
    after_priority: int
    also_value_changed: bool = False


class ImpactPreview(BaseModel):
    window_days: int
    source: str = "payment_records"
    # True when the window hit the record ceiling, so the caller knows the
    # preview covers only the first N records of the window rather than all.
    truncated: bool = False
    record_count: int
    base_total_fen: int
    target_total_fen: int
    total_delta_fen: int
    total_delta_display: str
    affected_staff_count: int
    affected_contract_count: int


class VersionRef(BaseModel):
    id: str
    version_no: int
    name: str
    rule_table_id: str


class SamplePaymentIn(BaseModel):
    """One fabricated payment record supplied with the request.

    Only these six transaction fields exist. ``extra="forbid"`` makes any other
    key a 422, so a name, phone number, e-mail address or any other personal
    field cannot enter the preview through the request body at all.
    """

    model_config = ConfigDict(extra="forbid")

    contract_id: str
    staff_id: str
    amount_fen: int
    paid_at: Optional[str] = None
    channel: str = ""
    member_level: str = ""


class VersionDiffRequest(BaseModel):
    """Request body for the POST variant, which accepts a fabricated sample set."""

    base: str
    target: str
    sample_set: Optional[List[SamplePaymentIn]] = None


class VersionDiffResponse(BaseModel):
    base_version: VersionRef
    target_version: VersionRef
    rule_table_id: str
    added: list[RuleLinePayload]
    removed: list[RuleLinePayload]
    changed: list[ChangedLine]
    priority_changed: list[PriorityChangedLine]
    impact_preview: ImpactPreview