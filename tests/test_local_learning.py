"""Local learning survives restarts, stays scoped, and bounds online costs."""

from concurrent.futures import ThreadPoolExecutor
import threading

import pytest

from backend.core.config import settings
from backend.services import query_learning
import importlib

search = importlib.import_module("backend.services.search_service")


def test_corrections_survive_reload_without_cross_company_learning(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    first = search.correct_local_query("alpha", "מנעול מיוחד", ["industrial padlock"])
    assert first["entries"] == 1
    assert first["corrected_entries"] == 1
    assert search.local_learning_status("beta")["entries"] == 0
    search._LEARNED_BY_SCOPE.clear()
    token = query_learning.company_scope.set("alpha")
    try:
        assert "padlock" in search._expand_english_terms("מנעול מיוחד")
        search.correct_local_query("alpha", "מנעול מיוחד", ["combination lock"])
        row = search._load_learned()["מנעול מיוחד"]
        assert row["revision"] == 2
        assert row["history"][0]["terms"] == ["industrial padlock"]
        assert row["source"] == "operator-correction"
    finally:
        query_learning.company_scope.reset(token)


def test_learning_failure_backoff_and_per_tenant_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    monkeypatch.setattr(settings, "QUERY_AI_BUDGET", 1)
    calls = []
    token = query_learning.company_scope.set("alpha")
    try:
        assert query_learning.learn_once("query", lambda q: calls.append(q)) is None
        assert query_learning.learn_once("query", lambda q: calls.append(q)) is None
        assert query_learning.learn_once("other", lambda q: calls.append(q)) is None
        assert calls == ["query"]
    finally:
        query_learning.company_scope.reset(token)
    token = query_learning.company_scope.set("beta")
    try:
        assert query_learning.learn_once("query", lambda q: {"terms": ["padlock"]})
    finally:
        query_learning.company_scope.reset(token)


def test_duplicate_learning_does_not_wait_for_network(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    started, finish = threading.Event(), threading.Event()

    def slow(_query):
        started.set()
        assert finish.wait(3)
        return {"terms": ["padlock"]}

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(query_learning.learn_once, "same", slow)
        assert started.wait(2)
        try:
            assert query_learning.learn_once("same", lambda _: pytest.fail("duplicate request")) is None
        finally:
            finish.set()
        assert future.result()["terms"] == ["padlock"]


def test_embedding_version_cache_and_runtime_failure(tmp_path, monkeypatch):
    from backend.services.embedding_service import EmbeddingService

    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    monkeypatch.setenv("HOLYCOW_EMBEDDING_BACKEND", "hash")
    first = EmbeddingService()
    expected = first.embed_text("safety padlock")
    second = EmbeddingService()
    monkeypatch.setattr(second, "_hash_vector", lambda _: pytest.fail("must reuse persisted vector"))
    assert second.embed_text("safety padlock") == pytest.approx(expected, abs=1e-6)
    second.fingerprint += ":changed"
    second._cached_embed_text.cache_clear()
    with pytest.raises(pytest.fail.Exception):
        second.embed_text("safety padlock")

    class BrokenModel:
        def embed(self, _texts):
            raise RuntimeError("inference failed")

    third = EmbeddingService()
    third._fastembed = BrokenModel()
    with pytest.raises(RuntimeError, match="inference failed"):
        third.embed_text("uncached query")
