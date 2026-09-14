"""Re-ingesting unchanged content must not pay to embed it again.

Embedding is the expensive part of an ingest. A weekly re-crawl of a knowledge base
usually finds almost every page unchanged, but each row arrives without a vector, so
without this every one of them would be embedded from scratch.
"""

from contextlib import contextmanager

import pytest

import backend.services.search_service as search_module
from backend.services.search_service import _row_content_hash, _vector_list


def page_row(url: str, chunk: int, page_hash: str, text: str = "body"):
    return {
        "doc_id": f"{url}#chunk-{chunk}",
        "doc_type": "page",
        "product_name": "Guide",
        "description": text,
        "raw_data": {"content_hash": page_hash, "chunk": chunk, "heading": "H"},
    }


def test_a_page_chunk_is_identified_by_its_page_and_position():
    row = page_row("https://x.test/a", 2, "abc123")
    assert _row_content_hash(row) == "abc123:2"


def test_two_chunks_of_one_page_are_not_interchangeable():
    """Same page, different section: reusing one vector for the other would return
    the wrong part of the article."""
    assert _row_content_hash(page_row("https://x.test/a", 0, "abc")) != \
           _row_content_hash(page_row("https://x.test/a", 1, "abc"))


def test_a_rewritten_page_no_longer_matches():
    before = _row_content_hash(page_row("https://x.test/a", 0, "hash-before"))
    after = _row_content_hash(page_row("https://x.test/a", 0, "hash-after"))
    assert before != after


def test_a_page_without_a_hash_is_never_reused():
    """No identity means no safe comparison, so it must be embedded again."""
    row = page_row("https://x.test/a", 0, "")
    assert _row_content_hash(row) == ""


def test_a_product_is_identified_by_its_own_text():
    first = {"doc_type": "product", "product_name": "Lock", "description": "Steel body"}
    same = {"doc_type": "product", "product_name": "Lock", "description": "Steel body"}
    changed = {"doc_type": "product", "product_name": "Lock", "description": "Brass body"}

    assert _row_content_hash(first) == _row_content_hash(same)
    assert _row_content_hash(first) != _row_content_hash(changed)


def test_a_product_name_and_description_cannot_be_confused():
    """Concatenating without a separator would make these two collide."""
    a = {"doc_type": "product", "product_name": "AB", "description": "C"}
    b = {"doc_type": "product", "product_name": "A", "description": "BC"}
    assert _row_content_hash(a) != _row_content_hash(b)


def test_an_empty_product_has_no_identity():
    assert _row_content_hash({"doc_type": "product", "product_name": "", "description": ""}) == ""


def test_a_stored_vector_comes_back_as_a_plain_list():
    """The pgvector driver returns its own Vector type, which has no len(). Handing it
    on unconverted failed the whole ingest transaction on the first reused row."""
    Vector = pytest.importorskip("pgvector").Vector
    assert _vector_list(Vector([0.5, 1.5])) == [0.5, 1.5]
    assert _vector_list([1, 2]) == [1.0, 2.0]
    assert _vector_list(None) is None


def test_reusable_embeddings_can_be_measured_and_written_back(monkeypatch):
    Vector = pytest.importorskip("pgvector").Vector
    row = page_row("https://x.test/a", 0, "abc")
    stored = {"doc_id": row["doc_id"], "doc_type": "page", "product_name": row["product_name"],
              "description": row["description"], "embedding": Vector([0.1] * 4), "raw_data": {"raw_data": row["raw_data"]}}

    class Cursor:
        def execute(self, *args):
            pass

        def fetchall(self):
            return [stored]

    @contextmanager
    def connection():
        class Connection:
            @contextmanager
            def cursor(self):
                yield Cursor()
        yield Connection()

    monkeypatch.setattr(search_module.db_manager, "get_connection", connection)
    found = search_module.search_service._reusable_embeddings([row], "acme", "model-v1")

    content_hash, embedding = found[row["doc_id"]]
    assert content_hash == _row_content_hash(row)
    assert len(embedding) == 4
