# MemoryMesh Architecture

MemoryMesh is a conflict-aware, bi-temporal long-term memory engine for AI agents.

## Pipeline Overview

1. **Extractor** (`backend/app/engine/extractor.py`) parses incoming text or JSON into a structured `Claim`.
2. **Candidate Finder** (`backend/app/engine/candidates.py`) locates existing memories by exact `(entity, attribute)` match and semantic similarity.
3. **Conflict Resolver** (`backend/app/engine/rules.py`, `resolver.py`) evaluates deterministic rules `R1`–`R7` first, falling back to LLM adjudication (`R8`) only on ambiguous cases.
4. **Bi-Temporal Graph** (`backend/app/db/models.py`) stores `valid_from`/`valid_to` (real-world validity) alongside `recorded_at`/`superseded_at` (system knowledge time), plus provenance, confidence breakdowns, contradictions, and dependencies.
5. **Dependency Propagator** (`backend/app/engine/propagator.py`) runs BFS along dependency edges when a memory changes and flags downstream memories as `stale`.
6. **Event Log** (`backend/app/core/events.py`) records every state mutation in an append-only `events` table to drive time travel, UI animations, and explanations.
