"""Shared pytest fixtures for MemoryMesh backend tests."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.migrations import init_db
from app.db.session import create_db_engine, get_db, get_session_factory
from app.main import create_app


@pytest.fixture(autouse=True)
def _force_mock_llm_for_tests(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Ensure automated unit/integration tests run deterministically offline."""
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("MEMORYMESH_ENV", "test")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def db_engine() -> Generator[Engine, None, None]:
    """Provide an isolated in-memory SQLite engine per test."""
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    """Provide a SQLAlchemy session bound to the isolated test engine."""
    factory = get_session_factory(db_engine)
    session = factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_engine: Engine) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated test database."""
    factory = get_session_factory(db_engine)
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
