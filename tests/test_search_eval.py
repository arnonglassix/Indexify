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


def test_a_measurement_is_not_recorded_or_learned_as_a_customer_search(monkeypatch):
    from types import SimpleNamespace

    from backend.services import search_quality, search_service as search_module

    seen = []

    def fake_search(request):
        # The flag is what search_quality.record and the learned-terms path both check.
        seen.append(search_quality.evaluating.get())
        hits = [SimpleNamespace(url="https://x.test/a"), SimpleNamespace(url="https://x.test/b")]
        return SimpleNamespace(results=hits)

    monkeypatch.setattr(search_module.search_service, "search", fake_search)
    result = search_eval.evaluate([("first question", "https://x.test/b"), ("second", "https://x.test/z")], "acme", 5)

    assert seen == [True, True]
    assert search_quality.evaluating.get() is False
    assert result["top1"] == 0.0 and result["hit@5"] == 50.0
    assert result["returned_median"] == 2 and result["returned_full"] == 0.0


def test_a_check_names_the_catalog_and_the_reranker_it_ran_against(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path / "state")
    monkeypatch.setattr(settings, "OUT_ROOT", tmp_path / "out")
    active = tmp_path / "out" / "_active"
    active.mkdir(parents=True)
    (active / "acme.json").write_text('{"version": "run-42", "path": "_runs/run-42/companies/acme"}', encoding="utf-8")
    cases = [(f"How to set up feature number {n}", f"https://x.test/p{n}") for n in range(6)]
    monkeypatch.setattr(search_eval, "cases_from_content", lambda cid, root: cases)
    monkeypatch.setattr(search_eval, "evaluate", lambda sample, cid, limit: {
        "questions": 6, "hit@5": 50.0, "top1": 50.0, "mrr": 0.5, "median_ms": 10.0, "misses": []})
    monkeypatch.setattr(settings, "RERANK_ENABLED", False)

    record = search_eval.check_after_publish("acme")

    assert record["catalog_version"] == "run-42"
    assert record["rerank"] is False
