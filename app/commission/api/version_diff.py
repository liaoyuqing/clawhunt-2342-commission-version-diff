"""GET / POST /api/admin/commission/versions/diff."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.commission.schemas.diff import VersionDiffRequest, VersionDiffResponse
from app.commission.services.diff_service import DiffError, build_diff

router = APIRouter(prefix="/api/admin/commission", tags=["commission"])

SUMMARY = "提成规则版本对比与影响预估"
DESCRIPTION = (
    "按 item_code 对齐两个版本，返回 added/removed/changed/priority_changed 与 impact_preview。"
    "impact_preview 默认读取最近 N 天回款记录；POST 可用 sample_set 传入虚构样例集。"
    "试算全程在内存中进行，不写入 comm_calc_record。"
)


@router.get(
    "/versions/diff",
    response_model=VersionDiffResponse,
    summary=SUMMARY,
    description=DESCRIPTION,
)
def versions_diff(
    base: str = Query(..., description="base 版本 id"),
    target: str = Query(..., description="target 版本 id"),
    db: Session = Depends(get_db),
) -> VersionDiffResponse:
    try:
        payload = build_diff(db, base, target)
    except DiffError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return VersionDiffResponse(**payload)


@router.post(
    "/versions/diff",
    response_model=VersionDiffResponse,
    summary=SUMMARY,
    description=DESCRIPTION,
)
def versions_diff_with_sample(
    body: VersionDiffRequest,
    db: Session = Depends(get_db),
) -> VersionDiffResponse:
    """Same comparison, but the caller supplies the fabricated sample set.

    The sample set is used only in memory; no payment or calculation record is
    created for it.
    """
    sample_set = None
    if body.sample_set is not None:
        sample_set = [row.model_dump() for row in body.sample_set]
    try:
        payload = build_diff(db, body.base, body.target, sample_set=sample_set)
    except DiffError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return VersionDiffResponse(**payload)
