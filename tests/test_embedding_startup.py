"""The embedding model loads from the local cache instead of being checked online."""

import sys
from types import ModuleType

from backend.services import embedding_service as module


class FakeTextEmbedding:
    calls = []
    cached = True

    def __init__(self, model_name, cache_dir=None, **kwargs):
        FakeTextEmbedding.calls.append(kwargs)
        if kwargs.get("local_files_only") and not FakeTextEmbedding.cached:
            raise ValueError("model not found in the local cache")


def load(monkeypatch, *, cached, cache_dir="/models"):
    fake = ModuleType("fastembed")
    fake.TextEmbedding = FakeTextEmbedding
    monkeypatch.setitem(sys.modules, "fastembed", fake)
    monkeypatch.delenv("HOLYCOW_EMBEDDING_BACKEND", raising=False)
    if cache_dir:
        monkeypatch.setenv("HOLYCOW_MODEL_CACHE", cache_dir)
    else:
        monkeypatch.delenv("HOLYCOW_MODEL_CACHE", raising=False)
    monkeypatch.setattr(module, "version", lambda package: "0-test")
    FakeTextEmbedding.calls = []
    FakeTextEmbedding.cached = cached
    return module.EmbeddingService()


def test_a_cached_model_loads_from_disk_without_going_online(monkeypatch):
    service = load(monkeypatch, cached=True)
    assert FakeTextEmbedding.calls == [{"local_files_only": True}]
    assert service.fingerprint.startswith("fastembed:")


def test_a_model_missing_from_the_cache_is_downloaded(monkeypatch):
    load(monkeypatch, cached=False)
    assert FakeTextEmbedding.calls == [{"local_files_only": True}, {}]


def test_without_a_cache_folder_the_model_is_fetched_as_before(monkeypatch):
    load(monkeypatch, cached=True, cache_dir=None)
    assert FakeTextEmbedding.calls == [{}]


def test_the_shared_model_loads_in_the_background_and_callers_wait_for_it(monkeypatch):
    import threading

    release = threading.Event()

    class SlowTextEmbedding(FakeTextEmbedding):
        def __init__(self, *args, **kwargs):
            release.wait(5)
            super().__init__(*args, **kwargs)

    fake = ModuleType("fastembed")
    fake.TextEmbedding = SlowTextEmbedding
    monkeypatch.setitem(sys.modules, "fastembed", fake)
    monkeypatch.delenv("HOLYCOW_EMBEDDING_BACKEND", raising=False)
    monkeypatch.delenv("HOLYCOW_MODEL_CACHE", raising=False)
    monkeypatch.setattr(module, "version", lambda package: "0-test")

    service = module.EmbeddingService(background=True)  # returns before the model loads
    assert not service._loaded.is_set()
    release.set()
    assert service.fingerprint.startswith("fastembed:0-test:")


def test_a_model_that_fails_to_load_fails_the_first_caller(monkeypatch):
    import pytest

    monkeypatch.setenv("HOLYCOW_EMBEDDING_BACKEND", "hash")
    monkeypatch.setattr(module, "version", lambda package: "0-test")
    monkeypatch.setattr(module.EmbeddingService, "_init_model", lambda self: (_ for _ in ()).throw(OSError("disk")))
    service = module.EmbeddingService(background=True)
    with pytest.raises(RuntimeError, match="could not be loaded"):
        service.embed_text("anything")


def test_cached_vectors_use_one_connection_and_one_schema_per_file(tmp_path, monkeypatch):
    import sqlite3

    import numpy as np

    from backend.core.config import settings

    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    monkeypatch.setenv("HOLYCOW_EMBEDDING_BACKEND", "hash")
    opened = []
    real_connect = sqlite3.connect
    monkeypatch.setattr(module.sqlite3, "connect", lambda *a, **k: opened.append(a[0]) or real_connect(*a, **k))
    module._forget_cache_db()

    service = module.EmbeddingService()
    texts = [f"text number {n}" for n in range(300)]
    first = service.embed_batch(texts)
    monkeypatch.setattr(service, "_hash_vector", lambda _: (_ for _ in ()).throw(AssertionError("must come from cache")))
    # A stored vector is normalized again on read, so it matches to float precision.
    assert np.allclose(service.embed_batch(texts), first, atol=1e-6)
    assert len(opened) == 1

    # A replaced cache file is noticed and reopened instead of failing forever.
    module._forget_cache_db()
    (tmp_path / "embedding_cache.sqlite3").unlink()
    monkeypatch.undo()
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    monkeypatch.setenv("HOLYCOW_EMBEDDING_BACKEND", "hash")
    again = module.EmbeddingService()
    assert np.allclose(again.embed_batch(texts[:3]), first[:3], atol=1e-6)
    assert again._cached_vectors(texts[:3]).keys() == set(texts[:3])
