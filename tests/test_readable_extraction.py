"""Readable page extraction: content pages rendered to Markdown.

The embedded-payload fixture mirrors the shape of a real target,
https://freetv.tv/help-center/22 -- a Next.js help-centre article whose answers
live in collapsible sections. On that page the served DOM holds no answers and no
tables at all; everything sits in the __NEXT_DATA__ script and is hydrated in the
browser. A crawler that only reads the DOM captures nothing there, so that path is
covered here explicitly.
"""

import json

from pipeline.crawler.readable import extract_readable, html_to_markdown

TV_TABLE = (
    '<figure class="table"><table><thead><tr>'
    "<th>דגם טלוויזיה</th><th>מערכת הפעלה</th><th>שנות ייצור</th>"
    "</tr></thead><tbody>"
    "<tr><td>LG</td><td>WEB OS</td><td>2018 והלאה</td></tr>"
    "<tr><td>Hisense</td><td>VIDAA</td><td>2020 והלאה</td></tr>"
    "</tbody></table></figure>"
)


def next_data_page(attributes: dict) -> str:
    """A hydrated content page: a near-empty body plus the article as JSON."""
    payload = {"props": {"pageProps": {"adata": {"id": 22, "attributes": attributes}}},
               "page": "/help-center/[id]", "buildId": "fixture"}
    return (
        "<!doctype html><html lang='he'><head><title>מרכז העזרה</title></head><body>"
        "<nav><a href='/'>דף הבית</a></nav>"
        "<div id='__next'><section><h2>טלוויזיות</h2></section>"
        "<section><h2>סטרימרים</h2></section></div>"
        f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(payload, ensure_ascii=False)}</script>'
        "</body></html>"
    )


def test_embedded_payload_is_preferred_over_an_unhydrated_dom():
    html = next_data_page({
        "Title": "באילו מכשירים ניתן לצפות?",
        "Short_Description": "<p>ניתן לצפות בכל מכשיר עם חיבור לאינטרנט.</p>",
        "Accordion": [
            {"Title": "טלוויזיות", "Text": TV_TABLE},
            {"Title": "סטרימרים", "Text": "<p>סטרימרים מבוססי Android TV נתמכים במלואם בשירות.</p>"},
        ],
    })
    page = extract_readable("https://example.test/help-center/22", html)

    assert page is not None
    assert page.source == "embedded"
    assert page.title == "באילו מכשירים ניתן לצפות?"
    assert page.lang == "he"
    # Every collapsed section is captured, with its heading above its own answer.
    assert "## טלוויזיות" in page.markdown
    assert "## סטרימרים" in page.markdown
    # The table exists only inside the payload, never in the DOM.
    assert "| LG | WEB OS | 2018 והלאה |" in page.markdown
    assert "Hisense" in page.markdown
    assert page.tables == 1


def test_navigation_is_not_part_of_the_document():
    """Left in, every page would start with the same menu and every page embedding
    would look alike, which is what ruins retrieval on content sites."""
    html = """<!doctype html><html><head><title>Install</title></head><body>
        <nav><a href="/a">Products</a><a href="/b">Support</a></nav>
        <header><h1>Acme</h1></header>
        <main><h1>Installing the lock</h1>
          <p>Fit the bracket against the frame and tighten both screws evenly.</p>
          <ul><li>Use the 4mm hex key</li><li>Do not overtighten</li></ul>
        </main>
        <footer><p>Accept all cookies</p></footer>
        <script>var tracking = 1;</script></body></html>"""
    page = extract_readable("https://example.test/install", html)

    assert page is not None and page.source == "dom"
    assert "Installing the lock" in page.markdown
    assert "- Use the 4mm hex key" in page.markdown
    for chrome in ("Products", "Support", "Acme", "Accept all cookies", "tracking"):
        assert chrome not in page.markdown


def test_structure_survives_as_markdown():
    markdown, _, tables = html_to_markdown(
        "<h2>Specs</h2><p>Rated for <strong>outdoor</strong> use.</p>"
        "<ol><li>First</li><li>Second</li></ol>"
        '<p><a href="/manual.pdf">Manual</a></p>'
        "<table><tr><th>Key</th><th>Value</th></tr><tr><td>IP</td><td>65</td></tr></table>",
        "https://example.test/p/1",
    )
    assert "## Specs" in markdown
    assert "**outdoor**" in markdown
    assert "1. First" in markdown and "2. Second" in markdown
    assert "[Manual](https://example.test/manual.pdf)" in markdown
    assert "| Key | Value |" in markdown and "| IP | 65 |" in markdown
    assert tables == 1


def test_images_are_referenced_with_their_description():
    html = """<html><body><main><h1>Wiring</h1>
        <p>Follow the wiring order shown below before applying power to the unit.</p>
        <img src="/img/diagram.png" alt="Wiring diagram">
        <img src="data:image/png;base64,AAAA" alt="inline">
        </main></body></html>"""
    # min_words lowered: this fixture is about image handling, not the length gate.
    page = extract_readable("https://example.test/docs/wiring", html, min_words=5)

    assert page is not None
    # Referenced, never downloaded, and inline data URIs are not references.
    assert page.images == [{"url": "https://example.test/img/diagram.png", "alt": "Wiring diagram"}]


def test_a_page_with_almost_no_text_is_not_a_document():
    html = "<html><body><nav><a href='/a'>One</a></nav><main><p>Back</p></main></body></html>"
    assert extract_readable("https://example.test/redirect", html) is None


def test_content_hash_tracks_the_text_not_the_markup():
    first = extract_readable("https://example.test/a", next_data_page({
        "Title": "Devices", "Accordion": [{"Title": "TVs", "Text": TV_TABLE}]}))
    same = extract_readable("https://example.test/a", next_data_page({
        "Title": "Devices", "Accordion": [{"Title": "TVs", "Text": TV_TABLE}]}))
    changed = extract_readable("https://example.test/a", next_data_page({
        "Title": "Devices", "Accordion": [{"Title": "TVs", "Text": TV_TABLE.replace("2020", "2021")}]}))

    assert first.content_hash == same.content_hash
    assert first.content_hash != changed.content_hash


def test_malformed_payload_falls_back_to_the_dom():
    html = """<!doctype html><html><body><main><h1>Fallback</h1>
        <p>This paragraph is long enough to count as a real document body.</p></main>
        <script id="__NEXT_DATA__" type="application/json">{not json</script>
        </body></html>"""
    page = extract_readable("https://example.test/fallback", html, min_words=5)

    assert page is not None and page.source == "dom"
    assert "Fallback" in page.markdown
