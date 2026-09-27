"""PDF manuals become searchable content pages, one per chapter of their own outline."""

from types import SimpleNamespace

import pytest

import pipeline.crawler.pdf_pages as pdf_pages
from pipeline.config import SiteConfig
from pipeline.crawler.engine import _enqueue_discovered_links, crawl_site

MANUAL = "https://www8.garmin.com/manuals/webhelp/vivomove3_3S/HE-IL/vivomove_3_3S_OM_HE-IL.pdf"
BODY = "השעון מציג את הזמן, הצעדים והדופק שלך לאורך כל היום " * 4


class Bookmark:
    def __init__(self, title, page):
        self.title = title
        self.page = page


class FakeReader:
    """Stands in for pypdf.PdfReader: pages, metadata, and a nested outline."""

    def __init__(self, texts, outline=None, title="‎vívomove® 3/3S מדריך למשתמש"):
        self.pages = [SimpleNamespace(extract_text=lambda text=text: text) for text in texts]
        self.metadata = {"/Title": title}
        self.outline = outline or []

    def get_destination_page_number(self, bookmark):
        return bookmark.page


def use_reader(monkeypatch, reader):
    monkeypatch.setattr(pdf_pages, "PdfReader", lambda source: reader)


def body(page):
    return f"{BODY} בעמוד {page}"


def manual_pages():
    return [
        "vívomove 3/3S\nתוכן עניינים\nמבוא 5\n1",
        "vívomove 3/3S\nמבוא\nהפעלה והגדרה של השעון\n" + body(2) + "\n2",
        "vívomove 3/3S\nמצבי התקן\n" + body(3) + "\n3",
        "vívomove 3/3S\nוידג'טים\nיעד אוטומטי\n" + body(4) + "\n4",
        "vívomove 3/3S\nסרגל תנועה\n" + body(5) + "\n5",
    ]


def test_each_chapter_becomes_a_page_that_opens_the_pdf_at_that_chapter(monkeypatch):
    outline = [Bookmark("תוכן עניינים", 0), Bookmark("מבוא", 1),
               [Bookmark("הפעלה והגדרה של השעון", 1), Bookmark("מצבי התקן", 2)],
               Bookmark("וידג'טים", 3), [Bookmark("יעד אוטומטי", 3), [Bookmark("סרגל תנועה", 4)]]]
    use_reader(monkeypatch, FakeReader(manual_pages(), outline))
    documents = pdf_pages.pdf_document_pages(MANUAL, b"%PDF", min_words=10)

    assert [d.url for d in documents] == [f"{MANUAL}#page=2", f"{MANUAL}#page=4"]
    assert documents[0].title == "vívomove® 3/3S מדריך למשתמש - מבוא"
    assert "## הפעלה והגדרה של השעון" in documents[0].markdown and "## מצבי התקן" in documents[0].markdown
    assert "### סרגל תנועה" in documents[1].markdown
    # Running headers and page numbers are page furniture, not content.
    assert "vívomove 3/3S" not in documents[0].markdown and "\n\n2\n\n" not in documents[0].markdown
    assert documents[0].lang == "he" and documents[0].source == "pdf"
    assert documents[0].to_row()["doc_id"] == f"{MANUAL}#page=2"


def test_chapters_starting_on_the_same_page_are_one_document(monkeypatch):
    """Garmin's manual has two chapters starting on page 18; kept apart they shared a
    #page link and one overwrote the other in search."""
    pages = ["intro " + body(1), "שעון עצר\n" + body(2) + "\nתכונות Bluetooth\n" + body(22), body(3)]
    outline = [Bookmark("מבוא", 0), Bookmark("שעון עצר", 1), Bookmark("תכונות Bluetooth", 1), Bookmark("נספח", 2)]
    use_reader(monkeypatch, FakeReader(pages, outline))
    documents = pdf_pages.pdf_document_pages(MANUAL, b"%PDF", min_words=10)
    assert [d.url.rsplit("#", 1)[1] for d in documents] == ["page=1", "page=2", "page=3"]
    assert documents[1].title.endswith("שעון עצר / תכונות Bluetooth")
    assert "# תכונות Bluetooth" in documents[1].markdown


