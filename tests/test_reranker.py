"""Reranking is advisory: it may improve the order, and must never break a search."""

import re

import pytest

from backend.core.config import settings
from backend.services import reranker
from backend.services.reranker import _candidate_text, _parse_scores, rerank


@pytest.fixture(autouse=True)
def rerank_enabled(monkeypatch):
    """Reranking ships off by default -- the measured gain did not justify the
    latency (see config). These tests are about what it does when switched on;
    the default itself is covered by test_it_can_be_switched_off."""
    monkeypatch.setattr(settings, "RERANK_ENABLED", True)


def page(name: str, body: str, heading: str = ""):
    return {"product_name": name, "description": body, "raw_data": {"heading": heading}}


CANDIDATES = [page("A", "unrelated text"), page("B", "how to cancel"), page("C", "pricing")]


def fake_gemini(monkeypatch, payload: str, status: int = 200):
    """Stands in for the model, so these tests never touch the network."""
    class Response:
        status_code = status

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": payload}]}}]}

    class Client:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, *a, **k): return Response()

    import httpx
    monkeypatch.setattr(httpx, "Client", Client)

    class Service:
        base_url = "https://example.invalid/v1"
        def get_api_key(self): return "fixture-key"

    import backend.services.gemini_service as gs
    monkeypatch.setattr(gs, "gemini_service", Service())


def test_scores_reorder_the_shortlist(monkeypatch):
    fake_gemini(monkeypatch, '{"scores": [{"i":0,"score":1},{"i":1,"score":9},{"i":2,"score":4}]}')
    assert rerank("how do I cancel", CANDIDATES) == [1, 2, 0]


def test_ties_keep_the_order_retrieval_chose(monkeypatch):
    """Retrieval already ranked these; an equal score is not a reason to shuffle."""
    fake_gemini(monkeypatch, '{"scores": [{"i":0,"score":5},{"i":1,"score":5},{"i":2,"score":5}]}')
    assert rerank("anything", CANDIDATES) == [0, 1, 2]


def test_a_fenced_reply_is_still_read(monkeypatch):
    fake_gemini(monkeypatch, '```json\n{"scores": [{"i":0,"score":2},{"i":1,"score":8},{"i":2,"score":1}]}\n```')
    assert rerank("q", CANDIDATES) == [1, 0, 2]


@pytest.mark.parametrize("payload", ["not json at all", "{}", '{"scores": []}', '{"scores": "nope"}'])
def test_an_unusable_reply_leaves_the_order_alone(monkeypatch, payload):
    fake_gemini(monkeypatch, payload)
    assert rerank("q", CANDIDATES) is None


def test_a_partial_reply_is_not_trusted(monkeypatch):
    """One score out of three is not an opinion about the ordering."""
    fake_gemini(monkeypatch, '{"scores": [{"i":0,"score":9}]}')
    assert rerank("q", CANDIDATES) is None


def test_invented_indexes_are_ignored(monkeypatch):
    fake_gemini(monkeypatch, '{"scores": [{"i":0,"score":1},{"i":1,"score":9},{"i":99,"score":10}]}')
    order = rerank("q", CANDIDATES)
    assert sorted(order) == [0, 1, 2]
    assert order[0] == 1


def test_an_http_failure_leaves_the_order_alone(monkeypatch):
    fake_gemini(monkeypatch, "{}", status=500)
    assert rerank("q", CANDIDATES) is None


def test_a_network_error_leaves_the_order_alone(monkeypatch):
    class Client:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, *a, **k): raise RuntimeError("connection reset")

    import httpx
    monkeypatch.setattr(httpx, "Client", Client)

    class Service:
        base_url = "https://example.invalid/v1"
        def get_api_key(self): return "fixture-key"

    import backend.services.gemini_service as gs
    monkeypatch.setattr(gs, "gemini_service", Service())
    assert rerank("q", CANDIDATES) is None


def test_without_a_key_nothing_is_attempted(monkeypatch):
    class Service:
        base_url = "https://example.invalid/v1"
        def get_api_key(self): return ""

    import backend.services.gemini_service as gs
    monkeypatch.setattr(gs, "gemini_service", Service())
    assert rerank("q", CANDIDATES) is None


def test_it_can_be_switched_off(monkeypatch):
    fake_gemini(monkeypatch, '{"scores": [{"i":0,"score":1},{"i":1,"score":9},{"i":2,"score":4}]}')
    monkeypatch.setattr(settings, "RERANK_ENABLED", False)
    assert rerank("q", CANDIDATES) is None


def test_nothing_to_reorder_is_not_a_call(monkeypatch):
    calls = []

    class Client:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, *a, **k): calls.append(1); raise AssertionError("must not be called")

    import httpx
    monkeypatch.setattr(httpx, "Client", Client)
    assert rerank("", CANDIDATES) is None
    assert rerank("q", CANDIDATES[:1]) is None
    assert calls == []


def test_only_a_bounded_shortlist_is_sent(monkeypatch):
    """The long tail is rarely the answer and would cost more than it repays."""
    sent = {}

    class Response:
        status_code = 200
        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '{"scores": []}'}]}}]}

    class Client:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, endpoint, json=None, headers=None):
            sent["prompt"] = json["contents"][0]["parts"][0]["text"]
            return Response()

    import httpx
    monkeypatch.setattr(httpx, "Client", Client)

    class Service:
        base_url = "https://example.invalid/v1"
        def get_api_key(self): return "fixture-key"

    import backend.services.gemini_service as gs
    monkeypatch.setattr(gs, "gemini_service", Service())

    many = [page(f"P{i}", f"body {i}") for i in range(60)]
    rerank("q", many)
    # Only the numbered candidate lines; the instructions also mention "10 = ...".
    listed = [line for line in sent["prompt"].splitlines() if re.match(r"^\d+\. ", line)]
    assert len(listed) == reranker.MAX_CANDIDATES


def test_the_candidate_text_carries_what_is_needed_to_judge():
    text = _candidate_text(page("Install guide", "x" * 900, heading="Samsung"))
    assert text.startswith("Install guide")
    assert "Samsung" in text
    # Bounded, so one long article cannot crowd out the rest of the shortlist.
    assert len(text) < 700


def test_scores_are_clamped_to_the_asked_range():
    parsed = _parse_scores('{"scores": [{"i":0,"score":99},{"i":1,"score":-5}]}', 2)
    assert parsed == {0: 10.0, 1: 0.0}
