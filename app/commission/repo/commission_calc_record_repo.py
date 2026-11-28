"""Read access to comm_calc_record and the payment records used by impact_preview."""
from __future__ import annotations

from datetime import datetime
from typing import Iterator

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.commission.models.commission_rule_version import CommCalcRecord, CommissionPaymentRecord


def count_comm_calc_records(db: Session) -> int:
    """Count live comm_calc_record rows. Used by the read-only assertion."""
    stmt = select(func.count()).select_from(CommCalcRecord).where(CommCalcRecord.deleted_at.is_(None))
    return int(db.execute(stmt).scalar_one())


def iter_payment_records(
    db: Session,
    cutoff: datetime,
    org_id: str,
    site_id: str | None = None,
    batch_size: int = 1000,
    max_records: int = 50000,
) -> Iterator[CommissionPaymentRecord]:
    """Stream the payment records inside the preview window.

    Rows are pulled in fixed-size batches (SQLAlchemy yield_per, which uses a
    server-side cursor on PostgreSQL) and handed to the caller one at a time, so
    the preview never materialises the whole window as a single list.
    max_records is a hard ceiling: a tenant whose window grows far past it gets a
    bounded answer flagged as truncated instead of an out-of-memory failure.
    """
    # The window is always scoped to one tenant: the preview can never read
    # another org's payment records, even if the rule tables happen to share ids.
    conditions = [
        CommissionPaymentRecord.deleted_at.is_(None),
        CommissionPaymentRecord.paid_at >= cutoff,
        CommissionPaymentRecord.org_id == org_id,
    ]
    if site_id is not None:
        conditions.append(CommissionPaymentRecord.site_id == site_id)
    stmt = (
        select(CommissionPaymentRecord)
        .where(*conditions)
        .order_by(CommissionPaymentRecord.paid_at, CommissionPaymentRecord.id)
    )
    result = db.execute(stmt.execution_options(yield_per=batch_size))
    produced = 0
    for row in result.scalars():
        if produced >= max_records:
            return
        produced += 1
        yield row