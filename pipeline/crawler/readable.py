"""Readable page extraction: a content page rendered down to Markdown.

This is the content-source counterpart to `parse.parse_product_page`. Where that
pulls a product record out of a page, this keeps the page itself: its heading
structure, lists, tables and links, as Markdown a language model can quote from.

Three sources are tried in order, because a modern content site often does not put
its text in the served DOM at all:

1. An embedded server-side payload. Next.js ships the article as JSON in a
   `__NEXT_DATA__` script and hydrates it in the browser; the served DOM can be
   almost empty. When that payload is present it is the most faithful source,
   already separated into fields, with no navigation mixed in.
2. The DOM, after stripping navigation, header, footer, scripts and forms.
3. Nothing -- the caller decides whether to re-fetch with a browser.

Stripping navigation is not cosmetic. Left in, every page begins with the same
menu, every page embedding looks alike, and retrieval quality collapses.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional

from bs4 import BeautifulSoup, NavigableString, Tag

from .parse import _looks_like_noise_line, _normalize_space
from .utils import join_url

# Containers that never hold article text.
CHROME_TAGS = ("script", "style", "noscript", "template", "svg", "nav", "header",
               "footer", "form", "aside", "iframe")

# Tags that imply a block boundary when deciding whether to recurse.
_BLOCK_TAGS = {"p", "div", "section", "article", "main", "ul", "ol", "li", "table",
               "tr", "blockquote", "figure", "pre", "br", "h1", "h2", "h3", "h4", "h5", "h6"}

_HEADING_RE = re.compile(r"h([1-6])$")
_HEBREW_RE = re.compile(r"[֐-׿]")


@dataclass
class ReadablePage:
    url: str
    title: str
    markdown: str
    word_count: int
    lang: str
    images: List[Dict[str, str]] = field(default_factory=list)
    tables: int = 0
    source: str = ""
    media: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def content_hash(self) -> str:
        """Identifies the extracted text so an unchanged page can skip re-embedding."""
        return hashlib.sha256(self.markdown.encode("utf-8")).hexdigest()

    def to_row(self) -> Dict[str, Any]:
        return {
            "doc_id": self.url,
            "url": self.url,
            "title": self.title,
            "markdown": self.markdown,
            "word_count": self.word_count,
            "lang": self.lang,
            "images": self.images,
            "tables": self.tables,
            "content_hash": self.content_hash,
            "source": self.source,
            "media": self.media,
        }


# ── Inline rendering ──────────────────────────────────────────────────────────

def _inline(node: Any, base_url: str = "") -> str:
    if isinstance(node, NavigableString):
        return _collapse(str(node))
    if not isinstance(node, Tag):
        return ""
    name = node.name.lower()
    if name in CHROME_TAGS:
        return ""
    if name == "br":
        return " "
    if name == "img":
        return ""
    inner = "".join(_inline(child, base_url) for child in node.children)
    stripped = inner.strip()
    if not stripped:
        return ""
    if name in {"strong", "b"}:
        return f"**{stripped}**"
    if name in {"em", "i"}:
        return f"*{stripped}*"
    if name in {"code", "kbd", "samp"}:
        return f"`{stripped}`"
    if name == "a":
        href = str(node.get("href") or "").strip()
        if href and not href.startswith("javascript:"):
            return f"[{stripped}]({join_url(base_url, href) if base_url else href})"
        return stripped
    return inner


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _table_markdown(table: Tag, base_url: str) -> str:
    rows: List[List[str]] = []
    for tr in table.find_all("tr"):
        cells = [_inline(cell, base_url).strip().replace("|", r"\|")
                 for cell in tr.find_all(["th", "td"])]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    head, body = rows[0], rows[1:]
    lines = ["| " + " | ".join(head) + " |",
             "| " + " | ".join(["---"] * width) + " |"]
    lines += ["| " + " | ".join(row) + " |" for row in body]
    return "\n".join(lines)


def _list_markdown(node: Tag, base_url: str, ordered: bool) -> str:
    items = []
    for position, item in enumerate(node.find_all("li", recursive=False), 1):
        text = _inline(item, base_url).strip()
        if text:
            items.append(f"{position}. {text}" if ordered else f"- {text}")
    return "\n".join(items)


def _blocks(node: Any, base_url: str, images: List[Dict[str, str]],
            counters: Dict[str, int]) -> Iterator[str]:
    """Emits Markdown blocks in document order."""
    for child in getattr(node, "children", []):
        if isinstance(child, NavigableString):
            text = _collapse(str(child)).strip()
            if text:
                yield text
            continue
        if not isinstance(child, Tag):
            continue
        name = child.name.lower()
        if name in CHROME_TAGS:
            continue
        if name == "img":
            _collect_image(child, base_url, images)
            continue
        for descendant in child.find_all("img"):
            _collect_image(descendant, base_url, images)
        if name == "table":
            markdown = _table_markdown(child, base_url)
            if markdown:
                counters["tables"] += 1
                yield markdown
            continue
        heading = _HEADING_RE.fullmatch(name)
        if heading:
            text = _inline(child, base_url).strip()
            if text:
                yield "#" * int(heading.group(1)) + " " + text
            continue
        if name in {"ul", "ol"}:
            markdown = _list_markdown(child, base_url, name == "ol")
            if markdown:
                yield markdown
            continue
        if name == "pre":
            text = child.get_text("\n").strip()
            if text:
                yield f"```\n{text}\n```"
            continue
        if name == "blockquote":
            text = _inline(child, base_url).strip()
            if text:
                yield "\n".join(f"> {line}" for line in text.splitlines())
            continue
        if name == "p":
            text = _inline(child, base_url).strip()
            if text:
                yield text
            continue
        if any(isinstance(g, Tag) and g.name.lower() in _BLOCK_TAGS for g in child.children):
            yield from _blocks(child, base_url, images, counters)
        else:
            text = _inline(child, base_url).strip()
            if text:
                yield text


def _collect_image(tag: Tag, base_url: str, images: List[Dict[str, str]]) -> None:
    """Images are referenced, never downloaded: the URL and its description are what
    a model needs to point a reader at a diagram."""
    src = str(tag.get("src") or tag.get("data-src") or "").strip()
    if not src or src.startswith("data:"):
        return
    url = join_url(base_url, src) if base_url else src
    if any(existing["url"] == url for existing in images):
        return
    images.append({"url": url, "alt": _normalize_space(tag.get("alt") or tag.get("title") or "")})


def html_to_markdown(html: str, base_url: str = "") -> tuple[str, List[Dict[str, str]], int]:
    soup = BeautifulSoup(html or "", "html.parser")
    images: List[Dict[str, str]] = []
    counters = {"tables": 0}
    parts: List[str] = []
    seen: set = set()
    for block in _blocks(soup, base_url, images, counters):
        block = block.strip()
        if not block or block in seen:
            continue
        # Single-line boilerplate ("accept all cookies") adds nothing to a document
        # and pollutes its embedding; multi-line blocks are real content.
        if "\n" not in block and len(block) < 120 and _looks_like_noise_line(block):
            continue
        seen.add(block)
        parts.append(block)
    return "\n\n".join(parts), images, counters["tables"]


# ── Embedded server-side payloads ─────────────────────────────────────────────

def embedded_payload(soup: BeautifulSoup) -> Optional[Dict[str, Any]]:
    tag = soup.find("script", id="__NEXT_DATA__")
    if tag and tag.string:
        try:
            data = json.loads(tag.string)
        except ValueError:
            return None
        return data if isinstance(data, dict) else None
    return None


# Field names content platforms use for an article's own body, in priority order.
_BODY_KEYS = ("Body", "body", "Content", "content", "Text", "text",
              "Short_Description", "description")
_TITLE_KEYS = ("Title", "title", "Heading", "name")
_SECTION_KEYS = ("Accordion", "accordion", "Sections", "sections", "faq", "FAQ", "items")


def _article_attributes(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Finds the object holding the article. Strapi-backed sites nest it under
    props.pageProps.<name>.attributes, so search rather than hard-code a path."""
    page_props = payload.get("props", {})
    if isinstance(page_props, dict):
        page_props = page_props.get("pageProps", {})
    if not isinstance(page_props, dict):
        return None
    candidates: List[Dict[str, Any]] = []
    for value in page_props.values():
        if isinstance(value, dict):
            attributes = value.get("attributes")
            if isinstance(attributes, dict):
                candidates.append(attributes)
            elif any(key in value for key in _TITLE_KEYS) and any(key in value for key in _BODY_KEYS + _SECTION_KEYS):
                candidates.append(value)
    if not candidates:
        return None
    # The article is the candidate carrying the most body-ish content.
    return max(candidates, key=_payload_weight)


