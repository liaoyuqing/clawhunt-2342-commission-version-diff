"""ORM models for commission rule tables, versions, rule lines and tiers.

Business tables follow the platform-wide contract:
id(UUID) / org_id / site_id / created_at / created_by / updated_at / deleted_at (soft delete).
Money is stored as integer cents (fen).
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, JSON, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.commission.models.base import TimestampMixin, utcnow


class CommissionRuleTable(TimestampMixin, Base):
    __tablename__ = "commission_rule_table"

    name: Mapped[str] = mapped_column(String(128), nullable=False)

    versions: Mapped[list[CommissionRuleVersion]] = relationship(
        back_populates="rule_table", cascade="all, delete-orphan"
    )


class CommissionRuleVersion(TimestampMixin, Base):
    __tablename__ = "commission_rule_version"

    rule_table_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("commission_rule_table.id"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    effective_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    is_active: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    rule_table: Mapped[CommissionRuleTable] = relationship(back_populates="versions")
    lines: Mapped[list[CommissionRuleLine]] = relationship(
        back_populates="rule_version", cascade="all, delete-orphan"
    )


class CommissionRuleLine(TimestampMixin, Base):
    __tablename__ = "commission_rule_line"

    rule_table_id: Mapped[str] = mapped_column(String(36), nullable=False)
    rule_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("commission_rule_version.id"), nullable=False
    )
    item_code: Mapped[str] = mapped_column(String(128), nullable=False)
    item_name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    conditions: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    discount_factor: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False, default=1)
    cap_fen: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    alloc_ratio: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False, default=1)

    rule_version: Mapped[CommissionRuleVersion] = relationship(back_populates="lines")
    tiers: Mapped[list[CommissionRuleTier]] = relationship(
        back_populates="rule_line", cascade="all, delete-orphan"
    )


class CommissionRuleTier(TimestampMixin, Base):
    __tablename__ = "commission_rule_tier"

    rule_line_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("commission_rule_line.id"), nullable=False
    )
    tier_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    from_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    rate_bp: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    rule_line: Mapped[CommissionRuleLine] = relationship(back_populates="tiers")


class CommissionPaymentRecord(TimestampMixin, Base):
    """Payment collection records used by impact_preview (money in cents)."""
    __tablename__ = "commission_payment_record"

    contract_id: Mapped[str] = mapped_column(String(64), nullable=False)
    staff_id: Mapped[str] = mapped_column(String(64), nullable=False)
    amount_fen: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    paid_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    channel: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    member_level: Mapped[str] = mapped_column(String(64), nullable=False, default="")


class CommCalcRecord(TimestampMixin, Base):
    """Settlement calculation records. impact_preview must never write here."""
    __tablename__ = "comm_calc_record"

    rule_table_id: Mapped[str] = mapped_column(String(36), nullable=False)
    rule_version_id: Mapped[str] = mapped_column(String(36), nullable=False)
    item_code: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    staff_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    contract_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    amount_fen: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    calc_fen: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    calculated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)