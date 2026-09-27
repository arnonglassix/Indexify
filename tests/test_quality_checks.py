"""Quality checks: saved questions scored for search and for the AI's answer, run in the
background, imported from a spreadsheet and repeated after each publish. No live AI."""
import sqlite3
import time

import pytest

from backend.core.config import settings
from backend.schemas.search import ProductItem, SearchResponse
from backend.services import quality_ai, quality_jobs, search_quality
from backend.services.search_quality import evaluating

from tests.test_portal_operations import ADMIN, login, portal  # noqa: F401  (fixture)

PAGE = "https://help.fixture.invalid/manual.pdf#page=9"


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path / "state")
    return tmp_path


def page_item(url, name="Guide", rank_name=None):
    return ProductItem(doc_id=url + "#chunk-1", url=url, vendor="Help", product_name=rank_name or name,
                       doc_type="page", description="text")


def product_item(sku, name="Padlock"):
    return ProductItem(doc_id=f"https://shop.fixture.invalid/{sku}", url=f"https://shop.fixture.invalid/{sku}",
                       vendor="Shop", product_name=name, sku=sku, catalog_number=sku)


class Search:
    """Returns the configured results per question and records whether each search ran
    as a measurement."""

    def __init__(self, answers):
        self.answers, self.flags = answers, []

    def __call__(self, request):
        self.flags.append(evaluating.get())
        return SearchResponse(results=self.answers.get(request.query, []))


def test_search_is_scored_by_rank_and_an_address_or_catalog_number_matches(store):
    search_quality.add_case("alpha", "first place page", "http://help.fixture.invalid/manual.pdf#page=9")
    search_quality.add_case("alpha", "second place product", "LOCK-1")
    search_quality.add_case("alpha", "not found", "MISSING-9")
    search = Search({
        "first place page": [page_item(PAGE)],
        "second place product": [product_item("OTHER"), product_item("lock 1")],
    })

    report = search_quality.evaluate("alpha", search)

    ranks = {case["query"]: (case["rank"], case["score"], case["passed"]) for case in report["cases"]}
    # Scheme, case and punctuation do not matter; the page's chunk suffix is not part of it.
    assert ranks == {"first place page": (1, 100, True), "second place product": (2, 75, True), "not found": (None, 0, False)}
    assert report["score"] == round((100 + 75 + 0) / 3, 1)
    assert report["passed"] == 2 and report["hit_at_5"] == round(200 / 3, 1)
    assert search.flags == [True, True, True]


def test_the_ai_answer_is_graded_by_its_source_and_its_key_facts(store):
    search_quality.add_case("alpha", "when does the scale update", PAGE, "בין 1:00 ל-4:00\nWi-Fi")
    search_quality.add_case("alpha", "which lock", "LOCK-1")
    search_quality.add_case("alpha", "vague question", "LOCK-1")
    search_quality.add_case("alpha", "no ai", "LOCK-1")
    search = Search({q: [page_item(PAGE)] if q.startswith("when") else [product_item("LOCK-1")]
                     for q in ("when does the scale update", "which lock", "vague question", "no ai")})
    replies = {
        "when does the scale update": {"mode": "ai", "reply": f"המכשיר מתעדכן בין 1:00 ל-4:00 בלילה.\n{PAGE}"},
        "which lock": {"mode": "ai", "reply": "Padlock · מק״ט: OTHER-2\nhttps://shop.fixture.invalid/OTHER-2"},
        "vague question": {"mode": "ai", "reply": "לאיזה שימוש המנעול?"},
        "no ai": {"mode": "guided", "reply": "", "reason": "AI provider is unavailable"},
    }

    report = search_quality.evaluate("alpha", search, with_ai=True, answerer=lambda cid, q, p: replies[q], judge=None)

    cases = {case["query"]: case for case in report["cases"]}
    scale = cases["when does the scale update"]["ai_answer"]
    assert scale["status"] == "answered" and scale["source_ok"] is True
    assert scale["facts_found"] == 1 and scale["missing_facts"] == ["Wi-Fi"] and scale["content_score"] == 50
    assert cases["when does the scale update"]["score"] == round((100 + 100 + 50) / 3)
    assert cases["which lock"]["ai_answer"]["source_ok"] is False and cases["which lock"]["score"] == 50
    # Asking back is not a wrong answer, and a missing model is not a search failure.
    assert cases["vague question"]["ai_answer"]["status"] == "clarified" and cases["vague question"]["score"] == 100
    assert cases["no ai"]["ai_answer"]["status"] == "unavailable" and cases["no ai"]["score"] == 100
    assert report["answer_source"] == 50.0 and report["answer_score"] == 50.0
    assert report["clarified"] == 1 and report["ai_unavailable"] == 1 and report["with_ai"] is True


