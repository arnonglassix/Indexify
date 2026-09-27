"""Pushing a company's published catalog and content into its Glassix knowledge base.

Each company keeps its own Glassix connection: workspace, API key and secret, the API
user, the snippet language, and which Glassix category each source goes to. After
every publish -- or on demand -- what search holds is written into Glassix as
snippets, one per product and one per content page. Items that did not change since
the last push are skipped, so a push after a small change sends only that change.

Glassix creates categories only in its own interface, so a push never creates one:
a source whose category is missing there is reported, and its items are not sent.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..core.config import settings
from .catalog_storage import _company_id, atomic_json
from .configuration_history import tracked

logger = logging.getLogger("holycow.glassix_kb")

WORKSPACE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
LANG_PATTERN = re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")
SECRET_FIELDS = ("api_key", "api_secret")
# The server-wide settings a company can copy from, without the values reaching a browser.
ENV_FIELDS = {"workspace": "GLASSIX_WORKSPACE", "api_key": "GLASSIX_API_KEY", "api_secret": "GLASSIX_API_SECRET",
              "user_name": "GLASSIX_USER_NAME", "lang": "GLASSIX_LANG", "category_map": "GLASSIX_CATEGORY_MAP"}
REQUIRED = (("workspace", "Workspace"), ("api_key", "API Key"), ("api_secret", "API Secret"), ("user_name", "User name"))
DEFAULTS: Dict[str, Any] = {"enabled": False, "workspace": "", "api_key": "", "api_secret": "", "user_name": "",
                            "lang": "he", "category_map": {}, "include_pages": True, "auto_push": False}
MAX_ERRORS = 20
# Glassix refuses a snippet with fewer words than this.
MIN_WORDS = 3
PROGRESS_EVERY = 10
# Glassix allows 60 requests per endpoint per minute; writes stay under it with room to spare.
WRITES_PER_MINUTE = 50
RATE_LIMIT_WAIT_SEC = 61
RATE_LIMIT_RETRIES = 3


class GlassixConfigError(ValueError):
    pass


def _folder(company_id: str) -> Path:
    return Path(settings.STATE_ROOT) / "glassix_kb" / _company_id(company_id)


def _read(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def parse_category_map(value: Any) -> Dict[str, str]:
    if value in (None, ""):
        return {}
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise GlassixConfigError("מיפוי הקטגוריות אינו JSON תקין")
    if not isinstance(value, dict):
        raise GlassixConfigError("מיפוי הקטגוריות צריך להיות מקור -> קטגוריה")
    return {str(key).strip(): str(name).strip() for key, name in value.items() if str(key).strip() and str(name).strip()}


def normalize_workspace(value: Any) -> str:
    """Accepts "acme", "acme.glassix.com" or a full address, and keeps the name."""
    text = re.sub(r"^https?://", "", str(value or "").strip().lower())
    return text.split(".glassix.com")[0].strip("/ ")


def missing_fields(config: Dict[str, Any]) -> List[str]:
    return [label for field, label in REQUIRED if not str(config.get(field) or "").strip()]


def validate(config: Dict[str, Any]) -> None:
    if config["workspace"] and not WORKSPACE_PATTERN.fullmatch(config["workspace"]):
        raise GlassixConfigError("ה-Workspace הוא החלק שלפני ‎.glassix.com, באותיות אנגליות, ספרות ומקף")
    if config["lang"] and not LANG_PATTERN.fullmatch(config["lang"]):
        raise GlassixConfigError("קוד השפה צריך להיות שתי אותיות, למשל he או en")
    if config["enabled"] and missing_fields(config):
        raise GlassixConfigError("כדי להפעיל את החיבור חסרים: " + ", ".join(missing_fields(config)))


def env_available() -> bool:
    return all(os.environ.get(ENV_FIELDS[field]) for field, _ in REQUIRED)


def _glassix_message(body: Any) -> str:
    try:
        data = json.loads(body or "")
    except (TypeError, ValueError):
        return str(body or "")[:200]
    if isinstance(data, dict):
        return str(data.get("message") or data.get("Message") or data.get("ErrorMessage") or body)[:200]
    return str(body)[:200]


def explain(exc: Exception) -> str:
    """An error in words an operator can act on."""
    from pipeline.glassix import GlassixApiError
    import requests

    if isinstance(exc, GlassixApiError):
        message = _glassix_message(exc.body)
        lowered = message.lower()
        if exc.status_code == 429:
            return "Glassix הגביל את קצב הבקשות (עד 60 בדקה) גם אחרי המתנה. הפריט יישלח שוב בדחיפה הבאה."
        if "not in this department" in lowered or "doesn't exist" in lowered:
            return ("משתמש ה-API לא קיים ב-Glassix או לא שייך למחלקה של המפתח. ב-User name צריך להיות "
                    f"מייל של משתמש קיים במחלקה. (Glassix: {message})")
        if "apikey" in lowered or "apisecret" in lowered:
            return f"API Key או API Secret שגויים. (Glassix: {message})"
        if exc.status_code in (401, 403):
            return f"Glassix דחה את פרטי הגישה ({exc.status_code}). בדקו API Key, API Secret ו-User name."
        if exc.status_code == 404:
            return "הכתובת לא נמצאה ב-Glassix (404). בדקו את שם ה-Workspace."
        return f"Glassix החזיר שגיאה {exc.status_code}: {message}"
    # requests raises its JSON decoding error as a RequestException too; it is not a
    # connection problem, so it must not be reported as one.
    if isinstance(exc, ValueError):
        return f"Glassix החזיר תשובה שלא ניתן לקרוא: {str(exc)[:150]}"
    if isinstance(exc, requests.RequestException):
        return "לא ניתן להתחבר ל-Glassix. בדקו את שם ה-Workspace ואת החיבור לרשת."
    return str(exc)[:300] or exc.__class__.__name__


_LINK = re.compile(r"!?\[([^\]]*)\]\(([^)\s]*)[^)]*\)")


def plain_text(markdown: str) -> str:
    """A crawled page's Markdown as the plain text a snippet should hold: links become
    their words, images and hidden e-mail links go, a line of navigation links (a
    breadcrumb) goes, and a heading repeated on the next line appears once."""
    lines: List[str] = []
    previous = ""
    for raw in str(markdown or "").splitlines():
        # "[[email protected]](...)" and the like: one bracket pair is enough.
        line = re.sub(r"\[\[([^\]]*)\]\]\(", r"[\1](", raw.rstrip())
        links = _LINK.findall(line)
        if links and not _LINK.sub("", line).strip(" |>-*·/") and len(" ".join(text for text, _ in links).split()) <= 3:
            continue
        line = _LINK.sub(lambda match: "" if match.group(0).startswith("!") or "email-protection" in match.group(2) else match.group(1), line)
        line = re.sub(r"^#{1,6}\s*", "", line).replace("**", "").replace("__", "")
        if line.strip() and line.strip() == previous:
            continue
        if line.strip():
            previous = line.strip()
        lines.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def snippet_payload(*, category_id: str, lang: str, title: str, text: str) -> Dict[str, Any]:
    """The body of Glassix's contents/create, as its reference documents it."""
    from pipeline.glassix import language_code

    return {"type": "SnippetContent", "title": title, "fullText": text, "languageCode": language_code(lang),
            "categoryId": category_id, "isAvailableToAiBot": True, "isAvailableToAgentSuggestions": True}


