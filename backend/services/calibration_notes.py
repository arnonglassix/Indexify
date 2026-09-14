"""Calibration from what the operator says a crawl missed.

The operator writes, in their own words, what they did not get: "I asked how much a
subscription costs and got nothing", "the channel pages are missing", "the pages come
back empty". This turns the note into a change to the index, saves it immediately,
and keeps the note on the index so the next crawl can be checked against it.

A note is understood in the same order as a search query:
1. the company's own learned notes -- a note close to one that was already solved is
   handled the way that one was, with no online call;
2. fixed rules for the common phrasings;
3. Gemini as a teacher, under the same per-company budget and backoff as search.
A solution is only learned once a crawl shows it worked, so the local model grows
from fixes that were proven, not from guesses.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import threading
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from ..core.config import settings
from .content_calibration import MAX_PAGES, NEVER_CONTENT

logger = logging.getLogger("holycow.calibration_notes")

MAX_NOTES = 50
MAX_MEMORY = 500
MATCH_THRESHOLD = 0.8
SITE_FETCH_LIMIT = 25
SITE_FETCH_SECONDS = 45

INTENTS = ("missing_content", "missing_section", "empty_text", "too_few_pages", "unwanted_pages",
           "missing_products", "missing_field")

# Ordered: the first rule that matches wins, so the specific complaints come before
# the generic "I did not get it".
_RULES: Sequence[Tuple[str, "re.Pattern[str]"]] = tuple((intent, re.compile(pattern, re.I)) for intent, pattern in (
    ("empty_text", r"ריק|אין טקסט|בלי טקסט|רק תפריט|לא נטען|empty|blank|no text|javascript"),
    ("unwanted_pages", r"לא צריך|מיותר|לא רלוונטי|להוציא|להחריג|לא לסחוב|unwanted|exclude|should ?n[o']?t"),
    ("too_few_pages", r"רק \d+|מעט דפים|מעט מדי|לא כל הדפים|לא כל המוצרים|נעצר|too few|only \d+|not all|stopped"),
    ("missing_field", r"מק\"?ט|מק״ט|\bsku\b|תמונה|תמונות|\bimages?\b|מפרט|\bspecs?\b|ברקוד|barcode"),
    ("missing_content", r"לא קיבלתי|לא קיבלנו|לא נסחב|חסר|לא מופיע|לא מצאתי|לא מוצא|אין תשובה|missing|not found|did ?n[o']?t get|no answer"),
))

_STOP = set("""
לא קיבלתי קיבלנו קיבלו קבלתי שאלתי שאלנו נסחב נסחבו נסחבה נסחבים חסר חסרה חסרים חסרות מופיע מופיעה מופיעים מצאתי מוצא
את של על עם אין יש זה זו זאת הם הן היא הוא אני אנחנו רוצה רוצים צריך צריכים כמו מה מי איפה איך למה מתי כל גם רק או אם כי
אבל ולא וגם שלא שיש בדף בדפים באתר דף דפי דפים האתר אתר מידע תוכן תשובה תשובות כמה הרבה מאוד בבקשה
the a an of in on at to is are was were not no missing get got page pages site content i we it this that there any all please
""".split())

# A question about cost is answered by a page that shows a price, whatever it calls it.
_CONCEPTS = {
    "מחיר": ("₪", 'ש"ח', "מחיר"), "עלות": ("₪", "מחיר"), "עולה": ("₪", "מחיר"), "תשלום": ("₪", "תשלום"),
    "price": ("$", "₪", "price"), "cost": ("$", "₪", "price"),
}
_PREFIXES = ("וה", "שה", "וב", "ול", "ה", "ו", "ב", "ל", "ש", "מ", "כ")

_URL_RE = re.compile(r"https?://[^\s\"'״]+", re.I)
_PATH_RE = re.compile(r"(?<![\w/])/[\w\-./%]+")
_QUOTED_RE = re.compile(r"[\"“”״]([^\"“”״]{2,80})[\"“”״]")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)+|\d{3,}")
_WORD_RE = re.compile(r"[A-Za-z֐-׿][A-Za-z֐-׿'\"״]+")

_memory_lock = threading.Lock()


def _unique(items: Iterable[str]) -> List[str]:
    seen: List[str] = []
    for item in items:
        if item and item not in seen:
            seen.append(item)
    return seen


def extract_terms(text: str) -> Dict[str, List[str]]:
    """What a note is about: quoted phrases, numbers, addresses and meaningful words."""
    source = str(text or "")
    urls = _URL_RE.findall(source)
    remainder = _URL_RE.sub(" ", source)
    paths = [path.rstrip(".,") for path in _PATH_RE.findall(remainder)]
    remainder = _PATH_RE.sub(" ", remainder)
    phrases = [quoted.strip() for quoted in _QUOTED_RE.findall(remainder)]
    numbers = _NUMBER_RE.findall(remainder)
    words: List[str] = []
    for token in _WORD_RE.findall(_NUMBER_RE.sub(" ", remainder)):
        word = token.strip("'\"״").lower()
        if len(word) >= 2 and word not in _STOP and word not in words:
            words.append(word)
    for url in urls:
        path = urlparse(url).path.rstrip("/")
        if path:
            paths.append(path)
    return {"phrases": _unique(phrases)[:5], "numbers": _unique(numbers)[:5], "paths": _unique(paths)[:5],
            "urls": _unique(urls)[:5], "words": words[:8]}


def _variants(word: str) -> set:
    """Hebrew attaches prefixes and plural endings; look for the forms a page may use."""
    found = {word}
    if re.match(r"[֐-׿]", word):
        for prefix in _PREFIXES:
            if word.startswith(prefix) and len(word) - len(prefix) >= 4:
                found.add(word[len(prefix):])
                break
        for base in list(found):
            for suffix in ("ים", "ות"):
                stripped = base[: -len(suffix)]
                if base.endswith(suffix) and len(stripped) >= (3 if base == word else 4):
                    found.add(stripped)
        # Hebrew is written with or without vowel letters: "מנוי" and "מינוי", "תכנית"
        # and "תוכנית" are the same word. FreeTV's home page says "מינוי".
        for base in list(found):
            if len(base) >= 3:
                if base[1] not in "יו":
                    found.update({base[0] + "י" + base[1:], base[0] + "ו" + base[1:]})
                elif len(base) >= 4:
                    found.add(base[0] + base[2:])
    elif len(word) > 4 and word.endswith("s"):
        found.add(word[:-1])
    return found


def _word_found(word: str, haystack: str) -> bool:
    variants = _variants(word)
    if any(variant in haystack for variant in variants):
        return True
    return any(symbol.lower() in haystack for variant in variants for symbol in _CONCEPTS.get(variant, ()))


def evidence_in(text: str, terms: Dict[str, List[str]]) -> bool:
    """Whether a page or product carries what the note asked for."""
    haystack = str(text or "").lower()
    if not haystack:
        return False
    if any(phrase.lower() in haystack for phrase in terms.get("phrases") or []):
        return True
    if any(number in haystack for number in terms.get("numbers") or []):
        return True
    words = terms.get("words") or []
    if not words:
        return False
    found = sum(1 for word in words if _word_found(word.lower(), haystack))
    needed = len(words) if len(words) <= 2 else math.ceil(len(words) * 2 / 3)
    return found >= needed


# ── Local model ───────────────────────────────────────────────────────────────

def _memory_path(company_id: str) -> Path:
    identity = hashlib.sha256(str(company_id or "").strip().lower().encode()).hexdigest()
    return Path(settings.STATE_ROOT) / "calibration_learning" / f"{identity}.json"


def _load_memory(company_id: str) -> List[Dict[str, Any]]:
    try:
        data = json.loads(_memory_path(company_id).read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save_memory(company_id: str, entries: List[Dict[str, Any]]) -> None:
    path = _memory_path(company_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(entries[-MAX_MEMORY:], ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _embed(text: str) -> List[float]:
    from .embedding_service import embedding_service
    return list(embedding_service.embed_text(text))


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right))
    norm = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / norm if norm else 0.0


def _key(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def _memory_match(company_id: str, text: str) -> Optional[Dict[str, Any]]:
    proven = [entry for entry in _load_memory(company_id)
              if int(entry.get("successes") or 0) > int(entry.get("failures") or 0) and entry.get("vector")]
    if not proven:
        return None
    vector = _embed(text)
    score, best = max(((_cosine(vector, entry["vector"]), entry) for entry in proven), key=lambda pair: pair[0])
    return best if score >= MATCH_THRESHOLD else None


def remember(company_id: str, text: str, understanding: Dict[str, Any], outcome: Optional[bool]) -> None:
    """Record a note and how it was understood; outcome True/False once a crawl proved it."""
    key = _key(text)
    if not key:
        return
    with _memory_lock:
        entries = _load_memory(company_id)
        entry = next((item for item in entries if item.get("key") == key), None)
        if entry is None:
            entry = {"key": key, "text": text.strip()[:2000], "vector": _embed(text), "successes": 0, "failures": 0,
                     "learned_at": int(time.time())}
            entries.append(entry)
        terms = understanding.get("terms") or {}
        entry.update({"intent": understanding.get("intent"), "words": list(terms.get("words") or []),
                      "paths": list(terms.get("paths") or []), "source": understanding.get("source")})
        if outcome is True:
            entry["successes"] = int(entry.get("successes") or 0) + 1
        elif outcome is False:
            entry["failures"] = int(entry.get("failures") or 0) + 1
        _save_memory(company_id, entries)


def memory_status(company_id: str) -> Dict[str, int]:
    entries = _load_memory(company_id)
    return {"entries": len(entries),
            "solved": sum(int(e.get("successes") or 0) > int(e.get("failures") or 0) for e in entries)}


def gemini_teacher(text: str, kind: str) -> Optional[Dict[str, Any]]:
    """Ask the online model what a note means, for phrasings the rules do not know."""
    try:
        import httpx
        from .gemini_service import gemini_service
    except Exception:
        return None
    key = gemini_service.get_api_key()
    if not key:
        return None
    prompt = (
        "An operator of a web crawler wrote a note about what a crawl of a "
        f"{'content site (help articles, pricing, terms)' if kind == 'content' else 'product catalog'} missed. "
        "Return ONLY a JSON object: "
        f'{{"intent": one of {list(INTENTS)}, '
        '"terms": up to 6 words or short phrases a page holding the missing information would contain, '
        'in the language of the site, "paths": URL paths the note refers to, like "/tvchannels"}.\n'
        f"Note: {text[:1500]}"
    )
    try:
        model = settings.GEMINI_MODEL or "gemini-3.8-flash"
        with httpx.Client(timeout=15) as client:
            response = client.post(f"{gemini_service.base_url}/{model}:generateContent", json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1,
                                     "maxOutputTokens": 512, "thinkingConfig": {"thinkingBudget": 0}},
            }, headers={"x-goog-api-key": key})
        if response.status_code != 200:
            return None
        parts = ((response.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
        raw = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        match = re.search(r"\{.*\}", raw, re.S)
        parsed = json.loads(match.group(0) if match else raw)
    except Exception as exc:
        logger.info("Calibration note teacher unavailable: %s", exc)
        return None
    intent = str(parsed.get("intent") or "")
    if intent not in INTENTS:
        return None
    terms = [str(term).strip().lower() for term in parsed.get("terms") or [] if str(term).strip()][:6]
    paths = [str(path).strip() for path in parsed.get("paths") or [] if str(path).strip().startswith("/")][:5]
    return {"intent": intent, "terms": terms, "paths": paths}


def _rule_intent(text: str) -> Optional[str]:
    return next((intent for intent, pattern in _RULES if pattern.search(text)), None)


def understand(company_id: str, text: str, kind: str, *, teacher=None) -> Dict[str, Any]:
    """What a note asks for: intent, terms, and where the understanding came from."""
    terms = extract_terms(text)
    learned = _memory_match(company_id, text)
    if learned:
        intent, source = str(learned.get("intent") or ""), "local-model"
        terms["words"] = _unique(terms["words"] + list(learned.get("words") or []))[:8]
        terms["paths"] = _unique(terms["paths"] + list(learned.get("paths") or []))[:5]
    else:
        intent, source = _rule_intent(text) or "", "rules"
        if not intent and teacher is not None:
            from .query_learning import company_scope, learn_once
            token = company_scope.set(str(company_id or "").strip().lower())
            try:
                taught = learn_once(f"calibration:{kind}:{_key(text)}", lambda _query: teacher(text, kind))
            finally:
                company_scope.reset(token)
            if taught:
                intent, source = taught["intent"], "gemini"
                terms["words"] = _unique(terms["words"] + list(taught.get("terms") or []))[:8]
                terms["paths"] = _unique(terms["paths"] + list(taught.get("paths") or []))[:5]
        if not intent:
            intent, source = ("missing_content" if kind == "content" else "missing_products"), "default"
    if kind == "content" and intent in {"missing_field", "missing_products"}:
        intent = "missing_content"
    if kind != "content" and intent == "missing_content":
        intent = "missing_products"
    if intent in {"missing_content", "missing_products"} and (terms["paths"] or terms["urls"]):
        intent = "missing_section"
    return {"intent": intent, "source": source, "terms": terms}


# ── Evidence ──────────────────────────────────────────────────────────────────

def captured_documents(company_id: str, index_name: str, kind: str) -> List[Dict[str, str]]:
    """What the published crawl of one index holds, as url/title/text."""
    from .catalog_storage import active_company_dir

    path = active_company_dir(settings.OUT_ROOT, company_id) / index_name / ("pages.jsonl" if kind == "content" else "products.jsonl")
    documents: List[Dict[str, str]] = []
    if not path.exists():
        return documents
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if kind == "content":
                text = f"{row.get('title') or ''}\n{row.get('markdown') or ''}"
            else:
                text = json.dumps(row, ensure_ascii=False)
            documents.append({"url": str(row.get("url") or ""), "title": str(row.get("title") or row.get("product_name") or ""), "text": text})
            if len(documents) >= 5000:
                break
    return documents


def _canonical(url: str) -> str:
    return str(url or "").split("#", 1)[0].rstrip("/").lower()


def _section_of(url: str) -> str:
    segment = urlparse(url).path.strip("/").split("/", 1)[0]
    return f"/{segment}" if segment else "/"


def _start_path(index: Dict[str, Any]) -> str:
    return urlparse(str((index.get("start_urls") or [""])[0])).path.rstrip("/")


def _site_hits(index: Dict[str, Any], terms: Dict[str, List[str]], captured_urls: Sequence[str], session=None) -> Tuple[List[str], List[str]]:
    """Pages the site lists that the crawl did not keep, and which of them hold the answer."""
    from pipeline.crawler.discovery import discover_urls
    from .content_calibration import SafeSession

    start = str((index.get("start_urls") or [""])[0])
    host = (urlparse(start).hostname or "").lower()
    if not host:
        return [], []
    session = session or SafeSession()
    discovered = discover_urls(session, [start], list(index.get("allowed_hosts") or []) or [host], limit=MAX_PAGES)
    captured = {_canonical(url) for url in captured_urls}
    candidates = [url for url in discovered
                  if _canonical(url) not in captured and not any(pattern in url.lower() for pattern in NEVER_CONTENT)]
    # One page from every section first, so a small budget still looks everywhere.
    firsts, rest, seen = [], [], set()
    for url in candidates:
        (rest if _section_of(url) in seen else firsts).append(url)
        seen.add(_section_of(url))
    hits: List[str] = []
    deadline = time.monotonic() + SITE_FETCH_SECONDS
    for url in (firsts + rest)[:SITE_FETCH_LIMIT]:
        if time.monotonic() > deadline:
            break
        try:
            response = session.get(url, timeout=15, allow_redirects=True)
        except Exception:
            continue
        if getattr(response, "status_code", 0) != 200:
            continue
        body = response.content.decode("utf-8", errors="replace") if isinstance(response.content, bytes) else str(response.content)
        if evidence_in(body, terms):
            hits.append(url)
    return hits, discovered


# ── Plans ─────────────────────────────────────────────────────────────────────

def _widen_for(index: Dict[str, Any], hits: Sequence[str], discovered_count: int) -> Tuple[Dict[str, Any], List[str]]:
    from .content_calibration import _page_ceiling

    changes: Dict[str, Any] = {}
    sections = _unique(_section_of(url) for url in hits)
    include = list(index.get("include_url_patterns") or [])
    scope = str(index.get("scope") or "section")
    if scope in {"single", "list"}:
        starts = list(index.get("start_urls") or [])
        added = [url for url in hits if url not in starts]
        if added:
            changes["start_urls"] = starts + added
    else:
        if "/" in sections:
            if include:
                changes["include_url_patterns"] = []
        elif include:
            merged = include + [section for section in sections if not any(section.startswith(p) for p in include)]
            if merged != include:
                changes["include_url_patterns"] = merged
        elif scope == "section" and _start_path(index):
            start = _start_path(index)
            changes["include_url_patterns"] = [start] + [s for s in sections if not s.startswith(start)]
        if scope != "site" and ("include_url_patterns" in changes or "/" in sections):
            changes["scope"] = "site"
    exclude = list(index.get("exclude_url_patterns") or [])
    kept = [p for p in exclude if p.lower() in NEVER_CONTENT or not any(p.lower() in url.lower() for url in hits)]
    if kept != exclude:
        changes["exclude_url_patterns"] = kept
    current = int(index.get("max_pages") or 0)
    ceiling = max(current, _page_ceiling(discovered_count, current or None))
    if ceiling != current:
        changes["max_pages"] = ceiling
    return changes, sections


def _open_paths(index: Dict[str, Any], terms: Dict[str, List[str]]) -> Dict[str, Any]:
    """The note names addresses: let the crawl reach them."""
    host = (urlparse(str((index.get("start_urls") or [""])[0])).hostname or "").lower()
    same_host = [url for url in terms.get("urls") or [] if (urlparse(url).hostname or "").lower() == host]
    paths = _unique(list(terms.get("paths") or []) + [urlparse(url).path.rstrip("/") or "/" for url in same_host])
    changes: Dict[str, Any] = {}
    exclude = list(index.get("exclude_url_patterns") or [])
    kept = [p for p in exclude if p.lower() in NEVER_CONTENT or not any(p.lower() in path.lower() for path in paths)]
    if kept != exclude:
        changes["exclude_url_patterns"] = kept
    starts = list(index.get("start_urls") or [])
    if [url for url in same_host if url not in starts]:
        changes["start_urls"] = starts + [url for url in same_host if url not in starts]
    if index.get("kind") == "content":
        include = list(index.get("include_url_patterns") or [])
        scope = str(index.get("scope") or "section")
        if include:
            merged = include + [p for p in paths if p not in include and p != "/"]
            if merged != include:
                changes["include_url_patterns"] = merged
        elif scope == "section" and _start_path(index):
            outside = [p for p in paths if not p.startswith(_start_path(index))]
            if outside:
                changes["include_url_patterns"] = [_start_path(index)] + outside
        if "include_url_patterns" in changes and scope != "site":
            changes["scope"] = "site"
    return changes


def _sections_matching(documents: Sequence[Dict[str, str]], terms: Dict[str, List[str]]) -> List[str]:
    counts = Counter(_section_of(doc["url"]) for doc in documents if evidence_in(f"{doc.get('url')}\n{doc.get('title')}", terms))
    return [section for section, _ in counts.most_common(1) if section != "/"]


def plan_note(index: Dict[str, Any], understanding: Dict[str, Any], documents: Sequence[Dict[str, str]], *, session=None) -> Dict[str, Any]:
    """Changes for one note, with the evidence behind them and a Hebrew explanation."""
    intent, terms = understanding["intent"], understanding["terms"]
    kind = "content" if index.get("kind") == "content" else "catalog"
    changes: Dict[str, Any] = {}
    evidence: List[str] = []
    lines: List[str] = []
    captured: List[Dict[str, str]] = []
    hits: List[str] = []

    if intent == "empty_text":
        if not index.get("use_playwright"):
            changes["use_playwright"] = True
            lines.append("הדפים הגיעו בלי טקסט; הסחיבה תשתמש בדפדפן מלא")
        else:
            lines.append("הסחיבה כבר משתמשת בדפדפן; כדאי לציין דף לדוגמה")
    elif intent == "unwanted_pages":
        paths = list(terms.get("paths") or []) or _sections_matching(documents, terms)
        exclude = list(index.get("exclude_url_patterns") or [])
        added = [p for p in paths if p and p != "/" and p not in exclude]
        if added:
            changes["exclude_url_patterns"] = exclude + added
            lines.append(f"נוספו להחרגה: {', '.join(added)}")
        else:
            lines.append("לא זוהו כתובות להחרגה; ציינו נתיב, למשל /blog")
    elif intent == "too_few_pages":
        current = int(index.get("max_pages") or 0)
        if current and len(documents) >= current * 0.9:
            changes["max_pages"] = min(MAX_PAGES, current * 2)
            lines.append(f"הסחיבה הגיעה לתקרה ({len(documents)} מתוך {current}); התקרה הועלתה ל-{changes['max_pages']}")
        if kind == "content" and index.get("include_url_patterns"):
            lines.append(f"ההגבלה ל-{', '.join(index['include_url_patterns'])} הוסרה")
            changes["include_url_patterns"] = []
            changes["scope"] = "site"
        if not changes:
            changes["max_depth"] = min(10, int(index.get("max_depth") or 4) + 2)
            lines.append(f"עומק הסחיבה הועלה ל-{changes['max_depth']}")
    elif intent == "missing_section":
        changes.update(_open_paths(index, terms))
        named = ", ".join(_unique(list(terms.get("paths") or []) + list(terms.get("urls") or [])))
        lines.append(f"הסחיבה תגיע גם ל-{named}" if changes else f"{named} כבר בתוך הסחיבה; ההערה תיבדק בסחיבה הבאה")
    elif intent == "missing_content":
        captured = [doc for doc in documents if evidence_in(f"{doc.get('title')}\n{doc.get('text')}", terms)]
        found, discovered = _site_hits(index, terms, [doc.get("url", "") for doc in documents], session)
        hits = found
        if hits:
            widen, sections = _widen_for(index, hits, len(discovered))
            changes.update(widen)
            evidence.extend(hits)
            if widen:
                lines.append(f"המידע נמצא באתר בדפים שלא נסחבו ({', '.join(sections)})")
            else:
                # The crawl already covers these pages; they were listed but not kept,
                # which is a failed download rather than a scope to widen.
                lines.append(f"דפים עם המידע נמצאים בהיקף הסחיבה אבל לא נשמרו בסחיבה האחרונה ({', '.join(sections)}); כדאי להריץ סחיבה חוזרת")
            if widen.get("include_url_patterns") == [] or (widen.get("scope") == "site" and "/" in sections):
                lines.append("הסחיבה הורחבה לכל האתר")
            elif widen.get("include_url_patterns"):
                lines.append(f"נוספו לסחיבה: {', '.join(widen['include_url_patterns'])}")
            if "max_pages" in widen:
                lines.append(f"תקרת הדפים הועלתה ל-{widen['max_pages']}")
        if captured:
            evidence.extend(doc["url"] for doc in captured[:5])
            lines.append(f"המידע כבר נסחב ב-{len(captured)} דפים, למשל {captured[0]['url']}")
        if not hits and not captured:
            lines.append("המידע לא נמצא בדפים שנסחבו ולא בדפי האתר שנבדקו; כדאי לציין כתובת או ביטוי מדויק במירכאות")
    elif intent == "missing_field":
        lines.append("שדות המוצר מתעדכנים בכיול מתכון הקטלוג; ההערה תיבדק אחרי הסחיבה")
    else:  # missing_products
        lines.append("מתכון הקטלוג כויל מחדש; ההערה תיבדק אחרי הסחיבה")

    if changes:
        status = "applied"
    elif intent == "missing_content" and captured:
        status = "resolved"
    elif intent in {"missing_field", "missing_products", "missing_section"}:
        status = "open"
    else:
        status = "unresolved"
    return {"changes": changes, "evidence": _unique(evidence)[:10], "explanation": " · ".join(lines), "status": status}


def calibrate_with_note(company_id: str, index: Dict[str, Any], note_text: str, *, author: str = "",
                        documents: Optional[List[Dict[str, str]]] = None, session=None,
                        teacher=gemini_teacher) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The index with the note's changes applied and the note appended."""
    text = str(note_text or "").strip()[:2000]
    if not text:
        raise ValueError("A calibration note needs text")
    kind = "content" if index.get("kind") == "content" else "catalog"
    understanding = understand(company_id, text, kind, teacher=teacher)
    docs = documents if documents is not None else captured_documents(company_id, str(index.get("name") or ""), kind)
    plan = plan_note(index, understanding, docs, session=session)
    updated = {**index, **plan["changes"]}
    record = {
        "id": uuid.uuid4().hex, "text": text, "created_at": int(time.time()), "author": author, "kind": kind,
        "intent": understanding["intent"], "source": understanding["source"], "terms": understanding["terms"],
        "changes": plan["changes"], "evidence": plan["evidence"], "explanation": plan["explanation"],
        "status": plan["status"], "baseline": {"documents": len(docs)},
    }
    updated["calibration_notes"] = (list(index.get("calibration_notes") or []) + [record])[-MAX_NOTES:]
    try:
        remember(company_id, text, understanding, True if plan["status"] == "resolved" else None)
    except Exception as exc:  # learning must never block saving the operator's note
        logger.warning("Could not record calibration note for learning: %s", exc)
    return updated, record


