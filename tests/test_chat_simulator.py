from types import SimpleNamespace

from backend.routers import ai_crawler
from backend.services import chat_simulator
from backend.schemas.ai import AiProvider


def test_chat_simulator_searches_selected_sources_and_passes_evidence(monkeypatch):
    calls = {}
    def finder(name, arguments):
        calls["tool"] = name
        calls["arguments"] = arguments
        return {"status": "DISAMBIGUATION_REQUIRED", "products": [{"name": "JIMMY H10"}]}
    def reply(company_id, prompt, history, evidence):
        calls["reply"] = (company_id, prompt, history, evidence)
        return {"mode": "ai", "reply": "איזה דגם מתאים לך?"}
    monkeypatch.setattr(ai_crawler, "execute_mcp_tool", finder)
    monkeypatch.setattr(ai_crawler, "generate_reply", reply)
    monkeypatch.setattr(ai_crawler, "_vector_search_ready", lambda _cid: True)
    payload = ai_crawler.ChatSimulationPayload(
        history=[ai_crawler.ChatTurn(role="user", text="אני צריך שואב"),
                 ai_crawler.ChatTurn(role="assistant", text="לאיזה שימוש?"),
                 ai_crawler.ChatTurn(role="user", text="לרכב")],
        agent_prompt="שאל שאלת הבהרה", sources=["JIMMY"])
    result = ai_crawler.simulate_company_chat("acme", payload)
    assert calls["tool"] == "holycow_guided_finder"
    assert calls["arguments"]["sources"] == ["JIMMY"]
    assert "אני צריך שואב" in calls["arguments"]["part_or_category"]
    assert "לרכב" in calls["arguments"]["part_or_category"]
    assert calls["reply"][3] == result["mcp_result"]
    assert result["agent"]["mode"] == "ai"


def test_chat_simulator_shows_guided_mode_without_provider_key(monkeypatch):
    monkeypatch.setattr(chat_simulator.ai_gateway, "get_company_ai_config", lambda _cid: SimpleNamespace(provider="gemini", api_key=None))
    monkeypatch.setattr(chat_simulator.ai_gateway, "resolve_api_key", lambda *_args: "")
    result = chat_simulator.generate_reply("acme", "answer", [{"role": "user", "text": "hi"}], {"status": "NO_MATCH"})
    assert result["mode"] == "guided"
    assert result["reply"] == ""


def test_ai_reply_copies_only_retrieved_database_evidence(monkeypatch):
    monkeypatch.setattr(chat_simulator.ai_gateway, "get_company_ai_config", lambda _cid: SimpleNamespace(
        provider=AiProvider.GEMINI, api_key="fixture-key", model="fixture-model"))
    monkeypatch.setattr(chat_simulator.ai_gateway, "resolve_api_key", lambda *_args: "fixture-key")

    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return {"candidates": [{"content": {"parts": [{"text":
                '{"action":"answer","evidence_ids":["e1"],"question":"A fabricated fact costs 999 ₪"}'}]}}]}

    class Client:
        def __init__(self, **_kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            pass
        def post(self, *_args, **_kwargs):
            return Response()

    monkeypatch.setattr(chat_simulator.httpx, "Client", Client)
    result = chat_simulator.generate_reply("acme", "ענה מהמידע", [{"role": "user", "text": "כמה עולה?"}],
        {"status": "ANSWER_FOUND", "answers": [{"title": "מחירון", "passage": "מחיר 49 ₪", "url": "https://example.test/prices"}]})
    assert result["mode"] == "ai"
    assert "מחיר 49 ₪" in result["reply"]
    assert "https://example.test/prices" in result["reply"]
    assert "999" not in result["reply"]


def test_ai_question_uses_approved_server_wording(monkeypatch):
    monkeypatch.setattr(chat_simulator.ai_gateway, "get_company_ai_config", lambda _cid: SimpleNamespace(
        provider=AiProvider.GEMINI, api_key="fixture-key", model="fixture-model"))
    monkeypatch.setattr(chat_simulator.ai_gateway, "resolve_api_key", lambda *_args: "fixture-key")

    class Client:
        def __init__(self, **_kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            pass
        def post(self, *_args, **_kwargs):
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {
                "candidates": [{"content": {"parts": [{"text":
                    '{"action":"clarify","question_id":"q2","question":"מוצר שלא קיים עולה 999 ₪?"}'}]}}]})

    monkeypatch.setattr(chat_simulator.httpx, "Client", Client)
    result = chat_simulator.generate_reply("acme", "שאל", [{"role": "user", "text": "אני צריך שואב"}],
        {"status": "DISAMBIGUATION_REQUIRED", "possible_options": ["H11", "H12"]})
    assert result["mode"] == "ai"
    assert result["reply"] == "לאיזה שימוש אתה צריך את המוצר?"
    assert "999" not in result["reply"]


def test_simulation_requires_vector_database(monkeypatch):
    monkeypatch.setattr(ai_crawler, "_vector_search_ready", lambda _cid: False)
    payload = ai_crawler.ChatSimulationPayload(history=[ai_crawler.ChatTurn(role="user", text="שואב")], agent_prompt="ענה")
    from fastapi import HTTPException
    import pytest
    with pytest.raises(HTTPException) as failure:
        ai_crawler.simulate_company_chat("acme", payload)
    assert failure.value.status_code == 503


def test_required_vector_query_does_not_use_local_fallback(monkeypatch):
    from backend.services import search_service as search_module
    def unavailable(_text):
        raise RuntimeError("embedding offline")
    monkeypatch.setattr(search_module.embedding_service, "embed_text", unavailable)
    import pytest
    with pytest.raises(RuntimeError, match="embedding"):
        search_module.search_service._pgvector_hybrid_search(
            "vacuum cleaner", ["JIMMY"], 3, False, 0,
            company_id="acme", require_vector=True)