def test_mirrored_brackets_and_glued_step_numbers_are_repaired():
    assert pdf_pages._fix_hebrew_line("מציג את הדופק בפעימות לדקה )bpm(.") == "מציג את הדופק בפעימות לדקה (bpm)."
    assert pdf_pages._fix_hebrew_line("1גע נגיעה ארוכה במסך") == "1. גע נגיעה ארוכה במסך"
    assert pdf_pages._fix_hebrew_line("Heart rate (bpm) 12") == "Heart rate (bpm) 12"
    assert pdf_pages._fix_hebrew_line("הדופק (bpm) תקין") == "הדופק (bpm) תקין"


def seg(y, left, right, size=10.0):
    return pdf_pages._Segment(y, left, right, size)


def vo2_geometry():
    """Garmin's VO2 max table, as its glyph groups and runs sit on the page (right to left)."""
    rows = [
        (491.6, [("גברים", 520), ("אחוזון", 457), ("20 – 29", 408), ("30 – 39", 346)]),
        (470.4, [("מעולה", 518), ("95", 470), ("55 . 4", 408), ("54", 346)]),
        (449.2, [("מצוין", 522), ("80", 470), ("51 . 1", 408), ("48 . 3", 346)]),
        (428.0, [("טוב", 528), ("60", 470), ("45 . 4", 408), ("44", 346)]),
    ]
    segments, runs = [], []
    for y, cells in rows:
        for text, x in cells:
            segments.append(seg(y, x, x + 24))
            runs.append((y, float(x), text))
    return segments, runs


VO2_RTL = [
    ["גברים", "אחוזון", "20 – 29", "30 – 39"],
    ["מעולה", "95", "55.4", "54"],
    ["מצוין", "80", "51.1", "48.3"],
    ["טוב", "60", "45.4", "44"],
]
VO2_PLAIN_LINES = ["הטבלאות הבאות מציגות סיווגים", "גבריםאחוזון20 – 2930 – 39", "מעולה9555.454",
                   "מצוין8051.148.3", "טוב6045.444", "הנתונים הודפסו מחדש"]


def test_a_hebrew_table_of_numbers_is_read_right_to_left_as_the_page_reads():
    """Garmin's VO2 max table has 7 Hebrew cells out of 48, so counting Hebrew preferred
    left-to-right and reversed every column. The page's own text settles it instead."""
    segments, runs = vo2_geometry()
    [variants] = pdf_pages._tables_from_geometry(segments, runs)
    assert VO2_RTL in variants and [row[::-1] for row in VO2_RTL] in variants
    spliced = pdf_pages._splice_tables(list(VO2_PLAIN_LINES), [variants])
    assert spliced[1].splitlines()[0] == "| גברים | אחוזון | 20 – 29 | 30 – 39 |"
    assert spliced[1].splitlines()[2] == "| מעולה | 95 | 55.4 | 54 |"
    assert spliced[0] == VO2_PLAIN_LINES[0] and spliced[-1] == VO2_PLAIN_LINES[-1]


def test_a_table_of_english_keeps_left_to_right_columns():
    segments, runs = [], []
    for y, cells in ((700, [("Zone", 50), ("% of max HR", 150), ("Benefit", 300)]),
                     (680, [("1", 50), ("50% – 60%", 150), ("Beginner aerobic", 300)]),
                     (660, [("2", 50), ("60% – 70%", 150), ("Basic cardio", 300)])):
        for text, x in cells:
            segments.append(seg(y, x, x + 60))
            runs.append((float(y), float(x), text))
    [variants] = pdf_pages._tables_from_geometry(segments, runs)
    table = variants[0]
    assert table[0] == ["Zone", "% of max HR", "Benefit"] and table[2] == ["2", "60% – 70%", "Basic cardio"]


