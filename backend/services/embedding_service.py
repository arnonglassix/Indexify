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
import threading
from importlib.metadata import version
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple
import numpy as np
from ..core.config import settings
from ..core.deadline import remaining

logger = logging.getLogger("holycow.embedding_service")

EMBEDDING_DIM = 384


# Multilingual (Hebrew/English) 384-dim model — matches the pgvector schema and
# enables real cross-lingual semantic search. Overridable via env.
DEFAULT_EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

# Persistent vector cache. Every thread keeps one connection and the schema is applied
# once per file: opening a connection and replaying CREATE TABLE for every text cost
# several milliseconds per cache hit, which added up to tens of seconds per publish.
_cache_local = threading.local()
_cache_schema_lock = threading.Lock()
_cache_schema_ready: set = set()
CACHE_LIMIT = 50000


def _cache_db() -> sqlite3.Connection:
    path = Path(settings.STATE_ROOT) / "embedding_cache.sqlite3"
    key = str(path)
    db = getattr(_cache_local, "db", None)
    if db is None or getattr(_cache_local, "key", None) != key:
        # The path changes when STATE_ROOT is repointed (isolated test storage).
        _forget_cache_db()
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=1)
        with _cache_schema_lock:
            if key not in _cache_schema_ready:
                db.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated REAL NOT NULL)")
                db.commit()
                _cache_schema_ready.add(key)
        _cache_local.db, _cache_local.key = db, key
    return db


def _forget_cache_db() -> None:
    """Drop this thread's connection, so the next call reopens the file and checks its
    schema again; used after an error, e.g. when the cache file was replaced."""
    db = getattr(_cache_local, "db", None)
    key = getattr(_cache_local, "key", None)
    _cache_local.db = _cache_local.key = None
    if db is not None:
        with _cache_schema_lock:
            _cache_schema_ready.discard(key)
        try:
            db.close()
        except sqlite3.Error:
            pass


class EmbeddingService:
    def __init__(self, dim: int = EMBEDDING_DIM, *, background: bool = False) -> None:
        """`background` loads the model on a thread, so importing the server does not
        wait about ten seconds for ONNX; whatever needs the model or its fingerprint
        waits for the load instead."""
        self.dim = dim
        self._model = None       # sentence-transformers
        self._fastembed = None   # fastembed (ONNX, no torch)
        self._fingerprint = ""
        self._load_error: Optional[BaseException] = None
        self._loaded = threading.Event()
        if background:
            threading.Thread(target=self._load, name="embedding-model", daemon=True).start()
        else:
            self._load()
            self._ready()

    def _load(self) -> None:
        try:
            self._init_model()
            provider = "fastembed" if self._fastembed is not None else "sentence-transformers" if self._model is not None else "hash"
            release = version(provider) if provider != "hash" else "1"
            model = os.environ.get("HOLYCOW_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL) if provider != "hash" else "feature-hash"
            self._fingerprint = f"{provider}:{release}:{model}:{self.dim}:normalized-v1"
        except BaseException as exc:  # raised to the first caller instead of dying on the thread
            self._load_error = exc
        finally:
            self._loaded.set()

    def _ready(self) -> None:
        # Inside a request with a time budget, a model still loading when it runs out
        # raises instead of holding the request; the caller falls back or reports it.
        if not self._loaded.wait(timeout=remaining()):
            raise TimeoutError("The embedding model is still loading")
        if self._load_error is not None:
            raise RuntimeError("The embedding model could not be loaded") from self._load_error

    @property
    def fingerprint(self) -> str:
        self._ready()
        return self._fingerprint

    @fingerprint.setter
    def fingerprint(self, value: str) -> None:
        self._ready()
        self._fingerprint = value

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
        self._ready()
        cached = self._cached_vectors([text])
        if text in cached:
            return tuple(cached[text])
        if self._fastembed is not None:
            vec = self._normalize(next(iter(self._fastembed.embed([text]))))
        elif self._model is not None:
            vec = self._normalize(self._model.encode(text, normalize_embeddings=True))
        else:
            vec = self._hash_vector(text)
        self._store_vectors([(text, vec)])
        return tuple(vec)

    def _cache_key(self, text: str) -> str:
        return hashlib.sha256((self.fingerprint + "\0" + text).encode()).hexdigest()

    def _cached_vectors(self, texts: Iterable[str]) -> Dict[str, List[float]]:
        """Stored vectors for these texts, one query per 500 texts. A stored vector that
        no longer fits the model counts as missing."""
        wanted = {self._cache_key(text): text for text in texts}
        found: Dict[str, List[float]] = {}
        try:
            db = _cache_db()
            keys = list(wanted)
            for start in range(0, len(keys), 500):
                chunk = keys[start:start + 500]
                marks = ",".join("?" * len(chunk))
                for key, value in db.execute(f"SELECT key, value FROM vectors WHERE key IN ({marks})", chunk):
                    try:
                        found[wanted[key]] = self._normalize(json.loads(value))
                    except ValueError:
                        continue
        except (sqlite3.Error, OSError):
            _forget_cache_db()
            logger.debug("Persistent embedding cache unavailable")
        return found

    def _store_vectors(self, pairs: List[Tuple[str, List[float]]]) -> None:
        if not pairs:
            return
        rows = [(self._cache_key(text), json.dumps(vector)) for text, vector in pairs]
        try:
            db = _cache_db()
            with db:
                db.executemany("INSERT OR REPLACE INTO vectors VALUES (?, ?, julianday('now'))", rows)
                # About one write in 256 trims the cache back to its limit.
                if any(key.startswith("00") for key, _ in rows):
                    db.execute("DELETE FROM vectors WHERE key IN (SELECT key FROM vectors ORDER BY updated DESC LIMIT -1 OFFSET ?)",
                               (CACHE_LIMIT,))
        except (sqlite3.Error, OSError):
            _forget_cache_db()
            logger.debug("Persistent embedding cache unavailable")

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for a list of texts in batch."""
        if not texts:
            return []
        self._ready()
        unique = list(dict.fromkeys(texts))
        result = self._cached_vectors(unique)
        missing = [text for text in unique if text not in result]
        if missing:
            if self._fastembed is not None:
                vectors = list(self._fastembed.embed(missing))
            elif self._model is not None:
                vectors = self._model.encode(missing, normalize_embeddings=True, batch_size=64)
            else:
                vectors = [self._hash_vector(text) for text in missing]
            if len(vectors) != len(missing):
                raise ValueError("Incomplete embedding batch")
            fresh = [(text, self._normalize(raw)) for text, raw in zip(missing, vectors)]
            self._store_vectors(fresh)
            result.update(fresh)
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
            h = int(hashlib.md5(feat.encode("utf-8"), usedforsecurity=False).hexdigest(), 16)
            idx = h % self.dim
            sign = 1.0 if ((h >> 8) & 1) else -1.0
            weight = math.log1p(len(feat))
            vec[idx] += sign * weight

        # L2 Normalize
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm
        return [round(float(x), 6) for x in vec]


embedding_service = EmbeddingService(background=True)
