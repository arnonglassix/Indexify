"""Menus and footers repeated across a crawl's pages are removed from each page."""

import json

from pipeline.crawler.boilerplate import strip_repeated_blocks

MENU = "שעונים חכמים · שעוני ריצה · שעוני צלילה · מכשירי GPS לרכב · אביזרים ורצועות"
FOOTER = "כל הזכויות שמורות לגרמין ישראל. משלוח חינם בהזמנה מעל 300 שקלים לכל הארץ."


def page(number, body, source="dom"):
    markdown = f"{MENU}\n\n# מוצר {number}\n\n{body}\n\n{FOOTER}"
    return {"url": f"https://x.test/p{number}", "markdown": markdown, "word_count": len(markdown.split()),
            "content_hash": f"h{number}", "source": source}


def bodies(count):
    return [page(n, f"תיאור ייחודי של מוצר מספר {n} עם פרטים שאין באף דף אחר באתר") for n in range(count)]


def test_a_menu_and_footer_on_every_page_are_removed_and_the_page_text_stays():
    rows, removed = strip_repeated_blocks(bodies(10))

    assert removed == 20
    for number, row in enumerate(rows):
        assert MENU not in row["markdown"] and FOOTER not in row["markdown"]
        assert row["markdown"] == f"# מוצר {number}\n\nתיאור ייחודי של מוצר מספר {number} עם פרטים שאין באף דף אחר באתר"
        # A new hash, so the next ingest writes the cleaner page.
        assert row["content_hash"] != f"h{number}"
        assert row["word_count"] == len(row["markdown"].split())


def test_a_small_crawl_is_left_alone():
    rows = bodies(5)
    assert strip_repeated_blocks(rows) == (rows, 0)


def test_text_on_only_some_pages_is_kept():
    rows = bodies(10)
    shared = "הוראות כביסה משותפות לחלק מהרצועות בלבד, לא לכל המוצרים באתר"
    for row in rows[:3]:
        row["markdown"] += f"\n\n{shared}"
    cleaned, _ = strip_repeated_blocks(rows)
    assert all(shared in row["markdown"] for row in cleaned[:3])


def test_headings_tables_and_pdf_sections_are_never_removed():
    table = "| מדד | ערך |\n| --- | --- |\n| סוללה | 5 ימים |"
    rows = [page(n, f"פרטים ייחודיים למוצר {n} שלא חוזרים בשום מקום אחר\n\n{table}") for n in range(10)]
    rows.append({"url": "https://x.test/manual.pdf#page=3", "markdown": f"{MENU}\n\nפרק מתוך המדריך", "source": "pdf"})

    cleaned, _ = strip_repeated_blocks(rows)

    assert all(table in row["markdown"] for row in cleaned[:10])
    assert cleaned[10] is rows[10]


def test_a_page_that_is_only_menu_is_kept_as_it_was():
    rows = bodies(10)
    rows.append({"url": "https://x.test/menu", "markdown": f"{MENU}\n\n{FOOTER}", "source": "dom"})
    cleaned, _ = strip_repeated_blocks(rows)
    assert cleaned[-1] is rows[-1]


def test_a_crawl_writes_pages_without_the_site_menu(tmp_path, monkeypatch):
    from pipeline.config import SiteConfig
    from pipeline.crawler import crawl_site
    from tests.test_content_crawl import _no_network

    nav = "<p>" + MENU + "</p>"
    pages = {}
    links = "".join(f'<a href="/help/p{n}">p{n}</a>' for n in range(10))
    for n in range(10):
        pages[f"https://example.com/help/p{n}"] = (
            f"<html><head><title>Page {n}</title></head><body><main>{nav}<h1>Page {n}</h1>"
            f"<p>Unique guidance number {n} that explains one specific setting in plenty of words "
            f"so the page is long enough to keep and clearly different from every other page.</p>"
            f"{links}</main></body></html>")
    _no_network(monkeypatch, pages)
    monkeypatch.setattr("pipeline.crawler.engine.discover_urls", lambda *args, **kwargs: [])
    cfg = SiteConfig(name="Help", start_urls=["https://example.com/help/p0"], allowed_hosts=["example.com"],
                     max_pages=20, max_depth=3, kind="content", scope="section", js_fallback=False)

    result = crawl_site(cfg, str(tmp_path), run_id="r1")

    rows = [json.loads(line) for line in (tmp_path / "Help" / "pages.jsonl").read_text(encoding="utf-8").splitlines() if line]
    assert len(rows) == 10
    assert all(MENU not in row["markdown"] for row in rows)
    assert result.boilerplate_blocks_removed >= 10
    assert json.loads((tmp_path / "Help" / "report.json").read_text(encoding="utf-8"))["boilerplate_blocks_removed"] >= 10