def published_documents(company_id: str, include_pages: bool) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """What search holds for the company: products, and content pages put back together
    from their sections. Built the way search_service.ingest_from_out builds it, so
    uploads and manual removals and edits are included."""
    from .catalog_quality import filter_ingestible
    from .catalog_storage import catalog_files
    from .content_documents import collect_page_rows, drop_repeated_sections
    from .curation_service import curate_products, load as load_curation, page_curator
    from .upload_service import load_upload_products, upload_page_files

    cid = _company_id(company_id)
    root = Path(settings.OUT_ROOT)
    products: List[Dict[str, Any]] = []
    for path in catalog_files(root, cid):
        vendor = path.parent.name
        if vendor.startswith("_"):
            continue
        try:
            with open(path, "r", encoding="utf-8") as handle:
                for line in handle:
                    try:
                        row = json.loads(line) if line.strip() else None
                    except ValueError:
                        continue
                    if isinstance(row, dict):
                        row["vendor"] = str(row.get("vendor") or vendor)
                        products.append(row)
        except OSError as exc:
            logger.warning("Could not read %s for the Glassix push: %s", path, exc)
    curation = load_curation(cid)
    products.extend(load_upload_products(cid))
    products = filter_ingestible(curate_products(curation, products), company_id=cid)

    pages: List[Dict[str, Any]] = []
    if include_pages:
        rows, _errors = collect_page_rows(root, cid, dedupe=False, extra_files=upload_page_files(cid),
                                          curate=page_curator(curation))
        rows, _dropped = drop_repeated_sections(rows)
        by_url: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            page = by_url.setdefault(str(row["url"]), {"vendor": str(row["vendor"]), "url": str(row["url"]),
                                                       "title": str(row.get("product_name") or row["url"]), "parts": []})
            page["parts"].append(str(row.get("description") or ""))
            for citation in row.get('citations', []):
                if citation.get('slide_number'):
                    page['parts'].append(f"שקופית: {citation['slide_number']} · " + ('הערות מרצה' if citation.get('content_part') == 'speaker_notes' else 'תוכן השקופית'))
                if citation.get('source_url', '').startswith(('https://', 'http://')):
                    page['parts'].append('מקור: ' + citation['source_url'])
                if citation.get('requires_auth'):
                    page['parts'].append('צפייה בשקופית זמינה למשתמשים מורשים ב־Indexify')
            from .media_service import safe_url
            page['parts'].extend('קישור מהשקופית: ' + safe_url(url) for url in (row.get('raw_data') or {}).get('links', []) if safe_url(url))
        pages = list(by_url.values())
        from .media_service import search_rows
        for row in search_rows(cid):
            references = []
            for citation in row.get('citations', []):
                if citation.get('source_url', '').startswith(('http://', 'https://')):
                    references.append('מקור: ' + citation['source_url'])
                if citation.get('link_url', '').startswith(('http://', 'https://')):
                    references.append('קישור מהמקור: ' + citation['link_url'])
                if not citation.get('requires_auth') and citation.get('url', '').startswith(('http://', 'https://')):
                    references.append('צפייה במדיה: ' + citation['url'])
                else:
                    references.append('המדיה זמינה למשתמשים מורשים ב־Indexify')
            pages.append({'vendor': row['vendor'], 'url': row['doc_id'], 'title': row['product_name'],
                          'parts': [row['description'], '\n'.join(dict.fromkeys(references))]})
    return products, pages


