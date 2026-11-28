"""Shared pytest fixtures: an isolated database per test.

By default the suite runs on an in-memory SQLite database so it needs no
external service. Set TEST_DATABASE_URL (for example a PostgreSQL URL) and the
very same tests run against that server instead, so dialect-specific behaviour
(strict typing, UUID and string length checks, real server cursors) is exercised
rather than masked.
"""
from __future__ import annotations

import os
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.commission.api.deps import issue_token
from app.core.config import get_settings
from app.db import Base, get_db
from app.main import app
from tests.helpers import ACTOR, ORG, SITE

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "").strip()

# The signing key is env-only with no default (see app/core/config.py), so the
# suite sets a throwaway value before the settings singleton is first read.
os.environ.setdefault("AUTH_TOKEN_SECRET", "test-only-secret")
get_settings.cache_clear()


def auth_headers(org_id: str = ORG, site_id: str | None = SITE, subject: str = ACTOR,
                 secret: str | None = None, exp: float | None = None) -> dict:
    """A bearer token for one fabricated tenant, signed with the app secret."""
    payload = {"sub": subject, "org_id": org_id, "exp": exp if exp is not None else time.time() + 3600}
    if site_id is not None:
        payload["site_id"] = site_id
    token = issue_token(payload, secret or get_settings().auth_token_secret)
    return {"Authorization": f"Bearer {token}"}


# Every commission endpoint is tenant-scoped; the tests run as one fabricated
# organisation carrying the token a logged-in admin would present.
TENANT_HEADERS = auth_headers()


def _make_engine():
    if TEST_DATABASE_URL:
        # A real server: one engine for the session, schema rebuilt per test.
        return create_engine(TEST_DATABASE_URL, future=True)
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )


@pytest.fixture()
def db_engine():
    engine = _make_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def db_session(db_engine):
    factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    session = factory()
    yield session
    session.close()


@pytest.fixture()
def client(db_session):
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app, headers=TENANT_HEADERS) as test_client:
        yield test_client
    app.dependency_overrides.clear()
