"""Shared model mixin implementing the platform-wide business column contract."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column


def new_uuid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    """Current UTC time as a NAIVE datetime.

    Every timestamp column in this project is naive UTC by construction: the value
    comes from UTC, never from local wall-clock time, and it is stored without a
    tzinfo so PostgreSQL ``timestamp without time zone`` and SQLite agree. Use
    this helper (or :func:`as_utc_naive`) instead of ``datetime.utcnow()`` so the
    "naive" part is a documented decision rather than an accident.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def as_utc_naive(value: datetime) -> datetime:
    """Normalise any datetime to the naive-UTC convention used by the database.

    An aware value is converted to UTC and stripped; a naive value is taken to
    already be UTC (which it is, because everything writing here goes through
    :func:`utcnow`). Comparing a naive cutoff with an aware column value would
    otherwise raise TypeError on some drivers and silently exclude rows on
    others, so every comparison goes through this one function.
    """
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


class TimestampMixin:
    """id(UUID) / org_id / site_id / created_at / created_by / updated_at / deleted_at."""

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    org_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    site_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)