def test_the_grader_decides_the_content_score_when_it_can_and_bad_output_falls_back(store, monkeypatch):
    search_quality.add_case("alpha", "q", PAGE, "the right fact")
    search = Search({"q": [page_item(PAGE)]})
    reply = lambda cid, q, p: {"mode": "ai", "reply": f"Different words, same meaning.\n{PAGE}"}  # noqa: E731

    graded = search_quality.evaluate("alpha", search, with_ai=True, answerer=reply,
                                     judge=lambda *a: {"score": 90, "reason": "התשובה נכונה"})
    assert graded["cases"][0]["ai_answer"]["content_score"] == 90
    assert graded["cases"][0]["ai_answer"]["reason"] == "התשובה נכונה"

    monkeypatch.setattr(quality_ai.ai_text, "complete_json", lambda *a, **k: {"score": "not a number"})
    assert quality_ai.judge_answer("alpha", "q", ["f"], "a") is None
    monkeypatch.setattr(quality_ai.ai_text, "complete_json", lambda *a, **k: {"score": 140, "reason": "x" * 999})
    assert quality_ai.judge_answer("alpha", "q", ["f"], "a") == {"score": 100, "reason": "x" * 300}


def test_a_drop_against_the_same_questions_is_flagged(store):
    search_quality.add_case("alpha", "q1", "A-1")
    search_quality.add_case("alpha", "q2", "B-2")
    good = Search({"q1": [product_item("A-1")], "q2": [product_item("B-2")]})
    first = search_quality.evaluate("alpha", good)
    assert "dropped" not in first and first["comparable"] is False

    worse = search_quality.evaluate("alpha", Search({"q1": [product_item("A-1")]}))
    assert worse["dropped"] is True and worse["previous_score"] == 100 and worse["score_change"] == -50
    assert search_quality.latest_run("alpha")["dropped"] is True
    # The listing keeps only the latest check in full; any check opens in full.
    listed = search_quality.runs("alpha")
    assert "cases" in listed[0] and "cases" not in listed[1]
    assert len(search_quality.run("alpha", first["id"])["cases"]) == 2


def test_import_reads_spreadsheets_in_hebrew_and_skips_what_it_cannot_use(store):
    csv_text = "﻿שאלה,תשובה צפויה,עובדות\n\"מנעול, בבקשה\",LOCK-1,פליז | 40 מ\"מ\n# comment\n,missing,\nמשהו,\n"
    result = search_quality.import_text("alpha", csv_text)
    assert result == {"added": 1, "skipped": 0, "rows": 1}
    saved = search_quality.cases("alpha")[0]
    assert saved["query"] == "מנעול, בבקשה" and saved["answer"] == "פליז\n40 מ\"מ" and saved["origin"] == "imported"

    tsv = "# questions\nאיך מגדירים שעון מעורר?\thttps://x.invalid/a#page=3\nמנעול, בבקשה\tLOCK-1\n"
    again = search_quality.import_text("alpha", tsv)
    assert again["added"] == 1 and again["skipped"] == 1  # the second row is already saved
    with pytest.raises(ValueError):
        search_quality.import_text("alpha", "only one column\n")


