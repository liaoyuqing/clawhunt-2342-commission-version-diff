"""Align two rule versions by item_code and produce the four diff buckets."""
from __future__ import annotations

from typing import Any, Iterable

from app.commission.schemas.diff import (
    fen_to_display,
    rate_bp_to_display,
    ratio_to_display,
)

SCALAR_FIELDS = ("discount_factor", "cap_fen", "alloc_ratio")
TIER_FIELDS = ("from_cents", "rate_bp")


def _norm(value: Any) -> Any:
    """Normalise Decimal/float values so comparisons are stable."""
    if value is None:
        return None
    if hasattr(value, "quantize"):
        return float(value)
    return value


def _scalar_display(field: str, line: Any) -> Any:
    value = getattr(line, field)
    if value is None:
        return None
    if field == "cap_fen":
        return fen_to_display(value)
    return ratio_to_display(value)


def _tier_display(sub_field: str, value: Any) -> Any:
    if value is None:
        return None
    if sub_field == "from_cents":
        return fen_to_display(value)
    return rate_bp_to_display(value)


def build_line_payload(line: Any, tiers: Iterable[Any]) -> dict:
    ordered = sorted(tiers, key=lambda t: t.tier_index)
    return {
        "item_code": line.item_code,
        "item_name": line.item_name,
        "conditions": dict(line.conditions or {}),
        "priority": line.priority,
        "discount_factor": float(line.discount_factor),
        "discount_factor_display": ratio_to_display(line.discount_factor),
        "cap_fen": line.cap_fen,
        "cap_fen_display": fen_to_display(line.cap_fen) if line.cap_fen is not None else None,
        "alloc_ratio": float(line.alloc_ratio),
        "alloc_ratio_display": ratio_to_display(line.alloc_ratio),
        "tiers": [{
            "tier_index": t.tier_index,
            "from_cents": t.from_cents,
            "from_cents_display": fen_to_display(t.from_cents),
            "rate_bp": t.rate_bp,
            "rate_bp_display": rate_bp_to_display(t.rate_bp),
        } for t in ordered],
    }


def compare_line(
    base_line: Any,
    base_tiers: Iterable[Any],
    target_line: Any,
    target_tiers: Iterable[Any],
) -> list[dict]:
    """Field-by-field comparison.

    Each change names the rule-table column it belongs to in ``field`` (so the
    name matches the database column: ``rate_bp``, ``from_cents``,
    ``discount_factor``, ``cap_fen``, ``alloc_ratio``, or ``conditions.<key>``),
    and carries ``path`` / ``tier_index`` so a tiered column still says exactly
    which tier changed. Callers never have to parse an index out of a name.
    """
    changes: list[dict] = []
    base_tiers = list(base_tiers)
    target_tiers = list(target_tiers)

    for field in SCALAR_FIELDS:
        before = _norm(getattr(base_line, field))
        after = _norm(getattr(target_line, field))
        if before != after:
            changes.append({
                "field": field,
                "section": "line",
                "path": field,
                "tier_index": None,
                "before": before,
                "after": after,
                "before_display": _scalar_display(field, base_line),
                "after_display": _scalar_display(field, target_line),
            })

    base_conditions = dict(base_line.conditions or {})
    target_conditions = dict(target_line.conditions or {})
    for key in sorted(set(base_conditions) | set(target_conditions)):
        before = base_conditions.get(key)
        after = target_conditions.get(key)
        if _norm(before) != _norm(after):
            changes.append({
                "field": f"conditions.{key}",
                "section": "condition",
                "path": f"conditions.{key}",
                "tier_index": None,
                "before": before,
                "after": after,
                "before_display": before,
                "after_display": after,
            })

    base_by_index = {t.tier_index: t for t in base_tiers}
    target_by_index = {t.tier_index: t for t in target_tiers}
    for index in sorted(set(base_by_index) | set(target_by_index)):
        base_tier = base_by_index.get(index)
        target_tier = target_by_index.get(index)
        for sub_field in TIER_FIELDS:
            before = getattr(base_tier, sub_field) if base_tier is not None else None
            after = getattr(target_tier, sub_field) if target_tier is not None else None
            if _norm(before) != _norm(after):
                changes.append({
                    "field": sub_field,
                    "section": "tier",
                    "path": f"tiers[{index}].{sub_field}",
                    "tier_index": index,
                    "before": before,
                    "after": after,
                    "before_display": _tier_display(sub_field, before),
                    "after_display": _tier_display(sub_field, after),
                })
    return changes


def align_versions(base_lines: dict, target_lines: dict) -> dict:
    """base_lines / target_lines map item_code -> (rule_line, tiers)."""
    base_codes = set(base_lines)
    target_codes = set(target_lines)

    added = [build_line_payload(*target_lines[code]) for code in sorted(target_codes - base_codes)]
    removed = [build_line_payload(*base_lines[code]) for code in sorted(base_codes - target_codes)]

    changed: list[dict] = []
    priority_changed: list[dict] = []
    for code in sorted(base_codes & target_codes):
        base_line, base_tiers = base_lines[code]
        target_line, target_tiers = target_lines[code]
        changes = compare_line(base_line, base_tiers, target_line, target_tiers)
        if changes:
            changed.append({
                "item_code": code,
                "item_name": target_line.item_name,
                "changes": changes,
            })
        # Priority is its own bucket and is decided on its own: a line whose only
        # difference is its order still shows up here, and a line that changed a
        # business field *and* its order shows up in both buckets, so the reorder
        # is never hidden behind the field change.
        if base_line.priority != target_line.priority:
            priority_changed.append({
                "item_code": code,
                "before_priority": base_line.priority,
                "after_priority": target_line.priority,
                # Says whether this reordered line also has a value change, so
                # a caller reading only this bucket knows to look it up in
                # changed too. The two buckets never duplicate a line.
                "also_value_changed": bool(changes),
            })

    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "priority_changed": priority_changed,
    }
