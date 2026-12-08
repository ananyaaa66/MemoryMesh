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