def test_at_most_the_limit_is_saved_and_a_question_can_be_edited(store, monkeypatch):
    monkeypatch.setattr(search_quality, "MAX_CASES", 2)
    result = search_quality.add_cases("alpha", [("q one", "A", ""), ("q two", "B", ""), ("q three", "C", "")])
    assert result == {"added": 2, "skipped": 1}
    with pytest.raises(ValueError):
        search_quality.add_case("alpha", "q four", "D")
    case = search_quality.cases("alpha")[0]
    search_quality.update_case("alpha", case["id"], "q one edited", "A-2", "fact")
    assert search_quality.cases("alpha")[0]["expected"] == "A-2"
    with pytest.raises(KeyError):
        search_quality.update_case("beta", case["id"], "x y", "Z")


def test_an_existing_database_gains_the_new_columns_and_keeps_its_rows(tmp_path, monkeypatch):
    state = tmp_path / "old"
    state.mkdir()
    with sqlite3.connect(state / "portal_operations.sqlite3") as db:
        db.execute("CREATE TABLE quality_cases (id TEXT PRIMARY KEY, company_id TEXT NOT NULL, query TEXT NOT NULL, "
                   "expected TEXT NOT NULL, created REAL NOT NULL, UNIQUE(company_id,query,expected))")
        db.execute("INSERT INTO quality_cases VALUES ('old1','alpha','old question','OLD-1',1)")
    monkeypatch.setattr(settings, "STATE_ROOT", state)

    saved = search_quality.cases("alpha")
    assert saved[0]["expected"] == "OLD-1" and saved[0]["answer"] == "" and saved[0]["origin"] == "manual"
    search_quality.add_case("alpha", "new question", "NEW-1", "fact")
    assert [case["origin"] for case in search_quality.cases("alpha")] == ["manual", "manual"]


def test_a_background_check_reports_progress_runs_once_and_can_be_cancelled(store):
    search_quality.add_case("alpha", "q1", "A")
    search_quality.add_case("alpha", "q2", "B")
    release = __import__("threading").Event()

    def slow(cid, **kwargs):
        kwargs["progress"](1, 2)
        release.wait(5)
        if kwargs["cancelled"]():
            raise search_quality.Cancelled()
        return {"id": "run-1", "score": 88.0}

    job = quality_jobs.start("alpha", evaluate=slow)
    assert job["state"] == "running" and job["total"] == 2
    with pytest.raises(RuntimeError):
        quality_jobs.start("alpha", evaluate=slow)
    deadline = time.time() + 5
    while quality_jobs.status("alpha")["done"] != 1 and time.time() < deadline:
        time.sleep(0.01)
    quality_jobs.cancel("alpha")
    release.set()
    while quality_jobs.status("alpha")["state"] == "running" and time.time() < deadline:
        time.sleep(0.01)
    assert quality_jobs.status("alpha")["state"] == "cancelled"

    release.clear()
    quality_jobs.start("alpha", evaluate=lambda cid, **kwargs: {"id": "run-2", "score": 91.5})
    while quality_jobs.status("alpha")["state"] == "running" and time.time() < deadline:
        time.sleep(0.01)
    assert quality_jobs.status("alpha")["state"] == "done" and quality_jobs.status("alpha")["run_id"] == "run-2"
    assert "_cancel" not in quality_jobs.status("alpha")


def test_trying_a_question_does_not_count_as_a_customer_search(store):
    search = Search({"שעון מעורר": [page_item(PAGE, "Alarm"), product_item("LOCK-1")]})
    shown = search_quality.preview("alpha", "שעון מעורר", search=search)
    assert search.flags == [True]
    assert [row["expected"] for row in shown["results"]] == [PAGE, "LOCK-1"]
    assert shown["answer"] is None and search_quality.summary("alpha")["searches"] == 0


