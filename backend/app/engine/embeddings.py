"""Local text embedding and cosine similarity utilities with offline fallback."""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache

import numpy as np

from app.core.config import get_settings

_TOKEN_RE = re.compile(r"[a-z0-9_.-]+")
_FALLBACK_DIM = 256


@lru_cache(maxsize=1)
def _load_sentence_transformer():
    """Load local sentence-transformers model if installed and cached offline."""
    settings = get_settings()
    if settings.memorymesh_env == "test":
        return None
    try:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(settings.embedding_model, local_files_only=True)
    except Exception:
        return None


def _hash_embed(text: str, dim: int = _FALLBACK_DIM) -> np.ndarray:
    """Deterministic lightweight bag-of-tokens + char-trigram embedding for offline use."""
    vec = np.zeros(dim, dtype=np.float32)
    low = text.lower().strip()
    tokens = _TOKEN_RE.findall(low)
    features = list(tokens)
    padded = f" {low} "
    for i in range(max(0, len(padded) - 2)):
        features.append(padded[i : i + 3])

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=4).digest()
        idx = int.from_bytes(digest, "little") % dim
        vec[idx] += 1.0

    norm = float(np.linalg.norm(vec))
    if norm > 0.0:
        vec /= norm
    return vec


def embed_text(text: str) -> np.ndarray:
    """Compute a normalized embedding vector for the given text."""
    model = _load_sentence_transformer()
    if model is not None:
        vec = np.asarray(model.encode(text, normalize_embeddings=True), dtype=np.float32)
        return vec
    return _hash_embed(text)


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Return cosine similarity in [-1, 1] between two vectors."""
    if a.shape != b.shape:
        return 0.0
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0:
        return 0.0
    return float(np.dot(a, b) / denom)
