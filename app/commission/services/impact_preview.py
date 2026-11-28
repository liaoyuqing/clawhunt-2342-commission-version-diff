"""Impact preview: recompute recent payment collections under both versions.

The whole computation is in-memory. No row is ever written to comm_calc_record
or to any other table; the function only reads the supplied records.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Iterable

from app.commission.models.base import as_utc_naive, utcnow
from app.commission.schemas.diff import fen_to_display
from app.commission.services.commission_calculator import compute_commission_fen, resolve_tier


# Only these keys are accepted in a request-supplied sample set. Anything else is
# rejected, so a caller cannot smuggle a name, phone number, e-mail address,
# identity number or any other personal field into the preview. Identifiers are
# rejected too: the preview must not become an oracle that tells a caller whether
# some contract or staff id exists.
ALLOWED_SAMPLE_FIELDS = frozenset({
    "amount_fen",
    "paid_at",
    "channel",
    "member_level",
})

# A sample set is a hand-written preview input, not a data import: a few hundred
# rows are plenty and anything larger is refused instead of being computed.
MAX_SAMPLE_ROWS = 500

# Free-text labels (channel, member_level) are only ever compared for equality
# against a rule condition, never concatenated into SQL or evaluated, so they
# carry no injection surface. They are still bounded and stripped of control
# characters so a malformed sample set is refused up front instead of being
# carried into the in-memory calculation.
MAX_LABEL_LEN = 64

# The preview window is bounded on both sides. A zero or negative window would
# put the cutoff in the future (an empty, misleading preview); an unbounded one
# would let a caller ask for decades of history. 10 years is far beyond any real
# impact review, and the row count is additionally capped by max_records.
MAX_WINDOW_DAYS = 3660

# Upper bound for one fabricated payment amount, in cents (10 billion yuan).
# Keeps the in-memory totals far away from any overflow while still allowing
# realistic preview values.
MAX_AMOUNT_FEN = 1_000_000_000_000


def _clean_label(name: str, raw: Any, index: int) -> str:
    if raw is not None and not isinstance(raw, str):
        raise ValueError(f"sample_set[{index}].{name} 必须是字符串，收到 {type(raw).__name__}")
    text = (raw or "").strip()
    if len(text) > MAX_LABEL_LEN:
        raise ValueError(
            f"sample_set[{index}].{name} 超过 {MAX_LABEL_LEN} 个字符"
        )
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ValueError(f"sample_set[{index}].{name} 含控制字符")
    return text


@dataclass
class SampleRecord:
    """A fabricated payment record supplied by the caller.

    It mirrors only the value fields impact_preview needs from
    commission_payment_record, so the caller can preview a rule change before any
    real collection exists. The contract/staff ids are *made up locally* from the
    row position (sample-1, sample-2 ...): they are never read from the request
    and never used to look anything up, so the endpoint cannot be used to probe
    whether an identifier exists.
    """

    amount_fen: int
    paid_at: datetime
    channel: str = ""
    member_level: str = ""
    contract_id: str = ""
    staff_id: str = ""


def line_matches(line: Any, record: Any) -> bool:
    """A rule line applies when every condition dimension equals the record's value."""
    conditions = line.conditions or {}
    for key, expected in conditions.items():
        actual = getattr(record, key, None)
        if actual is None:
            return False
        if actual != expected:
            return False
    return True


def _calc_detail(lines_by_code: dict, record: Any) -> tuple[int, tuple]:
    """Return (commission_fen, calculation_path) for one record.

    The second element is a signature of *how* the amount was produced: which
    rule line matched, which tier was selected, the rate, the discount, the cap
    and the allocation ratio. Two rule versions can produce the same final
    amount through a different path (a shifted tier boundary, a different rate
    that the cap then flattens, another line taking over), and that is still an
    impact the preview must report. Comparing only the amount would hide it.
    """
    matched = [
        (code, lines_by_code[code])
        for code in lines_by_code
        if line_matches(lines_by_code[code][0], record)
    ]
    if not matched:
        return 0, ("no-line",)
    matched.sort(key=lambda item: item[1][0].priority)
    code, (line, tiers) = matched[0]
    tier = resolve_tier(record.amount_fen, tiers)
    amount = compute_commission_fen(
        record.amount_fen, tiers, line.discount_factor, line.cap_fen, line.alloc_ratio
    )
    path = (
        code,
        None
        if tier is None
        else (
            getattr(tier, "tier_index", None),
            getattr(tier, "from_cents", None),
            getattr(tier, "rate_bp", None),
        ),
        float(line.discount_factor),
        None if line.cap_fen is None else int(line.cap_fen),
        float(line.alloc_ratio),
    )
    return amount, path


def _calc_for_record(lines_by_code: dict, record: Any) -> int:
    """Backwards-compatible helper: the commission amount only."""
    return _calc_detail(lines_by_code, record)[0]


