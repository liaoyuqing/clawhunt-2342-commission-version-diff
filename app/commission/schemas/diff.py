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
    ``alloc_ratio``, ``conditions.<key>``, or ``tier`` for a whole tier that
    appeared or disappeared. ``section`` says which part of the rule row it
    belongs to, ``path`` locates it precisely, ``tier_index`` is set only for
    tiered columns, and ``change_type`` is set only for a structural tier
    add/remove so a caller can tell it apart from a column value change.
    """

    field: str
    section: str = "line"
    path: str = ""
    tier_index: Optional[int] = None
    # Set only when the change is a whole tier appearing or disappearing, so a
    # caller can tell a structural tier add/remove from a column value change.
    change_type: Optional[str] = None
    before: Any = None
    after: Any = None
    before_display: Any = None
    after_display: Any = None


class ChangedLine(BaseModel):
    """A line that exists in both versions with at least one column change.

    ``changes`` is the ordered, fully detailed list and is always authoritative.
    Two extra views are exposed so no caller has to walk it:

    - ``changes_by_path`` — COMPLETE and collision-free: every change keyed by
      its unique path (``rate_bp``, ``tiers[tier_index=2].rate_bp``, ...). A column changed
      in several tiers is fully represented here and nothing is overwritten.
    - ``<column>`` — a convenience view named after the rule-table column
      (``rate_bp``, ``priority`` ...) that is ALWAYS a list of every change of
      that column in path order. A column changed in several tiers lists all
      of them (tier 1 and tier 2), so the shortcut never hides a change.
    """

    model_config = ConfigDict(extra="allow")

    item_code: str
    item_name: str
    changes: list[FieldChange]


class PriorityChangedLine(BaseModel):
    """A line whose *only* difference is its position in the evaluation order.

    The buckets are strictly disjoint: a line appears in exactly one of
    ``changed`` and ``priority_changed``. A line that moved and also changed a
    value is reported in ``changed`` with a normal ``priority`` field change
    (section "line", path "priority"), so no caller has to correlate two
    buckets to learn that a line was reordered.
    """

    item_code: str
    before_priority: int
    after_priority: int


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

    Only these four transaction fields exist, and none of them is an
    identifier. ``extra="forbid"`` makes any other key a 422, so a name, phone
    number, e-mail address, identity number, contract id or staff id cannot
    enter the preview through the request body at all — a caller cannot use
    this endpoint to probe whether an identifier exists.
    """

    model_config = ConfigDict(extra="forbid")

    # strict=True keeps a string such as "500" (or 500.5) out at the boundary:
    # the in-memory calculator only ever sees a real integer number of cents.
    amount_fen: int = Field(strict=True)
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