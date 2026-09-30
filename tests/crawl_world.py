"""A pretend web for the crawl engine, and a way to record everything a crawl did.

`tests/test_crawl_golden.py` runs `crawl_site` against a World and compares what came out (the
files, the result, the requests made in order, the events) with a snapshot stored in
`tests/golden/crawl/`. The snapshots were made by the engine as it was before it was taken apart, so
a change to the engine that changes any of them changes what a crawl does.

Nothing here touches the network: every function the engine reaches out through is replaced.
"""

import json
import os
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional

FROZEN_NOW = 1_780_000_000.0
GOLDEN = Path(__file__).resolve().parent / "golden" / "crawl"


class Reply:
    """What the fake site answers with."""

    def __init__(self, url: str, text: str = "", status: int = 200, content_type: str = "text/html",
                 headers: Optional[Dict[str, str]] = None):
        self.url = url
        self.text = text
        self.status_code = status
        self.headers = {"Content-Type": content_type, **(headers or {})}
        self.content = text.encode("utf-8")


class FakeBrowser:
    """Stands in for the Playwright session: renders the page the world says it renders."""

    def __init__(self, world: "World"):
        self.world = world

    def __enter__(self):
        self.world.calls.append(["browser_open"])
        return self

    def __exit__(self, *exc):
        return False

    def fetch_html(self, url: str) -> str:
        self.world.calls.append(["render", url])
        rendered = self.world.rendered.get(url)
        if rendered is None:
            raise RuntimeError("browser could not render " + url)
        return rendered


class World:
    def __init__(self):
        # url -> a Reply, or a list of Replies given one by one (the last one repeats), or an Exception to raise
        self.pages: Dict[str, Any] = {}
        self.rendered: Dict[str, str] = {}
        self.calls: List[List[Any]] = []
        self.events: List[List[Any]] = []
        self.robots_blocked: set = set()
        self.sitemap: List[str] = []
        self.zendesk_links: Dict[str, List[str]] = {}
        self.articles: List[Dict[str, Any]] = []
        self.articles_limited = False
        self.downloads_fail: set = set()
        self.pdf_sections: Dict[str, int] = {}
        self.pdf_errors: set = set()
        self.document_media_rows: Dict[str, List[Dict[str, Any]]] = {}
        self.document_media_errors: set = set()
        self.presentation_fails = False
        self.articles_fail = False
        self.zendesk_errors: set = set()
        self.zendesk_later: set = set()          # links only from the second ask about a url (after it was fetched)
        self.zendesk_errors_later: set = set()   # fails only from the second ask
        self.asked: Dict[str, int] = {}
        self.sitemap_fails = False
        self.browser_fails = False
        self.healed: List[Any] = []
        self.on_sleep: Optional[Callable[[float], None]] = None
        self.on_polite: Optional[Callable[[], None]] = None
        self.clock = 1000.0   # the throttle's own time, moved only by the throttle's own waiting

    # -- the engine's connections to the outside ------------------------------------------------

    def fetch(self, session, url, headers=None):
        self.calls.append(["fetch", url, sorted(headers) if headers else []])
        reply = self.pages.get(url, Reply(url, "<html></html>"))
        if isinstance(reply, list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            reply = reply(headers or {})
        return reply

    def download_file(self, session, url, folder):
        self.calls.append(["download", url])
        if url in self.downloads_fail:
            return None
        os.makedirs(folder, exist_ok=True)
        name = url.rsplit("/", 1)[-1].split("?")[0] or "file"
        path = os.path.join(folder, name)
        Path(path).write_bytes(b"%PDF-1.4 fixture " + url.encode())
        return path

    def pdf_document_pages(self, url, saved_path, min_words=25):
        from pipeline.crawler.readable import ReadablePage
        self.calls.append(["pdf_pages", url])
        if url in self.pdf_errors:
            raise RuntimeError("unreadable pdf")
        pages = self.pdf_sections.get(url, 0)
        return [ReadablePage(url=f"{url}#page={n}", title=f"Section {n} of {Path(saved_path).stem}",
                             markdown=f"Text of section {n} of the document " * 6, word_count=42 + n, lang="en", source="pdf")
                for n in range(1, pages + 1)]

    def document_media(self, path, url):
        self.calls.append(["document_media", url])
        if url in self.document_media_errors:
            raise RuntimeError("no media")
        return [dict(row) for row in self.document_media_rows.get(url, [])]

    def presentation_fetch(self, url, folder):
        self.calls.append(["presentation", url])
        if self.presentation_fails:
            raise RuntimeError("export blocked")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "deck.pptx")
        Path(path).write_bytes(b"PK deck")
        return path

    def discover_urls(self, session, start_urls, hosts, **kwargs):
        self.calls.append(["sitemap", list(start_urls)])
        if self.sitemap_fails:
            raise RuntimeError("sitemap unreadable")
        return list(self.sitemap)

    def zendesk_api(self, session, url, hosts):
        self.calls.append(["zendesk_api", url])
        self.asked[url] = self.asked.get(url, 0) + 1
        if url in self.zendesk_errors or (url in self.zendesk_errors_later and self.asked[url] >= 2):
            raise RuntimeError("api down")
        if url in self.zendesk_later and self.asked[url] < 2:
            return []
        return list(self.zendesk_links.get(url, []))

    def list_articles(self, session, start_url, hosts, max_pages):
        self.calls.append(["zendesk_articles", start_url])
        if self.articles_fail:
            raise RuntimeError("articles unavailable")
        return list(self.articles), self.articles_limited

    def auto_heal(self, cfg, seen, html_dir):
        self.healed.append([cfg.name, len(seen)])

    def log_event(self, run_id, event, **fields):
        fields.pop("elapsed_sec", None)
        self.events.append([event, json.loads(json.dumps(fields, default=str, sort_keys=True))])

    def sleep(self, seconds):
        self.calls.append(["sleep", seconds])
        if self.on_sleep:
            self.on_sleep(seconds)

    def throttle_sleep(self, seconds):
        self.calls.append(["throttle_sleep", round(seconds, 3)])
        self.clock += seconds

    def sleep_polite(self, cfg):
        self.calls.append(["sleep_polite"])
        if self.on_polite:
            self.on_polite()

    # -- wiring -----------------------------------------------------------------------------------

    def install(self, monkeypatch, *, playwright: bool = False):
        engine = "pipeline.crawler.engine."
        frozen = SimpleNamespace(time=lambda: FROZEN_NOW, sleep=self.sleep)
        monkeypatch.setattr(engine + "time", frozen)
        monkeypatch.setattr("pipeline.crawler.page_cache.time", frozen, raising=False)
        monkeypatch.setattr(engine + "fetch", self.fetch)
        monkeypatch.setattr(engine + "download_file", self.download_file)
        monkeypatch.setattr(engine + "pdf_document_pages", self.pdf_document_pages)
        monkeypatch.setattr(engine + "discover_urls", self.discover_urls)
        monkeypatch.setattr(engine + "discover_links_via_zendesk_api", self.zendesk_api)
        monkeypatch.setattr(engine + "list_help_center_articles", self.list_articles)
        monkeypatch.setattr(engine + "_auto_heal_vendor_if_needed", self.auto_heal)
        monkeypatch.setattr(engine + "log_event", self.log_event)
        monkeypatch.setattr(engine + "sleep_polite", self.sleep_polite)
        monkeypatch.setattr(engine + "RobotsCache.allowed", lambda robots, session, url: url not in self.robots_blocked)
        monkeypatch.setattr(engine + "PLAYWRIGHT_AVAILABLE", playwright)
        def open_browser():
            if self.browser_fails:
                raise RuntimeError("browser did not start")
            return FakeBrowser(self)

        monkeypatch.setattr(engine + "PlaywrightSession", open_browser)
        monkeypatch.setattr("pipeline.crawler.media.document_media", self.document_media)
        monkeypatch.setattr("pipeline.crawler.presentations.fetch", self.presentation_fetch)
        monkeypatch.setattr("pipeline.crawler.presentations.document_title", lambda path, default: f"Deck ({default})")
        monkeypatch.setattr("pipeline.crawler.politeness.time", SimpleNamespace(monotonic=lambda: self.clock, time=lambda: FROZEN_NOW, sleep=self.throttle_sleep))


