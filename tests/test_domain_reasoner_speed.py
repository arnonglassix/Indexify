"""Understanding a question never waits for the online model.

The guided finder took ~8.3 s to answer "כמה עולה מנוי": the taxonomy does not know
that question, so reasoning called Gemini with an 8 s timeout and waited, while the
search itself took under 0.4 s. The answer now returns at once, the model learns in
the background, and the next asking of the same question is answered from what was
learned.
"""

import time

import pytest

import backend.services.domain_reasoner as module
from backend.core.config import settings
from backend.services.domain_reasoner import DomainReasoner, DomainReasoningResult


@pytest.fixture
def reasoner(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    monkeypatch.setattr(settings, "QUERY_AI_BUDGET", 10)
    monkeypatch.setattr(module.gemini_service, "get_api_key", lambda: "test-key")
    return DomainReasoner()


def taught(domain="consumer"):
    return DomainReasoningResult(domain=domain, detected_entities=["מנוי"], expanded_keywords=["מחיר"],
                                 recommended_question="איזה מסלול מעניין אותך?", reasoning="taught", confidence=0.95)


def test_an_unknown_question_is_answered_without_waiting_for_the_model(reasoner, monkeypatch):
    def slow(query, hint=None):
        time.sleep(1.5)
        return taught()

    monkeypatch.setattr(reasoner, "_reason_with_gemini", slow)
    started = time.perf_counter()
    result = reasoner.reason_query("כמה עולה מנוי", company_id="acme")
    assert time.perf_counter() - started < 0.5
    assert result.domain == "general"

    reasoner.wait_for_learning()
    monkeypatch.setattr(reasoner, "_reason_with_gemini", lambda *a, **k: pytest.fail("learned question asked online again"))
    again = reasoner.reason_query("כמה   עולה מנוי", company_id="acme")
    assert (again.domain, again.detected_entities) == ("consumer", ["מנוי"])


def test_what_one_company_taught_is_not_used_for_another(reasoner, monkeypatch):
    monkeypatch.setattr(reasoner, "_reason_with_gemini", lambda *a, **k: taught())
    reasoner.reason_query("כמה עולה מנוי", company_id="acme")
    reasoner.wait_for_learning()
    monkeypatch.setattr(reasoner, "_reason_with_gemini", lambda *a, **k: None)
    assert reasoner.reason_query("כמה עולה מנוי", company_id="beta").domain == "general"


def test_a_failed_lesson_is_not_kept_and_a_known_symptom_never_goes_online(reasoner, monkeypatch):
    monkeypatch.setattr(reasoner, "_reason_with_gemini", lambda *a, **k: None)
    reasoner.reason_query("שאלה שהמודל לא הבין", company_id="acme")
    reasoner.wait_for_learning()
    assert reasoner._load("acme") == {}

    monkeypatch.setattr(reasoner, "_reason_with_gemini", lambda *a, **k: pytest.fail("offline taxonomy must answer"))
    assert reasoner.reason_query("יש לי חריקות מתכת כשאני לוחץ על הבלם ברכב", company_id="acme").domain == "automotive"
