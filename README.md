# MemoryMesh

Conflict-aware, bi-temporal long-term memory system for AI agents (SNH'26 — Problem SNH-AI-03).

## Status

- **M1 Foundation** (Complete): SQLite schema, append-only event log, swappable LLM provider interface (`MockProvider`, `AnthropicProvider`, `OpenAIProvider`), `/health` endpoint, and demo seed loader.

## Quick Start (Backend)

```bash
cd backend
uvicorn app.main:app --reload --port 8000
```

Seed demo data:

```bash
python scripts/seed_demo.py
```

Run tests:

```bash
pytest backend/tests -v
```
