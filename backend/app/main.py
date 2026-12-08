"""FastAPI application entry point for MemoryMesh."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.routes import router as api_router
from app.core.config import get_settings
from app.core.sse import sse_broadcaster
from app.db.migrations import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize database schema and SSE broadcaster on startup."""
    init_db()
    sse_broadcaster.ensure_registered()
    yield


def create_app() -> FastAPI:
    """Create and configure the MemoryMesh FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title="MemoryMesh API",
        description="Conflict-aware bi-temporal long-term memory system for AI agents",
        version=__version__,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=r"https://.*\.vercel\.app",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)
    return app


app = create_app()