def _payload_weight(attributes: Dict[str, Any]) -> int:
    weight = 0
    for key in _BODY_KEYS:
        value = attributes.get(key)
        if isinstance(value, str):
            weight += len(value)
    for key in _SECTION_KEYS:
        sections = attributes.get(key)
        if isinstance(sections, list):
            for section in sections:
                if isinstance(section, dict):
                    for inner in _BODY_KEYS:
                        value = section.get(inner)
                        if isinstance(value, str):
                            weight += len(value)
    return weight


def _first_string(source: Dict[str, Any], keys) -> str:
    for key in keys:
        value = source.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _from_payload(url: str, payload: Dict[str, Any]) -> Optional[tuple]:
    attributes = _article_attributes(payload)
    if not attributes:
        return None
    title = _normalize_space(_first_string(attributes, _TITLE_KEYS))
    sections: List[str] = []
    images: List[Dict[str, str]] = []
    tables = 0

    for key in ("Short_Description", "description", "Body", "body", "Content", "content"):
        raw = attributes.get(key)
        if isinstance(raw, str) and raw.strip():
            markdown, found, count = html_to_markdown(raw, url)
            if markdown:
                sections.append(markdown)
                images.extend(image for image in found if image not in images)
                tables += count

    for key in _SECTION_KEYS:
        entries = attributes.get(key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            heading = _normalize_space(_first_string(entry, _TITLE_KEYS))
            raw = _first_string(entry, _BODY_KEYS)
            markdown, found, count = html_to_markdown(raw, url) if raw else ("", [], 0)
            if not heading and not markdown:
                continue
            # A collapsed section is still part of the document; its heading is what
            # a reader searches for ("streamers"), so keep it above its own answer.
            block = f"## {heading}" if heading else ""
            sections.append(f"{block}\n\n{markdown}".strip() if markdown else block)
            images.extend(image for image in found if image not in images)
            tables += count

    body = "\n\n".join(section for section in sections if section.strip()).strip()
    if not body:
        return None
    return title, body, images, tables


# ── DOM ───────────────────────────────────────────────────────────────────────

def _from_dom(url: str, soup: BeautifulSoup) -> tuple:
    working = BeautifulSoup(str(soup), "html.parser")
    for tag in working(list(CHROME_TAGS)):
        tag.decompose()
    root = working.find("article") or working.find("main") or working.body or working
    markdown, images, tables = html_to_markdown(str(root), url)
    heading = root.find(_HEADING_RE) if isinstance(root, Tag) else None
    title = _normalize_space(heading.get_text(" ")) if heading else ""
    return title, markdown, images, tables


def _document_title(soup: BeautifulSoup) -> str:
    if soup.title and soup.title.string:
        return _normalize_space(soup.title.string)
    meta = soup.find("meta", property="og:title")
    if meta and meta.get("content"):
        return _normalize_space(meta["content"])
    return ""


def extract_readable(url: str, html: str, *, min_words: int = 25, include_media: bool = False) -> Optional[ReadablePage]:
    """Returns the page as Markdown, or None when it carries too little text to be a
    document -- a pure navigation or redirect page. `min_words` is what separates a
    thin page from a real one; the caller counts what it skipped."""
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    document_title = _document_title(soup)
    from .media import discover_media
    media = discover_media(html, url) if include_media else []

    title, markdown, images, tables, source = "", "", [], 0, ""
    payload = embedded_payload(soup)
    if payload:
        extracted = _from_payload(url, payload)
        if extracted:
            title, markdown, images, tables = extracted
            source = "embedded"
    if not markdown:
        title, markdown, images, tables = _from_dom(url, soup)
        source = "dom"

    markdown = markdown.strip()
    if not markdown and media:
        markdown = document_title or 'מדיה'
    if not markdown:
        return None
    words = len(markdown.split())
    if words < min_words and not media:
        return None
    return ReadablePage(
        url=url,
        title=title or document_title,
        markdown=markdown,
        word_count=words,
        lang="he" if _HEBREW_RE.search(markdown) else "en",
        images=images,
        tables=tables,
        source=source,
        media=media,
    )
