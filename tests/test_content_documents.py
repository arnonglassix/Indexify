"""Content pages prepared for search: chunking, row shape, and result balancing."""

import json

from backend.services.content_documents import (
    collect_page_rows,
    page_chunks,
    rows_for_page,
    split_sections,
)
from backend.services.search_service import _balanced_selection

PAGE = {
    "url": "https://example.com/help/devices",
    "title": "Which devices are supported?",
    "lang": "en",
    "word_count": 120,
    "content_hash": "abc123",
    "images": [{"url": "https://example.com/i/tv.png", "alt": "TV"}],
    "markdown": (
        "Any device with an internet connection and the app installed can be used.\n\n"
        "## Televisions\n\n"
        "| Model | System |\n| --- | --- |\n| LG | WEB OS |\n\n"
        "## Streamers\n\n"
        "Streamers based on Android TV are supported when running version 8 or above, "
        "which covers most devices sold in the last few years by the major brands."
    ),
}


def test_sections_split_on_headings():
    sections = split_sections(PAGE["markdown"])
    assert [heading for heading, _ in sections] == ["", "Televisions", "Streamers"]
    assert "internet connection" in sections[0][1]
    assert "| LG | WEB OS |" in sections[1][1]


def test_each_chunk_carries_its_own_heading():
    """A retrieved chunk is quoted on its own, so it has to say what it is about."""
    chunks = page_chunks(PAGE)
    assert len(chunks) == 3
    streamers = next(chunk for chunk in chunks if chunk["heading"] == "Streamers")
    assert streamers["text"].startswith("Streamers")
    assert "Android TV" in streamers["text"]


def test_rows_are_addressable_per_chunk_and_carry_the_page():
    rows = rows_for_page(PAGE, company_id="acme", vendor="help")
    assert [row["doc_id"] for row in rows] == [
        "https://example.com/help/devices#chunk-0",
        "https://example.com/help/devices#chunk-1",
        "https://example.com/help/devices#chunk-2",
    ]
    for row in rows:
        assert row["doc_type"] == "page"
        assert row["company_id"] == "acme"
        assert row["vendor"] == "help"
        # Every chunk points back at the page it came from, so a result can be cited.
        assert row["url"] == PAGE["url"]
        assert row["product_name"] == PAGE["title"]
        assert row["raw_data"]["content_hash"] == "abc123"


VO2_TABLE = "\n".join([
    "| גיל | מעולה | טוב מאוד | טוב |",
    "| --- | --- | --- | --- |",
    "| 20-29 | 55.4 | 51.1 | 45.4 |",
    "| 30-39 | 54 | 48.3 | 44 |",
    "| 40-49 | 52.5 | 46.4 | 42.4 |",
])


def test_a_table_is_its_own_chunk_with_the_paragraph_that_introduces_it():
    markdown = (
        "# תכונות דופק\n\n"
        "VO2 מקס הוא נפח החמצן המרבי שהגוף יכול לצרוך בדקה, והוא מדד מקובל לכושר אירובי.\n\n"
        "הטבלאות הבאות מציגות ערכי VO2 מקס מסווגים לפי גיל לגברים.\n"
        f"{VO2_TABLE}\n\n"
        "למידע נוסף פנו לספרות המקצועית בנושא כושר לב-ריאה ואימון סבולת לאורך זמן."
    )
    chunks = page_chunks({"url": "https://x.test/manual.pdf#page=33", "markdown": markdown})

    tables = [chunk for chunk in chunks if "| 20-29 | 55.4" in chunk["text"]]
    assert len(tables) == 1
    table_chunk = tables[0]["text"]
    assert table_chunk.startswith("תכונות דופק\n\nהטבלאות הבאות מציגות ערכי VO2 מקס")
    assert "VO2 מקס הוא נפח החמצן" not in table_chunk
    assert table_chunk.rstrip().endswith("| 40-49 | 52.5 | 46.4 | 42.4 |")
    # The text around the table stays searchable in its own chunks.
    assert any("נפח החמצן" in chunk["text"] for chunk in chunks)
    assert any("ספרות המקצועית" in chunk["text"] and "|" not in chunk["text"] for chunk in chunks)


def test_a_long_table_is_split_with_its_header_repeated():
    rows = [f"| שורה {n} | {'ערך ארוך למילוי המקום בטבלה ' * 6} |" for n in range(80)]
    markdown = "# טבלה גדולה\n\n" + "\n".join(["| שם | ערך |", "| --- | --- |", *rows])

    chunks = [chunk["text"] for chunk in page_chunks({"url": "https://x.test/t", "markdown": markdown})]

    assert len(chunks) > 1
    assert all("| שם | ערך |\n| --- | --- |" in chunk for chunk in chunks)
    assert sum(chunk.count("| שורה ") for chunk in chunks) == 80


def test_a_page_without_text_produces_no_rows():
    assert rows_for_page({"url": "https://example.com/x", "markdown": ""},
                         company_id="acme", vendor="help") == []
    assert rows_for_page({"markdown": "text"}, company_id="acme", vendor="help") == []


def test_collect_reads_every_source_under_the_company(tmp_path):
    vendor = tmp_path / "companies" / "acme" / "help"
    vendor.mkdir(parents=True)
    (vendor / "pages.jsonl").write_text(
        json.dumps(PAGE, ensure_ascii=False) + "\n" + "{ broken\n", encoding="utf-8")

    rows, errors = collect_page_rows(tmp_path, "acme")

    assert len(rows) == 3
    assert all(row["company_id"] == "acme" for row in rows)
    # A damaged line is reported, never silently dropped and never fatal.
    assert len(errors) == 1 and "pages.jsonl:2" in errors[0]


def test_collect_returns_nothing_when_a_company_has_no_pages(tmp_path):
    (tmp_path / "companies" / "acme").mkdir(parents=True)
    assert collect_page_rows(tmp_path, "acme") == ([], [])


def _entry(score, doc_type):
    return (score, 0.5, 0.1, {"doc_type": doc_type, "product_name": f"{doc_type}-{score}"})


def test_balancing_reserves_room_for_the_minority_kind():
    """Ranked together, one kind can take every slot. A question like "how do I fit
    this" must still surface the product, and vice versa."""
    scored = [_entry(90 - index, "page") for index in range(9)] + [_entry(50, "product")]
    selected = _balanced_selection(scored, limit=6)

    kinds = [entry[3]["doc_type"] for entry in selected]
    assert len(selected) == 6
    assert "product" in kinds, "the only product must not be crowded out by pages"
    assert kinds.count("page") == 5


def test_balancing_is_inert_when_only_one_kind_exists():
    scored = [_entry(90 - index, "product") for index in range(8)]
    selected = _balanced_selection(scored, limit=5)
    assert [entry[0] for entry in selected] == [90, 89, 88, 87, 86]


def test_balancing_keeps_ranking_order_within_the_result():
    scored = [_entry(90, "page"), _entry(80, "product"), _entry(70, "page"), _entry(60, "product")]
    selected = _balanced_selection(scored, limit=3)
    scores = [entry[0] for entry in selected]
    assert scores == sorted(scores, reverse=True)