def test_suggestions_keep_only_facts_the_item_really_says(store, monkeypatch):
    items = [{"title": "Forerunner 955 - Alarm", "text": "To set an alarm hold UP and choose Clocks.", "expected": PAGE, "doc_type": "page"},
             {"title": "Padlock LOCK-1", "text": "Solid brass body with a 40 mm shackle.", "expected": "LOCK-1", "doc_type": "product"}]
    monkeypatch.setattr(quality_ai, "_sample", lambda cid, count, taken: items)
    monkeypatch.setattr(quality_ai.ai_text, "available", lambda cid: True)
    monkeypatch.setattr(quality_ai.ai_text, "complete_json", lambda *a, **k: {"questions": [
        {"item": 1, "question": "איך מגדירים שעון מעורר בפוררנר 955?", "facts": ["hold UP", "invented fact"]},
        {"item": 7, "question": "out of range"}]})

    result = quality_ai.suggest("alpha", 2)

    assert result["source"] == "ai"
    first, second = result["suggestions"]
    assert first == {"query": "איך מגדירים שעון מעורר בפוררנר 955?", "expected": PAGE, "answer": "hold UP",
                     "title": "Forerunner 955 - Alarm", "doc_type": "page", "origin": "suggested"}
    # Without a question from the model, the title stands in and is labelled so.
    assert second["query"] == "Padlock LOCK-1" and second["origin"] == "titles"
    assert quality_ai.suggest("alpha", 2, use_ai=False)["source"] == "titles"


def test_saved_checks_run_after_each_publish_without_ai(store, monkeypatch):
    from backend.services import search_eval

    calls = []
    monkeypatch.setattr(search_quality, "evaluate", lambda cid, **kwargs: calls.append((cid, kwargs)) or {"id": "r"})
    monkeypatch.setattr(search_eval, "cases_from_content", lambda cid, root: [])
    search_eval.check_after_publish("alpha")
    assert calls == []  # nothing saved, nothing to run
    search_quality.add_case("alpha", "q", "A")
    search_eval.check_after_publish("alpha")
    assert calls == [("alpha", {"trigger": "publish"})]
    monkeypatch.setattr(search_quality, "evaluate", lambda cid, **kwargs: (_ for _ in ()).throw(OSError("disk")))
    assert search_eval.run_saved_checks("alpha") is None  # a failed check never fails a publish


def test_ai_checks_are_for_company_administrators_and_stay_in_their_company(portal, monkeypatch):
    from backend.services import ai_text

    monkeypatch.setattr(ai_text, "available", lambda cid: True)
    search_quality.add_case("alpha", "own question", "OWN-1")
    started = []
    monkeypatch.setattr(quality_jobs, "start", lambda cid, **kwargs: started.append((cid, kwargs["with_ai"])) or {"id": "j", "state": "running"})

    csrf = login(portal, "catalog_editor")
    body = portal.client.get("/v1/admin/companies/alpha/search-quality").json()
    assert body["ai"] == {"available": True, "allowed": False, "default_prompt": quality_ai.DEFAULT_AGENT_PROMPT}
    assert portal.client.post("/v1/admin/companies/alpha/search-quality/runs", headers=csrf, json={"with_ai": True}).status_code == 403
    assert portal.client.post("/v1/admin/companies/alpha/search-quality/runs", headers=csrf, json={}).status_code == 200
    assert portal.client.get("/v1/admin/companies/beta/search-quality").status_code == 403

    csrf = login(portal, "admin")
    assert portal.client.post("/v1/admin/companies/alpha/search-quality/runs", headers=csrf, json={"with_ai": True}).status_code == 200
    assert started == [("alpha", False), ("alpha", True)]

    viewer = login(portal, "viewer")
    assert portal.client.post("/v1/admin/companies/alpha/search-quality/cases", headers=viewer,
                              json={"query": "viewer question", "expected": "X"}).status_code == 403
    portal.client.cookies.clear()  # a signed-in session would take precedence over the key
    admin_key = portal.client.get("/v1/admin/companies/alpha/search-quality", headers=ADMIN)
    assert admin_key.status_code == 200 and admin_key.json()["ai"]["allowed"] is True
