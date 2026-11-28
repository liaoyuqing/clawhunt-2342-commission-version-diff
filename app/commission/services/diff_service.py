"""Orchestration for the version-diff endpoint: load, validate, align, preview."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.commission.models.base import utcnow
from app.core.config import get_settings
from app.commission.repo.commission_calc_record_repo import iter_payment_records
from app.commission.repo.rule_version_repo import get_version, load_lines_with_tiers
from app.commission.schemas.diff import VersionDiffResponse
from app.commission.services.impact_preview import compute_impact_preview, parse_sample_set
from app.commission.services.rule_matcher import align_versions


class DiffError(Exception):
    """Domain error raised for invalid diff requests; mapped to HTTP 422."""

    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _version_ref(version) -> dict:
    return {
        "id": version.id,
        "version_no": version.version_no,
        "name": version.name,
        "rule_table_id": version.rule_table_id,
    }


def build_diff(
    db: Session,
    base_id: str,
    target_id: str,
    sample_set: list[dict] | None = None,
    org_id: str | None = None,
    site_id: str | None = None,
) -> dict:
    """Build the four diff buckets plus the read-only impact preview.

    ``sample_set`` replaces the last-N-day payment records with a caller-supplied
    fabricated data set. Either way the preview runs purely in memory.

    ``org_id`` / ``site_id`` come from the authenticated admin context and are
    pushed down into every query: both versions are looked up inside that tenant
    only, the two versions must belong to the same organisation, and the payment
    window is filtered by the same org (and site, when present). A caller can
    therefore never read another organisation rule table or collection, even
    with a known uuid.
    """
    base = get_version(db, base_id, org_id=org_id, site_id=site_id)
    if base is None:
        raise DiffError(f"base 版本不存在或不属于当前租户: {base_id}")
    target = get_version(db, target_id, org_id=org_id, site_id=site_id)
    if target is None:
        raise DiffError(f"target 版本不存在或不属于当前租户: {target_id}")

    if base.org_id != target.org_id:
        raise DiffError(
            f"base 与 target 必须属于同一租户: base={base.org_id} target={target.org_id}",
        )

    if base.rule_table_id != target.rule_table_id:
        raise DiffError(
            "base 与 target 必须属于同一规则表："
            f"base 属规则表 {base.rule_table_id}，target 属规则表 {target.rule_table_id}",
        )

    base_lines = load_lines_with_tiers(db, base.id)
    target_lines = load_lines_with_tiers(db, target.id)
    alignment = align_versions(base_lines, target_lines)

    settings = get_settings()
    window_days = settings.impact_window_days
    truncated = False
    if sample_set is not None:
        try:
            payment_records = parse_sample_set(sample_set)
        except ValueError as exc:
            raise DiffError(f"sample_set 不合法：{exc}") from exc
        impact_source = "sample_set"
    else:
        # The window is streamed, never loaded as one list: a tenant with a very
        # large collection history still gets a bounded, predictable answer.
        cutoff = utcnow() - timedelta(days=window_days)
        payment_records = iter_payment_records(
            db,
            cutoff,
            org_id=base.org_id,
            site_id=base.site_id or None,
            batch_size=settings.impact_batch_size,
            max_records=settings.impact_max_records,
        )
        impact_source = "payment_records"

    try:
        impact_preview = compute_impact_preview(
            base_lines, target_lines, payment_records, window_days
        )
    except ValueError as exc:
        # A bad window is a domain error, never a 500: it surfaces as HTTP 422
        # like every other invalid diff request.
        raise DiffError(str(exc)) from exc
    impact_preview["source"] = impact_source
    if impact_source == "payment_records" and impact_preview["record_count"] >= settings.impact_max_records:
        truncated = True
    impact_preview["truncated"] = truncated

    payload = {
        "base_version": _version_ref(base),
        "target_version": _version_ref(target),
        "rule_table_id": base.rule_table_id,
        **alignment,
        "impact_preview": impact_preview,
    }
    return VersionDiffResponse(**payload).model_dump()
