"""CLI script to initialize the database and load MemoryMesh demo seed data."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.migrations import init_db  # noqa: E402
from app.db.seed import load_seed_data  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402


def main() -> None:
    """Create schema and seed initial demo graph."""
    init_db()
    with SessionLocal() as session:
        summary = load_seed_data(session, reset=True)
    print(f"Seeded MemoryMesh demo data: {summary}")


if __name__ == "__main__":
    main()
