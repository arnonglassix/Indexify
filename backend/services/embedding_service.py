"""Vector Embedding Service for HOLYCOW INDEX (384-dimensional dense vectors).

Includes LRU query caching, feature-hashing vectorizer, and batch processing.
"""

from functools import lru_cache
import hashlib
import logging
import math
import os
import re
import sqlite3
import json
from importlib.metadata import version
from pathlib import Path
from typing import List, Optional, Tuple
import numpy as np
from ..core.config import settings

logger = logging.getLogger("holycow.embedding_service")

EMBEDDING_DIM = 384


# Multilingual (Hebrew/English) 384-dim model — matches the pgvector schema and
# enables real cross-lingual semantic search. Overridable via env.
DEFAULT_EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class EmbeddingService:
    def __init__(self, dim: int = EMBEDDING_DIM) -> None:
        self.dim = dim
        self._model = None       # sentence-transformers
        self._fastembed = None   # fastembed (ONNX, no torch)
        self._init_model()
        provider = "fastembed" if self._fastembed is not None else "sentence-transformers" if self._model is not None else "hash"
        release = version(provider) if provider != "hash" else "1"
        model = os.environ.get("HOLYCOW_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL) if provider != "hash" else "feature-hash"
        self.fingerprint = f"{provider}:{release}:{model}:{self.dim}:normalized-v1"

    def _init_model(self) -> None:
        if os.environ.get("HOLYCOW_EMBEDDING_BACKEND") == "hash":
            return
        model_name = os.environ.get("HOLYCOW_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
        # Prefer fastembed: lightweight ONNX runtime, multilingual, no torch.
        try:
            from fastembed import TextEmbedding
            cache_dir = os.environ.get("HOLYCOW_MODEL_CACHE") or None
            self._fastembed = None
            if cache_dir:
                # A model already in the cache is loaded from disk. Otherwise fastembed
                # compares the files with Hugging Face on every start, finds the sizes
                # differ and downloads the model again -- about 50 seconds before the
                # server could answer. Only a missing model is downloaded.
                try:
                    self._fastembed = TextEmbedding(model_name, cache_dir=cache_dir, local_files_only=True)
                except Exception as exc:
                    logger.info("embedding model not in the local cache (%s); downloading it", exc)
            if self._fastembed is None:
                self._fastembed = TextEmbedding(model_name, cache_dir=cache_dir)
            logger.info("fastembed model loaded: %s (%d dims)", model_name, self.dim)
            return
        except Exception as exc:
            logger.info("fastembed unavailable (%s); trying sentence-transformers", exc)
        try:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(model_name)
            logger.info("SentenceTransformer loaded with model: %s", model_name)
        except Exception:
            self._model = None
            logger.info("Using optimized in-memory feature-hashing vectorizer (%d dims)", self.dim)

    def _normalize(self, vec) -> List[float]:
        arr = np.asarray(vec, dtype=np.float32)
        if arr.shape != (self.dim,) or not np.isfinite(arr).all():
            raise ValueError("Embedding dimensions or values do not match the active model")
        norm = float(np.linalg.norm(arr))
        if norm > 0:
            arr = arr / norm
        return [float(x) for x in arr]

    def embed_text(self, text: str) -> List[float]:
        """Generate a normalized 384-dim embedding for a single text with LRU cache."""
        clean_text = str(text or "").strip()
        if not clean_text:
            return [0.0] * self.dim
        return list(self._cached_embed_text(clean_text))

    @lru_cache(maxsize=4096)
    def _cached_embed_text(self, text: str) -> Tuple[float, ...]:
        cached = self._disk_cache(text)
        if cached is not None:
            return tuple(cached)
        if self._fastembed is not None:
            vec = self._normalize(next(iter(self._fastembed.embed([text]))))
        elif self._model is not None:
            vec = self._normalize(self._model.encode(text, normalize_embeddings=True))
        else:
            vec = self._hash_vector(text)
        self._disk_cache(text, vec)
        return tuple(vec)

    def _disk_cache(self, text: str, value: Optional[List[float]] = None) -> Optional[List[float]]:
        key = hashlib.sha256((self.fingerprint + "\0" + text).encode()).hexdigest()
        try:
            path = Path(settings.STATE_ROOT) / "embedding_cache.sqlite3"
            path.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(path, timeout=1) as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated REAL NOT NULL)")
                if value is None:
                    row = conn.execute("SELECT value FROM vectors WHERE key = ?", (key,)).fetchone()
                    return self._normalize(json.loads(row[0])) if row else None
                conn.execute("INSERT OR REPLACE INTO vectors VALUES (?, ?, julianday('now'))", (key, json.dumps(value)))
                if key.startswith("00"):
                    conn.execute("DELETE FROM vectors WHERE key IN (SELECT key FROM vectors ORDER BY updated DESC LIMIT -1 OFFSET 50000)")
        except (sqlite3.Error, OSError, ValueError):
            logger.debug("Persistent embedding cache unavailable")
        return None

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for a list of texts in batch."""
        if not texts:
            return []
        result = {}
        missing = []
        for text in dict.fromkeys(texts):
            cached = self._disk_cache(text)
            if cached is not None:
                result[text] = cached
            else:
                missing.append(text)
        if missing:
            if self._fastembed is not None:
                vectors = list(self._fastembed.embed(missing))
            elif self._model is not None:
                vectors = self._model.encode(missing, normalize_embeddings=True, batch_size=64)
            else:
                vectors = [self._hash_vector(text) for text in missing]
            if len(vectors) != len(missing):
                raise ValueError("Incomplete embedding batch")
            for text, raw in zip(missing, vectors):
                vector = self._normalize(raw)
                self._disk_cache(text, vector)
                result[text] = vector
        return [result[text] for text in texts]

    def _hash_vector(self, text: str) -> List[float]:
        """Fast, deterministic feature-hashing vector with cosine normalization."""
        vec = np.zeros(self.dim, dtype=np.float32)
        tokens = re.findall(r"[\w\d]+", text.lower())
        if not tokens:
            return [0.0] * self.dim

        # Unigrams & Bigrams
        features = list(tokens)
        for i in range(len(tokens) - 1):
            features.append(f"{tokens[i]}_{tokens[i+1]}")

        for feat in features:
            h = int(hashlib.md5(feat.encode("utf-8")).hexdigest(), 16)
            idx = h % self.dim
            sign = 1.0 if ((h >> 8) & 1) else -1.0
            weight = math.log1p(len(feat))
            vec[idx] += sign * weight

        # L2 Normalize
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm
        return [round(float(x), 6) for x in vec]


embedding_service = EmbeddingService()