def test_a_cell_that_wraps_joins_the_row_it_belongs_to():
    """The heart-rate table: "טוב" is the second line of zone 2's benefit cell, printed
    between zone 2 and zone 3; the first line sits above zone 2's number."""
    segments = [seg(706, 527, 544), seg(706, 400, 520), seg(706, 205, 231),
                seg(685, 538, 544), seg(685, 477, 520), seg(685, 73, 231),
                seg(665, 56, 231), seg(659, 538, 544), seg(659, 477, 520), seg(653, 216, 231),
                seg(627, 538, 544), seg(627, 477, 520), seg(627, 80, 231)]
    runs = [(706, 527, "אזור"), (706, 511, "% "), (706, 485, "הדופק"), (706, 457, "המרבי"), (706, 205, "תועלת"),
            (685, 538, "1"), (685, 502, "50% – 60%"), (685, 210, "אימון"), (685, 181, "אירובי"),
            (665, 210, "אימון"), (665, 185, "קרדיו"), (659, 538, "2"), (659, 502, "60% – 70%"), (653, 216, "טוב"),
            (627, 538, "3"), (627, 502, "70% – 80%"), (627, 200, "יכולת")]
    [variants] = pdf_pages._tables_from_geometry(segments, [(float(y), float(x), t) for y, x, t in runs])
    table = variants[0]
    assert table[0] == ["אזור", "% הדופק המרבי", "תועלת"]
    assert table[1] == ["1", "50% – 60%", "אימון אירובי"]
    assert table[2] == ["2", "60% – 70%", "אימון קרדיו טוב"]


def test_steps_lined_up_around_an_icon_are_a_list_not_a_table():
    """Garmin's "• בחר את [icon] כדי לשמור את הפעילות." lines align like columns."""
    bullets, numbered = [], []
    runs_b, runs_n = [], []
    for i, (y, text) in enumerate(((700, "כדי לשמור את הפעילות."), (685, "כדי לחדש את הפעילות."), (670, "כדי למחוק את הפעילות."))):
        for cell, left, right in (("•", 540, 550), ("בחר את", 470, 520), (text, 300, 450)):
            bullets.append(seg(y, left, right))
            runs_b.append((float(y), float(left), cell))
    assert pdf_pages._tables_from_geometry(bullets, runs_b) == []

    for y, cells in ((700, [("1", 540), ("מהיישום Garmin Connect, בחר", 380), ("או", 300), (".", 250)]),
                     (685, [("2", 540), ("בחר אנשי קשר.", 380)]),
                     (670, [("3", 540), ("בצע את ההוראות שעל המסך.", 380)])):
        for cell, left in cells:
            numbered.append(seg(y, left, left + 30))
            runs_n.append((float(y), float(left), cell))
    assert pdf_pages._tables_from_geometry(numbered, runs_n) == []


def test_a_stray_mark_on_its_own_line_does_not_make_a_table():
    """Page 13: "™" sits on a line between two bullet lines; the three lines line up."""
    assert not pdf_pages._looks_like_table([
        [".פילאטיס לפעילות", "בחר את", "•"],
        ["™", "", ""],
        ["לאתגר צעדים Toe-to-Toe.", "בחר את", "•"],
    ])
    assert pdf_pages._looks_like_table(VO2_RTL)


def test_prose_is_never_mistaken_for_a_table():
    segments = [seg(700, 60, 540), seg(685, 60, 540), seg(670, 300, 540), seg(670, 60, 280), seg(655, 60, 540)]
    runs = [(700.0, 500.0, "שורה רגילה של טקסט"), (685.0, 500.0, "עוד שורה"), (670.0, 500.0, "טור"), (655.0, 500.0, "סוף")]
    assert pdf_pages._tables_from_geometry(segments, runs) == []


def test_a_table_replaces_exactly_its_own_plain_lines():
    table = [["גברים", "אחוזון", "20 – 29"], ["מעולה", "95", "55.4"], ["מצוין", "80", "51.1"]]
    lines = ["הטבלאות הבאות מציגות סיווגים", "גבריםאחוזון20 – 29", "מעולה9555.4", "מצוין8051.1", "הנתונים הודפסו מחדש"]
    spliced = pdf_pages._splice_tables(lines, [[table]])
    assert spliced[0] == "הטבלאות הבאות מציגות סיווגים" and spliced[-1] == "הנתונים הודפסו מחדש"
    assert spliced[1] == "| גברים | אחוזון | 20 – 29 |\n| --- | --- | --- |\n| מעולה | 95 | 55.4 |\n| מצוין | 80 | 51.1 |"
    # A table whose cells do not match the text exactly is left out, never half-applied.
    wrong = [["גברים", "אחוזון", "20 – 29"], ["מעולה", "95", "55.9"], ["מצוין", "80", "51.1"]]
    assert pdf_pages._splice_tables(lines, [[wrong]]) == lines
    # Nor is a reversed reading: its order never matches the page.
    assert pdf_pages._splice_tables(lines, [[[row[::-1] for row in table]]]) == lines