def _rows(path: Path) -> Optional[List[Any]]:
    if not path.exists():
        return None
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def record(world: World, result: Any, out_root: Path, vendor: str) -> Dict[str, Any]:
    """Everything a crawl left behind and did, as plain data."""
    site = out_root / vendor
    files: Dict[str, Any] = {}
    for name in ("products.jsonl", "catalog_entries.jsonl", "pages.jsonl", "media.jsonl", "presentations.jsonl"):
        files[name] = _rows(site / name)
    for name in ("catalog_links.txt", "download_links.txt"):
        path = site / name
        files[name] = path.read_text(encoding="utf-8").splitlines() if path.exists() else None
    for name in ("checkpoint.json", "report.json"):
        path = site / name
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            data.pop("updated_at", None)
            data.pop("elapsed_sec", None)
            files[name] = data
        else:
            files[name] = None
    tree = sorted(str(path.relative_to(site)).replace("\\", "/") for path in site.rglob("*") if path.is_file())
    outcome = asdict(result)
    outcome.pop("elapsed_sec", None)
    outcome["checkpoint_path"] = str(Path(outcome["checkpoint_path"]).relative_to(out_root)).replace("\\", "/")
    text = json.dumps({
        "result": outcome, "files": files, "tree": tree,
        "calls": world.calls, "events": world.events, "healed": world.healed,
    }, sort_keys=True, default=str)
    # The folder of this run is not part of what the crawl did.
    for spelling in (str(out_root), str(out_root).replace("\\", "/")):
        text = text.replace(json.dumps(spelling)[1:-1], "<out>")
    return json.loads(text)


def compare(name: str, actual: Dict[str, Any]) -> None:
    """The recorded crawl equals the stored snapshot. With UPDATE_GOLDEN=1 the snapshot is (re)written."""
    path = GOLDEN / f"{name}.json"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(actual, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        return
    expected = json.loads(path.read_text(encoding="utf-8"))
    assert actual == expected, _difference(expected, actual)


def _difference(expected: Any, actual: Any, where: str = "") -> str:
    """The first place two snapshots differ, so a failure says what changed."""
    if type(expected) is not type(actual):
        return f"{where or '/'}: {expected!r} became {actual!r}"
    if isinstance(expected, dict):
        for key in sorted(set(expected) | set(actual)):
            if key not in expected:
                return f"{where}/{key}: appeared: {actual[key]!r}"[:600]
            if key not in actual:
                return f"{where}/{key}: disappeared: {expected[key]!r}"[:600]
            if expected[key] != actual[key]:
                return _difference(expected[key], actual[key], f"{where}/{key}")
    if isinstance(expected, list):
        for index, (left, right) in enumerate(zip(expected, actual)):
            if left != right:
                return _difference(left, right, f"{where}[{index}]")
        return f"{where}: length {len(expected)} became {len(actual)}: {expected[len(actual):]!r} / {actual[len(expected):]!r}"[:600]
    return f"{where}: {expected!r} became {actual!r}"[:600]