def compute_impact_preview(
    base_lines: dict,
    target_lines: dict,
    payment_records: Iterable[Any],
    window_days: int = 90,
    now: datetime | None = None,
) -> dict:
    if window_days < 1:
        # A non-positive window would put the cutoff in the future and silently
        # drop every record, yielding a misleading empty preview. Refuse it.
        raise ValueError(f"window_days 必须为正整数，收到 {window_days}")
    if window_days > MAX_WINDOW_DAYS:
        # An enormous window is a request for an unbounded read. Refuse it up
        # front instead of pulling an arbitrarily large slice of history.
        raise ValueError(
            f"window_days 不得超过 {MAX_WINDOW_DAYS}，收到 {window_days}"
        )
    now = as_utc_naive(now) if now is not None else utcnow()
    cutoff = now - timedelta(days=window_days)

    base_total_fen = 0
    target_total_fen = 0
    used_records = 0
    affected_staff: set[str] = set()
    affected_contracts: set[str] = set()
    per_item_delta: dict[str, int] = {}

    for record in payment_records:
        paid_at = getattr(record, "paid_at", None)
        if paid_at is None or as_utc_naive(paid_at) < cutoff:
            continue
        used_records += 1
        base_amount, base_path = _calc_detail(base_lines, record)
        target_amount, target_path = _calc_detail(target_lines, record)
        base_total_fen += base_amount
        target_total_fen += target_amount
        # A record is affected when either the money changes or the way it was
        # computed changes (another tier boundary, rate, cap or rule line): the
        # second case is invisible in the totals but is still a rule impact.
        if base_amount != target_amount or base_path != target_path:
            affected_staff.add(record.staff_id)
            affected_contracts.add(record.contract_id)
            per_item_delta[base_path[0]] = per_item_delta.get(base_path[0], 0) + (
                target_amount - base_amount
            )

    total_delta_fen = target_total_fen - base_total_fen
    return {
        "window_days": window_days,
        "record_count": used_records,
        "base_total_fen": base_total_fen,
        "target_total_fen": target_total_fen,
        "total_delta_fen": total_delta_fen,
        "total_delta_display": fen_to_display(total_delta_fen),
        "affected_staff_count": len(affected_staff),
        "affected_contract_count": len(affected_contracts),
        "affected_item_count": len(per_item_delta),
        "per_item_delta_fen": per_item_delta,
    }


def parse_sample_set(raw: list[dict] | None, now: datetime | None = None) -> list[SampleRecord]:
    """Turn a request-supplied fabricated sample set into in-memory records.

    Anything that does not look like a payment record is rejected so a malformed
    sample set cannot silently change the preview. Nothing is persisted.
    """
    if not raw:
        return []
    if len(raw) > MAX_SAMPLE_ROWS:
        raise ValueError(
            f"sample_set 最多 {MAX_SAMPLE_ROWS} 行，收到 {len(raw)} 行"
        )
    now = as_utc_naive(now) if now is not None else utcnow()
    records: list[SampleRecord] = []
    for index, row in enumerate(raw):
        if not isinstance(row, dict):
            raise ValueError(f"sample_set[{index}] 必须是对象")
        extra = sorted(set(row) - ALLOWED_SAMPLE_FIELDS)
        if extra:
            raise ValueError(
                f"sample_set[{index}] 含不允许的字段 {extra}；"
                "样例集只接受虚构的交易字段，不接受任何个人信息字段，"
                "也不接受 contract_id / staff_id 这类标识字段"
            )
        if "amount_fen" not in row:
            raise ValueError(f"sample_set[{index}] 缺少字段 amount_fen")
        amount_fen = row["amount_fen"]
        # Strict integer type: a str, float or bool would either raise deep in
        # the calculator or be silently truncated, so refuse it here instead.
        if isinstance(amount_fen, bool) or not isinstance(amount_fen, int):
            raise ValueError(
                f"sample_set[{index}].amount_fen 必须是整数分，收到 {type(amount_fen).__name__}"
            )
        if amount_fen < 0 or amount_fen > MAX_AMOUNT_FEN:
            raise ValueError(
                f"sample_set[{index}].amount_fen 超出 [0, {MAX_AMOUNT_FEN}]"
            )
        paid_at_raw = row.get("paid_at")
        if paid_at_raw in (None, ""):
            paid_at = now
        elif isinstance(paid_at_raw, datetime):
            paid_at = paid_at_raw
        else:
            try:
                paid_at = datetime.fromisoformat(str(paid_at_raw).replace("Z", "+00:00")).replace(tzinfo=None)
            except ValueError as exc:
                raise ValueError(f"sample_set[{index}].paid_at 不是合法时间") from exc
        # Identifiers are synthesised from the row position, never taken from the
        # request: the preview needs them only to count affected parties.
        records.append(SampleRecord(
            contract_id=f"sample-contract-{index + 1}",
            staff_id=f"sample-staff-{index + 1}",
            amount_fen=amount_fen,
            paid_at=paid_at,
            channel=_clean_label("channel", row.get("channel"), index),
            member_level=_clean_label("member_level", row.get("member_level"), index),
        ))
    return records
