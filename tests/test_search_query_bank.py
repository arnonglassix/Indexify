"""Phase 5 search validation: exact SKU, Hebrew/English, and company isolation.

Runs entirely against the in-memory index (no PostgreSQL required), which is the
same fallback path the service uses when the database is unavailable.
"""

import json
from pathlib import Path

import pytest

from backend.services.search_service import InMemoryCatalogIndex


def _write(root: Path, company_id: str, vendor: str, rows: list[dict]) -> None:
    folder = root / "companies" / company_id / vendor
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "products.jsonl", "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


@pytest.fixture()
def index(tmp_path: Path) -> InMemoryCatalogIndex:
    root = tmp_path / "out"
    _write(root, "alpha", "masterlock", [
        {
            "doc_id": "alpha-USB-210",
            "vendor": "masterlock",
            "product_name": "MasterLock USB-210 מנעול בטיחות ניילון אדום",
            "sku": "USB-210",
            "catalog_number": "USB-210",
            "description": "Non-conductive nylon safety padlock, red body.",
            "specs": {"material": "nylon", "color": "red"},
            "is_product_detail": True,
            "url": "https://alpha.example/p/USB-210",
        },
        {
            "doc_id": "alpha-GLV-9",
            "vendor": "masterlock",
            "product_name": "כפפות בטיחות עמידות בחיתוך רמה 5",
            "sku": "GLV-9",
            "catalog_number": "GLV-9",
            "description": "Cut resistant safety gloves level 5.",
            "is_product_detail": True,
            "url": "https://alpha.example/p/GLV-9",
        },
    ])
    _write(root, "beta", "brady", [
        {
            "doc_id": "beta-RED-500",
            "vendor": "brady",
            "product_name": "Brady RED-500 Lockout Tag",
            "sku": "RED-500",
            "catalog_number": "RED-500",
            "description": "Durable lockout/tagout tag.",
            "is_product_detail": True,
            "url": "https://beta.example/p/RED-500",
        },
    ])

    idx = InMemoryCatalogIndex()
    assert idx.build_from_root(str(root)) == 3
    return idx


def test_exact_catalog_number_returns_the_right_product(index: InMemoryCatalogIndex):
    results, _ = index.search("USB-210", company_id="alpha", limit=5)
    assert results, "exact catalog number should match"
    top_prod, _score, _matched = results[0]
    assert top_prod["catalog_number"] == "USB-210"


def test_hebrew_product_name_query(index: InMemoryCatalogIndex):
    results, _ = index.search("מנעול בטיחות אדום", company_id="alpha", limit=5)
    assert results, "Hebrew product-name query should match"
    assert results[0][0]["catalog_number"] == "USB-210"


def test_company_isolation_no_cross_leak(index: InMemoryCatalogIndex):
    # Whatever the query, results under one company scope must all belong to it
    # (fuzzy token overlap is fine as long as it never crosses companies).
    for query in ["RED-500", "USB-210", "lockout", "מנעול", "red", "safety"]:
        for cid in ("alpha", "beta"):
            results, _ = index.search(query, company_id=cid, limit=10)
            for product, _score, _matched in results:
                assert product["company_id"] == cid, f"{query!r} under {cid} leaked {product['company_id']}"
    # Correct scope still resolves each side's own catalog number.
    assert index.search("RED-500", company_id="beta", limit=5)[0][0][0]["catalog_number"] == "RED-500"


def test_missing_product_returns_empty(index: InMemoryCatalogIndex):
    results, _ = index.search("NONEXISTENT-999", company_id="alpha", limit=5)
    assert results == []


def test_hebrew_query_matches_english_only_product(tmp_path):
    """A Hebrew query should find an English-only catalog entry via HE->EN expansion."""
    from backend.services.search_service import _expand_english_terms, InMemoryCatalogIndex

    # lexicon sanity
    assert "lock" in _expand_english_terms("מנעול")
    assert "flashlight" in _expand_english_terms("פנס")

    root = tmp_path / "out"
    _write(root, "alpha", "masterlock", [{
        "doc_id": "alpha-EN1",
        "vendor": "masterlock",
        "product_name": "Commercial Safety Padlock",  # English only, no Hebrew
        "sku": "P-500",
        "catalog_number": "P-500",
        "description": "Heavy duty steel padlock lock for industrial use.",
        "is_product_detail": True,
        "url": "https://alpha.example/p/P-500",
    }])
    idx = InMemoryCatalogIndex()
    assert idx.build_from_root(str(root)) == 1

    # Hebrew query for "lock" must surface the English-only product.
    results, _ = idx.search("מנעול lock", company_id="alpha", limit=5)
    assert results, "Hebrew 'מנעול' should match the English padlock product"
    assert results[0][0]["catalog_number"] == "P-500"


def test_learned_terms_cache_feeds_expansion(tmp_path, monkeypatch):
    """Terms learned from the online model persist and augment later expansions."""
    from backend.core.config import settings
    import backend.services.search_service as ss

    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    ss._LEARNED_TERMS = None  # reset module cache to the temp state root

    # Before learning: an out-of-lexicon Hebrew phrase yields no English terms.
    assert ss._expand_english_terms("עוגת שוקולד בלגית") == []

    # Simulate the online model teaching us the mapping; it must persist.
    ss._save_learned(ss._normalize_query_key("עוגת שוקולד בלגית"), ["belgian chocolate cake", "dessert"])
    assert (tmp_path / "learned_query_terms.json").exists()

    # After learning: the same query now expands to the learned English terms.
    terms = ss._expand_english_terms("עוגת שוקולד בלגית")
    assert "chocolate" in terms and "cake" in terms

    # A fresh load (cold cache) still sees the persisted mapping.
    ss._LEARNED_TERMS = None
    assert "dessert" in ss._expand_english_terms("עוגת שוקולד בלגית")
