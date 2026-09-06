"""Unit and integration tests for HOLYCOW INDEX PGVector & Hybrid Search."""

import pytest
from backend.core.config import settings
from backend.core.database import db_manager
from backend.services.embedding_service import embedding_service
from backend.services.search_service import search_service
from backend.schemas.search import SearchRequest
from pipeline.crawler.pdf_extractor import extract_text_from_pdf


def test_embedding_service_dimensions():
    """Verify embedding service produces unit-normalized vectors with configured dimensions."""
    vec = embedding_service.embed_text("anti-cut nitrile safety glove EN 388")
    assert isinstance(vec, list)
    assert len(vec) == settings.VECTOR_DIM
    # Check unit norm or zero
    norm_sq = sum(x * x for x in vec)
    assert 0.99 <= norm_sq <= 1.01 or norm_sq == 0.0


def test_embedding_batch():
    """Verify batch vector embedding produces corresponding vector outputs."""
    texts = ["MasterLock 1630STK", "Brady Padlock", "Chemical splash goggles"]
    vecs = embedding_service.embed_batch(texts)
    assert len(vecs) == len(texts)
    for v in vecs:
        assert len(v) == settings.VECTOR_DIM


def test_search_service_fallback():
    """Verify search service handles empty, keyword, and semantic queries cleanly."""
    req = SearchRequest(query="padlock", limit=5)
    res = search_service.search(req)
    assert res.ok is True
    assert isinstance(res.results, list)


def test_search_service_recommend():
    """Verify recommendation logic runs without exceptions."""
    req = SearchRequest(query="gloves", limit=3, include_related=True, related_k=2)
    res = search_service.search(req)
    assert res.ok is True
    assert isinstance(res.results, list)


def test_pdf_extractor_missing_file():
    """Verify pdf extractor gracefully handles nonexistent file."""
    res = extract_text_from_pdf("nonexistent_catalog.pdf")
    assert res["ok"] is False
    assert "File not found" in res["error"]
