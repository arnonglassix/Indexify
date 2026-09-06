"""Vector Embedding Service for HOLYCOW INDEX (384-dimensional dense vectors).

Includes LRU query caching, feature-hashing vectorizer, and batch processing.
"""

from functools import lru_cache
import hashlib
import logging
import math
import os
import re
from typing import List, Optional, Tuple
import numpy as np

logger = logging.getLogger("holycow.embedding_service")

EMBEDDING_DIM = 384


class EmbeddingService:
    def __init__(self, dim: int = EMBEDDING_DIM) -> None:
        self.dim = dim
        self._model = None
        self._init_model()

    def _init_model(self) -> None:
        try:
            from sentence_transformers import SentenceTransformer
            model_name = os.environ.get("HOLYCOW_EMBEDDING_MODEL", "all-MiniLM-L6-v2")
            self._model = SentenceTransformer(model_name)
            logger.info("SentenceTransformer loaded with model: %s", model_name)
        except Exception:
            self._model = None
            logger.info("Using optimized in-memory feature-hashing vectorizer (%d dims)", self.dim)

    def embed_text(self, text: str) -> List[float]:
        """Generate a normalized 384-dim embedding for a single text with LRU cache."""
        clean_text = str(text or "").strip()
        if not clean_text:
            return [0.0] * self.dim
        return list(self._cached_embed_text(clean_text))

    @lru_cache(maxsize=4096)
    def _cached_embed_text(self, text: str) -> Tuple[float, ...]:
        if self._model is not None:
            try:
                vec = self._model.encode(text, normalize_embeddings=True)
                return tuple(float(x) for x in vec)
            except Exception as exc:
                logger.warning("Model embedding failed, falling back to hash vectorizer: %s", exc)

        return tuple(self._hash_vector(text))

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for a list of texts in batch."""
        if not texts:
            return []
        if self._model is not None:
            try:
                vecs = self._model.encode(texts, normalize_embeddings=True, batch_size=64)
                return [[float(x) for x in v] for v in vecs]
            except Exception as exc:
                logger.warning("Batch model embedding failed: %s", exc)

        return [self.embed_text(t) for t in texts]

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