class GlassixKnowledgeBase:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running: set = set()
        self._again: set = set()
        # Tests replace this with a fake; normally pipeline.glassix.GlassixClient.
        self.client_factory: Optional[Callable[..., Any]] = None
        # Time, replaceable in tests, and when the next write to Glassix may go out.
        self.clock: Callable[[], float] = time.monotonic
        self.sleep: Callable[[float], None] = time.sleep
        self._next_write = 0.0

    # ----- settings -----

    def get_config(self, company_id: str) -> Dict[str, Any]:
        stored = _read(_folder(company_id) / "config.json")
        config = {**DEFAULTS, **stored}
        config["category_map"] = stored.get("category_map") if isinstance(stored.get("category_map"), dict) else {}
        return config

    def public_config(self, company_id: str) -> Dict[str, Any]:
        """The settings without the secrets, which never leave the server."""
        config = self.get_config(company_id)
        public = {key: value for key, value in config.items() if key not in SECRET_FIELDS}
        public.update(has_api_key=bool(config.get("api_key")), has_api_secret=bool(config.get("api_secret")))
        return public

    @tracked("glassix")
    def save_config(self, company_id: str, changes: Dict[str, Any], *, keep_secrets: bool = True) -> Dict[str, Any]:
        """A blank key or secret keeps the saved one (the browser never has it);
        a history restore passes keep_secrets=False to put back exactly what was."""
        merged = self.get_config(company_id)
        if changes.get("import_env"):
            for field, name in ENV_FIELDS.items():
                if os.environ.get(name):
                    merged[field] = parse_category_map(os.environ[name]) if field == "category_map" else os.environ[name].strip()
        for field in ("enabled", "include_pages", "auto_push"):
            if changes.get(field) is not None:
                merged[field] = bool(changes[field])
        for field in ("workspace", "user_name", "lang"):
            if changes.get(field) is not None:
                merged[field] = str(changes[field]).strip()
        for field in SECRET_FIELDS:
            value = str(changes.get(field) or "").strip()
            if value or (not keep_secrets and field in changes):
                merged[field] = value
        if "category_map" in changes:
            merged["category_map"] = parse_category_map(changes["category_map"])
        merged["workspace"] = normalize_workspace(merged["workspace"])
        validate(merged)
        merged["updated_at"] = int(time.time())
        atomic_json(_folder(company_id) / "config.json", {key: merged[key] for key in [*DEFAULTS, "updated_at"]})
        return merged

    # ----- Glassix calls -----

    def _client(self, config: Dict[str, Any]) -> Any:
        from pipeline.glassix import GlassixClient

        factory = self.client_factory or GlassixClient
        return factory(config["workspace"], config["api_key"], config["api_secret"], config["user_name"])

    def test_connection(self, company_id: str, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Signs in and lists the workspace's categories, with the saved settings or with
        values typed but not saved yet. Nothing is written to Glassix."""
        config = self.get_config(company_id)
        for field in ("workspace", "user_name", *SECRET_FIELDS):
            value = str((overrides or {}).get(field) or "").strip()
            if value:
                config[field] = value
        config["workspace"] = normalize_workspace(config["workspace"])
        if missing_fields(config):
            return {"ok": False, "error": "חסרים: " + ", ".join(missing_fields(config))}
        if not WORKSPACE_PATTERN.fullmatch(config["workspace"]):
            return {"ok": False, "error": "שם ה-Workspace אינו תקין"}
        tested = {"workspace": config["workspace"], "user_name": config["user_name"]}
        try:
            client = self._client(config)
            client.get_token()
            names = {str(item.get("name") or "").strip() for item in client.list_categories(force_refresh=True)}
        except Exception as exc:
            return {"ok": False, "error": explain(exc), **tested}
        return {"ok": True, "categories": sorted(name for name in names if name), **tested}

    def _pace(self) -> None:
        """Spaces writes to Glassix evenly, so a large push stays under its per-minute limit."""
        now = self.clock()
        if self._next_write > now:
            self.sleep(self._next_write - now)
            now = self.clock()
        self._next_write = max(now, self._next_write) + 60.0 / WRITES_PER_MINUTE

    def _send(self, client: Any, state: Dict[str, Any], key: str, payload: Dict[str, Any], checksum: str,
              status: Dict[str, Any], company_id: str) -> str:
        """Creates or updates one snippet; created, updated or skipped. When Glassix says
        the minute's requests are used up, waits for the next minute and tries again."""
        from pipeline.glassix import RateLimitedGlassixError, _upsert_content

        ids, sums = state["fingerprint_to_id"], state["fingerprint_to_checksum"]
        if ids.get(key) and sums.get(key) == checksum:
            return "skipped"  # nothing is sent, so nothing counts against the limit
        for attempt in range(RATE_LIMIT_RETRIES + 1):
            self._pace()
            try:
                return _upsert_content(client, ids, sums, key, payload, checksum)
            except RateLimitedGlassixError:
                if attempt == RATE_LIMIT_RETRIES:
                    raise
                status.update(stage="rate_limited", wait_until=int(time.time()) + RATE_LIMIT_WAIT_SEC)
                self._write_status(company_id, status)
                self.sleep(RATE_LIMIT_WAIT_SEC)
                status["stage"] = "pushing"
                status.pop("wait_until", None)
                self._write_status(company_id, status)
        raise AssertionError("unreachable")

    def status(self, company_id: str) -> Dict[str, Any]:
        return _read(_folder(company_id) / "status.json") or {"state": "idle"}

    def _write_status(self, company_id: str, status: Dict[str, Any]) -> None:
        atomic_json(_folder(company_id) / "status.json", status)

    def dismiss_status(self, company_id: str) -> Dict[str, Any]:
        """Hide the last completed result without erasing its diagnostic details."""
        cid = _company_id(company_id)
        with self._lock:
            status = self.status(cid)
            if cid in self._running or status.get("state") == "running":
                raise GlassixConfigError("לא ניתן להסיר הודעה בזמן דחיפה פעילה")
            if status.get("state") != "idle" and not status.get("dismissed_at"):
                status["dismissed_at"] = int(time.time())
                self._write_status(cid, status)
            return status

    def push(self, company_id: str) -> Dict[str, Any]:
        """Writes what search holds into Glassix, recording its progress as it goes, and
        returns what happened."""
        from pipeline.glassix import build_snippet, chunk_text, content_checksum, fingerprint, pick_category_id
        from pipeline.storage import load_sync_state, save_sync_state

        config = self.get_config(company_id)
        if not config["enabled"]:
            raise GlassixConfigError("החיבור ל-Glassix Knowledge Base כבוי")
        validate(config)
        status: Dict[str, Any] = {"state": "running", "stage": "connecting", "started_at": int(time.time()),
                                  "total": 0, "done": 0, "created": 0, "updated": 0, "skipped": 0, "failed": 0,
                                  "too_short": 0, "products": 0, "pages": 0, "missing_categories": [], "errors": [],
                                  "per_minute": WRITES_PER_MINUTE}
        self._write_status(company_id, status)
        state_path = str(_folder(company_id) / "sync_state.json")
        state = load_sync_state(state_path)
        try:
            client = self._client(config)
            categories = client.list_categories(force_refresh=True)

            status["stage"] = "collecting"
            self._write_status(company_id, status)
            products, pages = published_documents(company_id, bool(config["include_pages"]))
            lang = config["lang"] or "he"
            mapping = {key.lower(): name for key, name in config["category_map"].items()}
            category_ids: Dict[str, Optional[str]] = {}

            def category_for(vendor: str) -> Optional[str]:
                if vendor not in category_ids:
                    name = mapping.get(vendor.lower()) or vendor
                    category_ids[vendor] = pick_category_id(categories, name)
                    if not category_ids[vendor] and name not in status["missing_categories"]:
                        status["missing_categories"].append(name)
                return category_ids[vendor]

            documents: List[Tuple[str, str, str, str]] = []
            # A snippet is titled by what it is, not by its source: the category already
            # names the source, and Glassix lists snippets by the start of their title, so
            # titles that all began with the source name showed as a single row.
            for product in products:
                title, text = build_snippet(product["vendor"], product, lang)
                name = str(product.get("product_name") or product.get("title") or "").strip() or title
                documents.append((product["vendor"], fingerprint(product["vendor"], str(product.get("url") or product.get("doc_id") or "")), name, text))
            media_bases = set()
            for page in pages:
                body = plain_text("\n\n".join(page["parts"]))
                heading = page["title"].strip()
                text = "\n\n".join(part for part in [
                    body if body.startswith(heading) else f"{heading}\n\n{body}".strip(),
                    '' if page['url'].startswith(('media:', 'presentation:')) else f"קישור: {page['url']}"] if part)
                base = fingerprint("page", page["vendor"], page["url"])
                if page['url'].startswith(('media:', 'presentation:')):
                    media_bases.add(base)
                documents.append((page["vendor"], base, heading or page["url"], text))
            # Every snippet to send, known up front so progress can be shown as a share.
            work: List[Tuple[str, str, str, str]] = []
            current_media = set()
            previous_media = state.setdefault('media_payloads', {})
            for vendor, base, title, text in documents:
                chunks = chunk_text(text)
                for part, chunk in enumerate(chunks, 1):
                    key = base if len(chunks) == 1 else fingerprint(base, str(part - 1))
                    if base in media_bases:
                        current_media.add(key)
                    work.append((vendor, key, title if len(chunks) == 1 else f"{title} ({part}/{len(chunks)})", chunk))

            status.update(stage="pushing", total=len(work), products=len(products), pages=len(pages))
            self._write_status(company_id, status)
            for position, (vendor, key, title, text) in enumerate(work, 1):
                category_id = category_for(vendor)
                if not category_id:
                    status["failed"] += 1
                elif len(text.split()) < MIN_WORDS:
                    status["too_short"] += 1
                else:
                    payload = snippet_payload(category_id=category_id, lang=lang, title=title, text=text)
                    checksum = content_checksum(payload["title"], payload["fullText"], payload["categoryId"], payload["languageCode"])
                    try:
                        status[self._send(client, state, key, payload, checksum, status, company_id)] += 1
                        if key in current_media:
                            previous_media[key] = {field: payload[field] for field in ('type', 'title', 'languageCode', 'categoryId')}
                    except Exception as exc:
                        status["failed"] += 1
                        if len(status["errors"]) < MAX_ERRORS:
                            status["errors"].append(f"{title}: {explain(exc)}")
                status["done"] = position
                if position % PROGRESS_EVERY == 0:
                    save_sync_state(state_path, state)
                    self._write_status(company_id, status)
            # Only media snippets owned by this feature are retired. Existing catalog
            # synchronization and the operator's independently authored snippets are untouched.
            for key in set(previous_media) - current_media:
                payload = {**previous_media[key], 'fullText': 'מקור מדיה זה אינו זמין עוד.',
                           'isAvailableToAiBot': False, 'isAvailableToAgentSuggestions': False}
                try:
                    import hashlib
                    checksum = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
                    self._send(client, state, key, payload, checksum, status, company_id)
                    del previous_media[key]
                except Exception as exc:
                    status['failed'] += 1
                    if len(status['errors']) < MAX_ERRORS:
                        status['errors'].append(explain(exc))
            status["state"] = "done_with_errors" if status["failed"] else "done"
        except Exception as exc:
            status.update(state="failed", error=explain(exc))
        finally:
            save_sync_state(state_path, state)
        status.pop("stage", None)
        status["finished_at"] = int(time.time())
        self._write_status(company_id, status)
        return status

    # ----- in the background -----

    def start_push(self, company_id: str) -> bool:
        """Pushes in a background thread. A push asked for while one runs is done once
        more right after it, so the last publish is always what Glassix ends up with."""
        cid = _company_id(company_id)
        with self._lock:
            if cid in self._running:
                self._again.add(cid)
                return False
            self._running.add(cid)
        # Recorded before the thread starts, so the screen shows the push at once.
        self._write_status(cid, {"state": "running", "stage": "queued", "started_at": int(time.time()), "total": 0, "done": 0})
        threading.Thread(target=self._run, args=(cid,), name=f"glassix-push-{cid}", daemon=True).start()
        return True

    def _run(self, cid: str) -> None:
        from .automation_service import automation_service

        while True:
            try:
                result = self.push(cid)
                event = "glassix_push_failed" if result["state"] == "failed" else "glassix_pushed"
                automation_service.append_job(cid, {"event": event, **{key: result.get(key) for key in (
                    "created", "updated", "skipped", "failed", "error") if result.get(key) is not None}})
            except GlassixConfigError as exc:
                self._write_status(cid, {"state": "failed", "error": str(exc), "finished_at": int(time.time())})
            except Exception as exc:
                logger.exception("Glassix push failed for %s", cid)
                self._write_status(cid, {"state": "failed", "error": explain(exc), "finished_at": int(time.time())})
            with self._lock:
                if cid in self._again:
                    self._again.discard(cid)
                    continue
                self._running.discard(cid)
                return

    def push_after_publish(self, company_id: str) -> None:
        try:
            config = self.get_config(company_id)
        except ValueError:
            return
        if config.get("enabled") and config.get("auto_push") and not missing_fields(config):
            self.start_push(company_id)


glassix_kb = GlassixKnowledgeBase()
