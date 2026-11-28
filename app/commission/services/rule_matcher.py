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


def _tier_snapshot(tier: Any) -> dict | None:
    """A whole tier as it exists (or None when the tier is absent)."""
    if tier is None:
        return None
    return {"from_cents": tier.from_cents, "rate_bp": tier.rate_bp}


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

    def _content(tier: Any) -> tuple:
        return (_norm(tier.from_cents), _norm(tier.rate_bp))

    base_by_index = {t.tier_index: t for t in base_tiers}
    target_by_index = {t.tier_index: t for t in target_tiers}

    # Pass 1: pair up tiers that are IDENTICAL in content, even when their
    # tier_index moved. Inserting a tier in the middle renumbers the tiers after
    # it; without this pass every shifted tier would look like a value change.
    unmatched_base = dict(base_by_index)
    unmatched_target = dict(target_by_index)
    for base_index in sorted(unmatched_base):
        for target_index in sorted(unmatched_target):
            if _content(unmatched_base[base_index]) == _content(unmatched_target[target_index]):
                del unmatched_base[base_index]
                del unmatched_target[target_index]
                break

    # Pass 2: whatever is left and sits at the same tier_index on both sides is
    # a genuine column-level modification of that tier.
    for index in sorted(set(unmatched_base) & set(unmatched_target)):
        base_tier = unmatched_base.pop(index)
        target_tier = unmatched_target.pop(index)
        for sub_field in TIER_FIELDS:
            before = getattr(base_tier, sub_field)
            after = getattr(target_tier, sub_field)
            if _norm(before) != _norm(after):
                changes.append({
                    "field": sub_field,
                    "section": "tier",
                    "path": f"tiers[tier_index={index}].{sub_field}",
                    "tier_index": index,
                    "before": before,
                    "after": after,
                    "before_display": _tier_display(sub_field, before),
                    "after_display": _tier_display(sub_field, after),
                })

    # Pass 3: any tier with no counterpart at all is one structural add/remove
    # carrying the whole tier, never a per-column value change.
    for index in sorted(set(unmatched_base) | set(unmatched_target)):
        base_tier = unmatched_base.get(index)
        target_tier = unmatched_target.get(index)
        if base_tier is None or target_tier is None:
            # Structural add or removal of a whole tier. It is reported as ONE
            # tier-level change carrying the whole tier on both sides, not
            # expanded into one from_cents / rate_bp change per column. This is
            # what keeps a tier inserted or dropped in the middle from looking
            # like a value change on every following tier: a tier only takes
            # part in a column-by-column comparison when it exists on BOTH
            # sides. The tier_index still names the exact position.
            changes.append({
                "field": "tier",
                "section": "tier",
                "path": f"tiers[tier_index={index}]",
                "tier_index": index,
                "change_type": "tier_added" if base_tier is None else "tier_removed",
                "before": _tier_snapshot(base_tier),
                "after": _tier_snapshot(target_tier),
                "before_display": _tier_snapshot(base_tier),
                "after_display": _tier_snapshot(target_tier),
            })
            continue
        continue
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
        reordered = base_line.priority != target_line.priority
        if changes:
            if reordered:
                # priority is a rule-line column like any other, so a reorder on
                # a line that also changed a value is reported as a normal field
                # change of that column, in the same bucket. A line whose only
                # difference is the order goes to priority_changed instead.
                changes.insert(0, {
                    "field": "priority",
                    "section": "line",
                    "path": "priority",
                    "tier_index": None,
                    "before": base_line.priority,
                    "after": target_line.priority,
                    "before_display": str(base_line.priority),
                    "after_display": str(target_line.priority),
                })
            entry = {
                "item_code": code,
                "item_name": target_line.item_name,
                "changes": changes,
            }
            # Two complete, non-lossy views of the same changes are exposed so
            # no caller has to walk the list and nothing is ever dropped:
            #   changes_by_path — every change keyed by its unique path
            #     (``rate_bp``, ``tiers[tier_index=2].rate_bp``).
            #   <column name> — ALWAYS a list of every change of that column,
            #     in path order, so a column changed in several tiers lists all
            #     of them (tier 1 and tier 2) rather than only the first.
            def _view(change: dict) -> dict:
                return {
                    "section": change["section"],
                    "path": change["path"],
                    "tier_index": change["tier_index"],
                    "before": change["before"],
                    "after": change["after"],
                    "before_display": change["before_display"],
                    "after_display": change["after_display"],
                }

            entry["changes_by_path"] = {c["path"]: _view(c) for c in changes}
            by_field: dict[str, list[dict]] = {}
            for change in changes:
                by_field.setdefault(change["field"], []).append(change)
            for field_name, group in by_field.items():
                if field_name in ("item_code", "item_name", "changes",
                                  "changes_by_path"):
                    continue  # never shadow the envelope keys
                entry[field_name] = [_view(c) for c in group]
            changed.append(entry)
        elif reordered:
            # Order-only difference: nothing else changed, so this line is
            # reported in priority_changed and *not* in changed. The buckets are
            # strictly disjoint — one line appears in exactly one of them, and a
            # reorder is never expressed as a flag on another bucket.
            priority_changed.append({
                "item_code": code,
                "before_priority": base_line.priority,
                "after_priority": target_line.priority,
            })

    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "priority_changed": priority_changed,
    }
