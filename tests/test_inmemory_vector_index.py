"""Unit tests for InMemoryCatalogIndex & Fast Vector Ranking."""

import json
from pathlib import Path
import pytest
from backend.services.search_service import InMemoryCatalogIndex, search_service
from backend.schemas.search import SearchRequest


def test_inmemory_index_build_and_search(tmp_path: Path):
    idx = InMemoryCatalogIndex()
    # Create fake catalog structure
    vendor_dir = tmp_path / "uvex"
    vendor_dir.mkdir(parents=True)
    products_file = vendor_dir / "products.jsonl"

    items = [
        {
            "doc_id": "uvex_glove_1",
            "vendor": "uvex",
            "product_name": "uvex phynomic C5 Cut Protection Gloves",
            "sku": "60081",
            "mpn": "6008108",
            "description": "High level cut protection (Level C/5) with excellent grip and tactile feel.",
            "specs": {"Cut Level": "5", "Standard": "EN 388"},
        },
        {
            "doc_id": "uvex_glasses_2",
            "vendor": "uvex",
            "product_name": "uvex pheos cx2 Safety Glasses",
            "sku": "9198257",
            "mpn": "9198257",
            "description": "Ergonomic safety eyewear with anti-fog coating for industrial use.",
            "specs": {"Lens Coating": "supravision excellence"},
        },
    ]

    with open(products_file, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it) + "\n")

    count = idx.build_from_root(str(tmp_path))
    assert count == 2
    assert idx.total_products == 2

    # 1. Exact SKU Search
    results, _ = idx.search("60081", limit=5)
    assert len(results) > 0
    top_prod, score, matched = results[0]
    assert top_prod["sku"] == "60081"
    assert "Exact SKU Match" in str(matched)

    # 2. Semantic Search
    results, _ = idx.search("safety eyewear with anti-fog", limit=5)
    assert len(results) > 0
    top_prod, score, matched = results[0]
    assert "glasses" in top_prod["product_name"].lower() or "eyewear" in top_prod["description"].lower()

    # 3. Vendor Filter
    results, _ = idx.search("glove", vendors=["unknown_brand"], limit=5)
    assert len(results) == 0


def test_search_service_live_integration():
    req = SearchRequest(query="Master Lock", limit=3)
    res = search_service.search(req)
    assert res.ok is True
    assert isinstance(res.results, list)
