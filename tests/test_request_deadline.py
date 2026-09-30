"""One time budget for a request: what waits on it and what it cuts short."""

import threading
import time

import pytest

from backend.core import deadline
from backend.core.config import settings
from backend.services import reranker
from backend.services.embedding_service import EmbeddingService


def test_there_is_no_budget_outside_a_scope():
    assert deadline.remaining() is None
    assert deadline.clip(8.0) == 8.0
    assert deadline.enough_for(3600)


def test_a_scope_counts_down_and_ends_with_the_block():
    with deadline.deadline_scope(5.0):
        assert 4.0 < deadline.remaining() <= 5.0
        assert deadline.clip(8.0) <= 5.0
        assert deadline.clip(1.0) == 1.0
        assert deadline.enough_for(4.0) and not deadline.enough_for(6.0)
    assert deadline.remaining() is None


def test_a_spent_budget_leaves_zero_and_clip_keeps_its_floor():
    with deadline.deadline_scope(0.01):
        time.sleep(0.03)
        assert deadline.remaining() == 0.0
        assert deadline.clip(8.0, floor=0.5) == 0.5
        assert not deadline.enough_for(0.1)


def test_a_nested_scope_never_extends_the_budget():
    with deadline.deadline_scope(1.0):
        with deadline.deadline_scope(60.0):
            assert deadline.remaining() <= 1.0
        with deadline.deadline_scope(0.2):
            assert deadline.remaining() <= 0.2
        assert 0.5 < deadline.remaining() <= 1.0


def test_no_budget_means_no_limit():
    with deadline.deadline_scope(0):
        assert deadline.remaining() is None


def test_within_reads_the_budget_when_called(monkeypatch):
    seconds = {"value": 30.0}
    seen = []

    @deadline.within(lambda: seconds["value"])
    def work():
        seen.append(deadline.remaining())
        return "done"

    assert work() == "done"
    seconds["value"] = 0
    assert work() == "done"
    assert 29.0 < seen[0] <= 30.0 and seen[1] is None
    assert work.__name__ == "work"


def test_a_budget_does_not_reach_another_thread():
    seen = []
    with deadline.deadline_scope(5.0):
        thread = threading.Thread(target=lambda: seen.append(deadline.remaining()))
        thread.start()
        thread.join()
    assert seen == [None]


def unloaded_service():
    service = EmbeddingService.__new__(EmbeddingService)
    service._loaded = threading.Event()
    service._load_error = None
    return service


def test_a_model_still_loading_when_the_budget_runs_out_raises():
    service = unloaded_service()
    with deadline.deadline_scope(0.05):
        start = time.monotonic()
        with pytest.raises(TimeoutError):
            service._ready()
    assert time.monotonic() - start < 1.0


def test_a_loaded_model_is_ready_even_with_no_time_left():
    service = unloaded_service()
    service._loaded.set()
    with deadline.deadline_scope(0.01):
        time.sleep(0.03)
        service._ready()


def test_without_a_budget_the_model_is_waited_for():
    service = unloaded_service()
    threading.Timer(0.1, service._loaded.set).start()
    service._ready()


def test_reranking_is_not_attempted_with_too_little_time(monkeypatch):
    monkeypatch.setattr(settings, "RERANK_ENABLED", True)

    def no_call(*args, **kwargs):
        raise AssertionError("the model was asked with no time left")

    monkeypatch.setattr("backend.services.gemini_service.gemini_service.get_api_key", no_call)
    candidates = [{"product_name": "A", "description": "a"}, {"product_name": "B", "description": "b"}]
    with deadline.deadline_scope(reranker.MIN_SECONDS / 2):
        assert reranker.rerank("question", candidates) is None
