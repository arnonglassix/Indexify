"""Search quality is measured after each publish, and a clear drop is reported."""

from backend.core.config import settings
from backend.services import search_eval


def test_checks_are_recorded_and_a_clear_drop_is_flagged(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    cases = [(f"How to set up feature number {n}", f"https://x.test/p{n}") for n in range(8)]
    monkeypatch.setattr(search_eval, "cases_from_content", lambda cid, root: cases)
    results = iter([
        {"questions": 8, "hit@5": 87.5, "top1": 75.0, "mrr": 0.8, "median_ms": 40.0, "misses": ["q7"]},
        {"questions": 8, "hit@5": 81.0, "top1": 70.0, "mrr": 0.75, "median_ms": 42.0, "misses": []},
        {"questions": 8, "hit@5": 62.5, "top1": 50.0, "mrr": 0.55, "median_ms": 41.0, "misses": ["q1", "q2", "q3"]},
    ])
    monkeypatch.setattr(search_eval, "evaluate", lambda sample, cid, limit: next(results))

    first = search_eval.check_after_publish("acme")
    second = search_eval.check_after_publish("acme")
    third = search_eval.check_after_publish("acme")

    assert first["hit"] == 87.5 and "dropped" not in first
    assert second["dropped"] is False  # 6.5 points: within the noise
    assert third["dropped"] is True and third["previous_hit"] == 81.0
    assert [row["hit"] for row in search_eval.history("acme")] == [62.5, 81.0, 87.5]


def test_too_little_content_is_not_measured(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    monkeypatch.setattr(search_eval, "cases_from_content", lambda cid, root: [("Only one long title here", "u")])
    assert search_eval.check_after_publish("acme") is None
    assert search_eval.history("acme") == []


def test_a_large_set_is_sampled_the_same_way_each_time(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    cases = [(f"A question about page number {n}", f"https://x.test/p{n}") for n in range(200)]
    monkeypatch.setattr(search_eval, "cases_from_content", lambda cid, root: cases)
    samples = []
    monkeypatch.setattr(search_eval, "evaluate", lambda sample, cid, limit: samples.append(list(sample)) or
                        {"questions": len(sample), "hit@5": 90.0, "top1": 80.0, "mrr": 0.85, "median_ms": 30.0, "misses": []})

    search_eval.check_after_publish("acme")
    search_eval.check_after_publish("acme")

    assert len(samples[0]) == search_eval.SAMPLE
    assert samples[0] == samples[1]
