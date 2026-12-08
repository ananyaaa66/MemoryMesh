"""Database schema initialization and reset helpers."""

from __future__ import annotations

from sqlalchemy import Engine

from app.db.models import Base
from app.db.session import get_engine


def init_db(engine: Engine | None = None) -> None:
    """Create all database tables if they do not already exist."""
    target = engine or get_engine()
    Base.metadata.create_all(bind=target)


def reset_db(engine: Engine | None = None) -> None:
    """Drop and recreate all database tables (used for demo reset and tests)."""
    target = engine or get_engine()
    Base.metadata.drop_all(bind=target)
    Base.metadata.create_all(bind=target)
