"""Shared pytest fixtures: an isolated database per test.

By default the suite runs on an in-memory SQLite database so it needs no
external service. Set TEST_DATABASE_URL (for example a PostgreSQL URL) and the
very same tests run against that server instead, so dialect-specific behaviour
(strict typing, UUID and string length checks, real server cursors) is exercised
rather than masked.
"""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app
from tests.helpers import ORG, SITE

# Every commission endpoint is tenant-scoped; the tests run as one fabricated
# organisation and send the same two headers a logged-in admin would carry.
TENANT_HEADERS = {"X-Org-Id": ORG, "X-Site-Id": SITE}

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "").strip()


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
