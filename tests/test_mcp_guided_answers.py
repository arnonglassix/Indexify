"""The guided finder answers from a company's catalog, its knowledge pages, or both.

The chat simulator asked "כמה עולה מנוי" and showed "here is what I found" with nothing
after it: the question arrived as user_message, which the tool ignored, and a page has
no SKU to pinpoint, so the answer was never handed over.
"""

import backend.mcp.tools as tools
from backend.schemas.search import ProductItem, SearchResponse


def page(doc_id, score, url, text, title="מחירים"):
    return ProductItem(doc_id=doc_id, product_name=title, vendor="TV", doc_type="page", score=score, url=url, description=text)


def product(doc_id, score, name, sku, specs=None):
    return ProductItem(doc_id=doc_id, product_name=name, vendor="Brady", doc_type="product", score=score,
                       sku=sku, catalog_number=sku, specs=specs or {})


def stub(monkeypatch, results, queries=None):
    def search(req):
        if queries is not None:
            queries.append(req.query)
        return SearchResponse(results=results, count=len(results), total=len(results))
    monkeypatch.setattr(tools.search_service, "search", search)


def finder(**arguments):
    return tools.execute_mcp_tool("holycow_guided_finder", {"company_id": "acme", **arguments})


def test_a_question_answered_by_a_page_returns_the_passage_once_per_page(monkeypatch):
    stub(monkeypatch, [
        page("p1#0", 38.0, "https://tv.example/", "מינוי ב-49.90 ₪ לחודש"),
        page("p1#1", 31.0, "https://tv.example/", "עוד קטע מאותו דף"),
        page("p2#0", 30.0, "https://tv.example/aboutus", "64.90 ₪"),
        product("x1", 20.0, "Padlock", "B-1"),
    ])
    result = finder(part_or_category="כמה עולה מנוי")
    assert result["status"] == "ANSWER_FOUND"
    assert [a["url"] for a in result["answers"]] == ["https://tv.example/", "https://tv.example/aboutus"]
    assert "49.90" in result["answers"][0]["passage"]
    assert result["products"][0]["name"] == "Padlock"
    assert "agent_instruction" in result


def test_user_message_is_the_question_when_sent_by_a_chat_client(monkeypatch):
    queries = []
    stub(monkeypatch, [page("p1#0", 38.0, "https://tv.example/", "49.90 ₪")], queries)
    assert finder(user_message="כמה עולה מנוי")["status"] == "ANSWER_FOUND"
    assert "כמה עולה מנוי" in queries[0]


def test_a_single_product_is_pinpointed_and_related_pages_come_along(monkeypatch):
    stub(monkeypatch, [product("x1", 70.0, "Padlock", "B-1"), page("p1#0", 40.0, "https://tv.example/guide", "איך נועלים")])
    result = finder(part_or_category="מנעול")
    assert result["status"] == "EXACT_MATCH_FOUND"
    assert result["pinpointed_sku"] == "B-1"
    assert result["answers"][0]["url"] == "https://tv.example/guide"


def test_several_products_are_disambiguated_without_pages_among_the_candidates(monkeypatch):
    stub(monkeypatch, [
        product("x1", 60.0, "Padlock steel", "B-1", {"material": "steel"}),
        page("p1#0", 55.0, "https://tv.example/guide", "מדריך"),
        product("x2", 58.0, "Padlock nylon", "B-2", {"material": "nylon"}),
    ])
    result = finder(part_or_category="מנעול")
    assert result["status"] == "DISAMBIGUATION_REQUIRED"
    assert [c["id_or_sku"] for c in result["top_candidates"]] == ["B-1", "B-2"]
    assert result["possible_options"] == ["nylon", "steel"]
    assert result["answers"][0]["title"] == "מחירים"


def test_nothing_found_keeps_a_stable_contract(monkeypatch):
    stub(monkeypatch, [])
    result = finder(part_or_category="משהו שלא קיים")
    assert result["status"] == "NO_MATCH"
    assert result["answers"] == [] and result["products"] == []
    assert result["agent_instruction"]


def test_both_simulator_tools_pass_selected_sources_to_search(monkeypatch):
    requests = []
    def search(req):
        requests.append(req)
        return SearchResponse(results=[], count=0, total=0)
    monkeypatch.setattr(tools.search_service, "search", search)
    tools.execute_mcp_tool("holycow_guided_finder", {
        "company_id": "acme", "part_or_category": "מסנן", "sources": ["JIMMY", "Manuals"]})
    tools.execute_mcp_tool("holycow_hybrid_search", {
        "company_id": "acme", "query": "מסנן", "sources": ["JIMMY", "Manuals"]})
    assert [req.vendors for req in requests] == [["JIMMY", "Manuals"], ["JIMMY", "Manuals"]]
    assert all(req.company_id == "acme" for req in requests)


def test_empty_selected_sources_cannot_expand_to_all(monkeypatch):
    def unexpected_search(_req):
        raise AssertionError("search should not run")
    monkeypatch.setattr(tools.search_service, "search", unexpected_search)
    import pytest
    with pytest.raises(ValueError, match="sources"):
        tools.execute_mcp_tool("holycow_hybrid_search", {"query": "filter", "sources": []})