def test_cell_words_join_as_written():
    assert pdf_pages._join_runs(["אימון", "קרדיו", "-", "וסקולרי", "בסיסי", ",", "קצב"]) == "אימון קרדיו-וסקולרי בסיסי, קצב"


def test_the_coordinate_shift_is_measured_from_text_both_sources_share():
    words = [(470.4, 419.7, 431.0, 10.0, "95"), (470.4, 467.6, 492.9, 10.0, "הלועמ"), (491.6, 469.0, 492.9, 10.0, "םירבג")]
    runs = [(470.4, 470.7, "95"), (470.4, 518.6, "מעולה"), (491.6, 520.1, "גברים")]
    assert round(pdf_pages._offset(words, runs), 1) == 51.0
    assert pdf_pages._offset(words[:1], runs[:1]) is None


def test_a_pdf_without_an_outline_is_kept_in_groups_of_pages(monkeypatch):
    use_reader(monkeypatch, FakeReader([body(page) for page in range(1, 8)], outline=[], title=""))
    documents = pdf_pages.pdf_document_pages("https://docs.example/guide.pdf", b"%PDF", min_words=10)
    assert [d.url.rsplit("#", 1)[1] for d in documents] == ["page=1", "page=4", "page=7"]
    assert documents[0].title == "guide.pdf - עמודים 1-3" and documents[2].title == "guide.pdf - עמוד 7"


def test_a_near_empty_pdf_keeps_nothing(monkeypatch):
    use_reader(monkeypatch, FakeReader(["", "1"], outline=[]))
    assert pdf_pages.pdf_document_pages("https://docs.example/scan.pdf", b"%PDF") == []


def test_a_content_site_fetches_pdfs_it_links_to_on_another_host():
    content = SiteConfig(name="garmin", start_urls=["https://www.garmin.co.il/manual/"], allowed_hosts=["www.garmin.co.il"], kind="content", scope="site")
    queue, seen, enqueued, catalog, downloads = [], set(), set(), set(), set()
    _enqueue_discovered_links([MANUAL, "https://www8.garmin.com/manuals/index.html"], content, depth=0,
                              queue=queue, seen=seen, enqueued=enqueued, catalog_links=catalog, download_links=downloads)
    assert downloads == {MANUAL} and queue == []  # the document, never the other host's pages

    catalog_cfg = SiteConfig(name="shop", start_urls=["https://www.garmin.co.il/"], allowed_hosts=["www.garmin.co.il"])
    downloads = set()
    _enqueue_discovered_links([MANUAL], catalog_cfg, depth=0, queue=[], seen=set(), enqueued=set(), catalog_links=set(), download_links=downloads)
    assert downloads == {MANUAL}
    catalog_cfg.crawl_content_types = ['pages']
    downloads = set()
    _enqueue_discovered_links([MANUAL], catalog_cfg, depth=0, queue=[], seen=set(), enqueued=set(), catalog_links=set(), download_links=downloads)
    assert downloads == set()


