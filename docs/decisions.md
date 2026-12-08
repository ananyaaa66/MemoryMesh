# Architectural Decisions

## M1 Foundation

1. **Offline-first LLM default (`LLM_PROVIDER=mock`)**:
   - While `AnthropicProvider` and `OpenAIProvider` are supported and selectable via `LLM_PROVIDER`, `.env.example` and `Settings` default to `mock` so tests, local development, and offline demos never fail due to missing API keys or network restrictions.
2. **Zero-dependency HTTP clients for Anthropic & OpenAI**:
   - `AnthropicProvider` and `OpenAIProvider` use `httpx` directly instead of requiring the `anthropic` package at import time, keeping M1 lightweight and avoiding unnecessary runtime dependencies while preserving the swappable `BaseLLMProvider` interface.
3. **Monotonic `seq` column on `events`**:
   - In addition to string primary key `id`, `events` stores a unique sequential integer `seq` so SSE replay (`since_seq`) and deterministic time-travel ordering do not rely solely on timestamp resolution.
4. **Shared seed loader**:
   - `backend/app/db/seed.py` holds the canonical `load_seed_data()` implementation, reused by `scripts/seed_demo.py` and the upcoming `/demo/load` endpoint.

## M2–M12 Engine & UI Decisions

5. **Offline-safe semantic embeddings (`backend/app/engine/embeddings.py`)**:
   - Attempts to load `sentence-transformers` `all-MiniLM-L6-v2` with `local_files_only=True` in non-test environments, and falls back deterministically to a 256-dim token + character-trigram numpy cosine vector so offline tests and no-network demos never block on HuggingFace downloads.
6. **Explicit vs. contemporaneous timestamps in `R3`/`R5`/`R7`**:
   - Claims carry `valid_from_explicit` to distinguish explicit historical/migration dates from wall-clock `observed_at` ticks; contemporaneous claims without migration verbs evaluate cleanly against `R5` (weak-source rejection) and `R7` (tie dispute) rather than prematurely triggering `R3`.
7. **Benchmark baselines (`backend/benchmark/baselines.py`)**:
   - Implemented B1 (Naive Append + embedding retrieval) and B2 (Latest-Write-Wins overwrite) locally with identical claim extraction so latency, accuracy, stale-answer rate, contradiction P/R, dependency recall, and time-travel accuracy are apples-to-apples comparable offline.
