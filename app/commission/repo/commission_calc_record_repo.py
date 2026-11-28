"""Read access to comm_calc_record and the payment records used by impact_preview."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.commission.models.commission_rule_version import CommCalcRecord, CommissionPaymentRecord


def count_comm_calc_records(db: Session) -> int:
    """Count live comm_calc_record rows. Used by the read-only assertion."""
    stmt = select(func.count()).select_from(CommCalcRecord).where(CommCalcRecord.deleted_at.is_(None))
    return int(db.execute(stmt).scalar_one())


def load_payment_records(db: Session) -> list[CommissionPaymentRecord]:
    stmt = (
        select(CommissionPaymentRecord)
        .where(CommissionPaymentRecord.deleted_at.is_(None))
        .order_by(CommissionPaymentRecord.paid_at)
    )
    return list(db.execute(stmt).scalars().all())