def test_a_crawl_of_a_pdf_keeps_its_chapters_as_pages(tmp_path, monkeypatch):
    monkeypatch.setattr("pipeline.crawler.engine.PLAYWRIGHT_AVAILABLE", False)
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.discover_links_via_zendesk_api", lambda *args: [])
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda *args: True)
    monkeypatch.setattr("pipeline.crawler.engine.discover_urls", lambda *args, **kwargs: [])
    monkeypatch.setattr("pipeline.crawler.engine._auto_heal_vendor_if_needed", lambda *args: None)

    def download(session, url, out_dir):
        path = tmp_path / "manual.pdf"
        path.write_bytes(b"%PDF-1.7")
        return str(path)

    monkeypatch.setattr("pipeline.crawler.engine.download_file", download)
    monkeypatch.setattr("pipeline.crawler.engine.pdf_document_pages",
                        lambda url, source, min_words=25: [pdf_pages.ReadablePage(url=f"{url}#page=5", title="מדריך - מבוא",
                                                                                  markdown=BODY, word_count=40, lang="he", source="pdf")])
    cfg = SiteConfig(name="garmin", start_urls=[MANUAL], allowed_hosts=["www8.garmin.com"], kind="content", scope="single", js_fallback=False)
    result = crawl_site(cfg, str(tmp_path / "companies/ronlight"), "run")

    import json
    rows = [json.loads(line) for line in (tmp_path / "companies/ronlight/garmin/pages.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [row["url"] for row in rows] == [f"{MANUAL}#page=5"]
    assert rows[0]["source"] == "pdf" and result.pages_captured == 1 and result.page_words == 40


def _resumable_pdf_crawl(tmp_path, monkeypatch, stored_rows):
    """A garmin run resumed from a checkpoint that already downloaded the manual."""
    import json

    monkeypatch.setattr("pipeline.crawler.engine.PLAYWRIGHT_AVAILABLE", False)
    monkeypatch.setattr("pipeline.crawler.engine.sleep_polite", lambda cfg: None)
    monkeypatch.setattr("pipeline.crawler.engine.discover_links_via_zendesk_api", lambda *args: [])
    monkeypatch.setattr("pipeline.crawler.engine.RobotsCache.allowed", lambda *args: True)
    monkeypatch.setattr("pipeline.crawler.engine.discover_urls", lambda *args, **kwargs: [])
    monkeypatch.setattr("pipeline.crawler.engine._auto_heal_vendor_if_needed", lambda *args: None)
    downloads = []

    def download(session, url, out_dir):
        downloads.append(url)
        path = tmp_path / "manual.pdf"
        path.write_bytes(b"%PDF-1.7")
        return str(path)

    monkeypatch.setattr("pipeline.crawler.engine.download_file", download)
    monkeypatch.setattr("pipeline.crawler.engine.pdf_document_pages",
                        lambda url, source, min_words=25: [pdf_pages.ReadablePage(url=f"{url}#page=5", title="מדריך - מבוא",
                                                                                  markdown=BODY, word_count=40, lang="he", source="pdf")])
    site = tmp_path / "companies/ronlight/garmin"
    site.mkdir(parents=True)
    (site / "checkpoint.json").write_text(json.dumps({
        "queue": [], "seen": [MANUAL], "enqueued": [MANUAL], "download_links": [MANUAL],
        "downloaded_urls": [MANUAL], "pages_crawled": 1,
    }), encoding="utf-8")
    (site / "pages.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in stored_rows), encoding="utf-8")
    cfg = SiteConfig(name="garmin", start_urls=[MANUAL], allowed_hosts=["www8.garmin.com"], kind="content", scope="single", js_fallback=False)
    crawl_site(cfg, str(tmp_path / "companies/ronlight"), "run", resume=True)
    rows = [json.loads(line) for line in (site / "pages.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    return rows, downloads


def test_a_resumed_crawl_reads_a_pdf_that_was_downloaded_but_never_read(tmp_path, monkeypatch):
    # The run that downloaded it predates PDF reading, or stopped before reading it.
    rows, downloads = _resumable_pdf_crawl(tmp_path, monkeypatch, stored_rows=[])

    assert downloads == [MANUAL]
    assert [(row["url"], row["source"]) for row in rows] == [(f"{MANUAL}#page=5", "pdf")]


def test_a_resumed_crawl_does_not_fetch_a_pdf_whose_sections_are_stored(tmp_path, monkeypatch):
    stored = [{"url": f"{MANUAL}#page=5", "title": "מדריך - מבוא", "markdown": BODY, "word_count": 40, "source": "pdf"}]

    rows, downloads = _resumable_pdf_crawl(tmp_path, monkeypatch, stored_rows=stored)

    assert downloads == []
    assert [row["url"] for row in rows] == [f"{MANUAL}#page=5"]
