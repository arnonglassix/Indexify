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