# ── After a crawl ─────────────────────────────────────────────────────────────

def _satisfied(note: Dict[str, Any], documents: Sequence[Dict[str, str]]) -> Optional[bool]:
    intent, terms = note.get("intent"), note.get("terms") or {}
    baseline = int((note.get("baseline") or {}).get("documents") or 0)
    urls = [doc.get("url", "").lower() for doc in documents]
    if intent == "empty_text":
        counts = sorted(len(str(doc.get("text") or "").split()) for doc in documents)
        return bool(counts) and counts[len(counts) // 2] >= 50
    if intent == "too_few_pages":
        return len(documents) > baseline
    if intent == "unwanted_pages":
        blocked = [p.lower() for p in (note.get("changes") or {}).get("exclude_url_patterns") or terms.get("paths") or []]
        return None if not blocked else not any(p in url for p in blocked for url in urls)
    paths = [p.lower() for p in terms.get("paths") or [] if p != "/"]
    if paths and any(p in url for p in paths for url in urls):
        return True
    if terms.get("phrases") or terms.get("numbers") or terms.get("words"):
        return any(evidence_in(f"{doc.get('title')}\n{doc.get('text')}", terms) for doc in documents)
    return None if not paths else False


def verify_notes(index: Dict[str, Any], documents: Sequence[Dict[str, str]]) -> Tuple[List[Dict[str, Any]], List[Tuple[Dict[str, Any], bool, str]]]:
    """Notes with their status after a crawl, and (note, worked, previous status) per checked note."""
    notes = [dict(note) for note in index.get("calibration_notes") or []]
    outcomes: List[Tuple[Dict[str, Any], bool, str]] = []
    now = int(time.time())
    for note in notes:
        previous = str(note.get("status") or "open")
        if previous == "resolved":
            continue
        worked = _satisfied(note, documents)
        if worked is None:
            continue
        status = "resolved" if worked else "unresolved"
        if status == previous:
            continue
        note.update(status=status, checked_at=now,
                    result=f"נמצא עכשיו ב-{len(documents)} הדפים שנסחבו" if worked else "עדיין לא נמצא בסחיבה האחרונה")
        outcomes.append((note, worked, previous))
    return notes, outcomes


def verify_after_crawl(company_id: str) -> Dict[str, int]:
    """Check every open note of a company against its published crawl and learn from it."""
    from .index_service import index_service

    rows = index_service.get_indexes(company_id)
    summary = {"resolved": 0, "unresolved": 0}
    changed = False
    for row in rows:
        if not row.get("calibration_notes"):
            continue
        kind = "content" if row.get("kind") == "content" else "catalog"
        notes, outcomes = verify_notes(row, captured_documents(company_id, row["name"], kind))
        if not outcomes:
            continue
        row["calibration_notes"] = notes
        changed = True
        for note, worked, previous in outcomes:
            summary["resolved" if worked else "unresolved"] += 1
            # A note that was already unresolved is not counted as a second failure.
            if worked or previous != "unresolved":
                try:
                    remember(company_id, note["text"], {"intent": note.get("intent"), "terms": note.get("terms"),
                                                        "source": note.get("source")}, worked)
                except Exception as exc:
                    logger.warning("Could not learn from calibration note: %s", exc)
    if changed:
        index_service.save_indexes(company_id, rows, sync_company=False)
        return summary
    return {}
