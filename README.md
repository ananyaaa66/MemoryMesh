# MemoryMesh

**Conflict-aware, bi-temporal long-term memory system for AI agents** (SNH'26 — Problem `SNH-AI-03`).

Conventional agent memory (`store -> retrieve -> generate`) breaks when facts expire, contradict, arrive out of order, vary by context, or come from unreliable sources. **MemoryMesh** decides whether each incoming claim should **CREATE, REPLACE, MODIFY, COEXIST with, REJECT, or mark DISPUTED** against existing knowledge — while tracking bi-temporal validity (`valid_from`/`valid_to` vs. `recorded_at`/`superseded_at`), source-trust-weighted confidence math, and downstream dependency staleness.

## Architecture

```mermaid
flowchart LR
    A["Incoming Fact (Text / JSON / Log / Chat)"] --> B["Extractor (Claim + Inferred Deps)"]
    B --> C["Candidate Finder (Exact + Semantic)"]
    C --> D["Rules Engine (R1-R7)"]
    D -->|Unambiguous| F["Bi-Temporal Memory Graph (SQLite + NetworkX)"]
    D -->|R8 Ambiguous| E["LLM Adjudicator (Mock / Anthropic / OpenAI)"]
    E --> F
    F --> G["Dependency Propagator (BFS Staleness)"]
    F --> H["Append-Only Event Log + SSE Stream"]
    F --> I["Time & Context Retriever (Ask + Warnings)"]
```

## Key Capabilities

1. **Bi-Temporal Memory**: Separate real-world validity (`True at`) from system knowledge time (`Known at`), with live timeline scrubbing.
2. **Explainable 4-Way Decision Engine (`R1`–`R8`)**: Deterministic rules run first with full pass/fail trace (`Why` stepper); `R8` invokes a Pydantic-validated LLM adjudicator only on ambiguous conflicts (falling back to `DISPUTED` on schema failure).
3. **Dependency Invalidation**: Explicit and inferred dependency edges trigger BFS staleness propagation with hop tracking and re-verification.
4. **Visible Confidence Math**: Source trust defaults (`monitoring`/`config` 0.95, `document` 0.85, `human` 0.75, `chat` 0.55, `unknown` 0.40), corroboration boost, contradiction penalty, and half-life time decay.
5. **60-Case Benchmark Suite**: Reproducible evaluation comparing MemoryMesh against **B1 (Naive Append + Embeddings)** and **B2 (Latest-Write-Wins)** (`100.0%` decision accuracy, `0.0%` stale-answer rate vs. `58.3%` and `48.3%` for baselines).

## Quick Start

### 1. Backend (FastAPI + SQLite)
```bash
cd backend
cp ../.env.example ../.env
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (React + Vite + Tailwind + Force-Graph)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

### 3. Run Tests & Benchmark
```bash
pytest backend/tests -v
python backend/benchmark/run.py
```

## Keyboard Shortcuts (UI)
- `/` — Focus "Teach MemoryMesh" ingest box
- `Ctrl+K` / `Cmd+K` — Focus global Ask bar
- `T` — Focus Timeline scrubber
- `Space` — Advance Demo Script step (when Demo mode is active)

## Documentation
- [Architecture](docs/architecture.md)
- [Architectural Decisions](docs/decisions.md)
- [Benchmark Report](docs/benchmark.md)
