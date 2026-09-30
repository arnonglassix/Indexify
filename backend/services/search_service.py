"""Hybrid Search & PGVector Service for HOLYCOW INDEX (Dense Vector + Full-Text RRF).

High-Performance Edition with In-Memory Vector Matrix & Inverted Index Cache.
"""

from collections import defaultdict
from functools import lru_cache
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    np = None
    HAS_NUMPY = False

import psycopg
from psycopg.rows import dict_row

from ..core.config import settings
from ..core.database import db_manager
from ..core.deadline import clip, enough_for, remaining, within
from ..schemas.search import ProductItem, SearchRequest, SearchResponse
from .embedding_service import embedding_service
from .domain_reasoner import domain_reasoner
from .catalog_storage import active_manifest, catalog_reader, publication_pending
from .query_learning import company_scope, learning_context, learn_once
from .telemetry import measure_search
from .catalog_quality import filter_ingestible, is_ingestible_product
from .catalog_storage import (catalog_files, begin_publication, finish_publication,
                             abort_publication, publication_journal, publish_run, catalog_write)
from pipeline.crawler.parse import _is_plausible_catalog_number

logger = logging.getLogger("holycow.search_service")

# Hebrew -> English term expansion so Hebrew queries match English catalogs.
# Deterministic and offline; covers the safety/industrial/PPE domain plus common
# terms. Gemini expansion (domain_reasoner) augments this when available.
HE_EN_LEXICON: Dict[str, List[str]] = {
    "מנעול": ["lock", "padlock"], "מנעולים": ["lock", "padlock", "locks"],
    "פדלוק": ["padlock"], "נעילה": ["lock", "lockout"], "תיוג": ["tagout", "tag"],
    "נעילה ותיוג": ["lockout", "tagout", "loto"], "לוטו": ["lockout", "tagout", "loto"],
    "פנס": ["flashlight", "light", "torch"], "פנסים": ["flashlight", "light"],
    "תאורה": ["light", "lighting", "lamp"], "מנורה": ["lamp", "light"],
    "פנס ראש": ["headlamp", "headlight"], "כפפה": ["glove"], "כפפות": ["gloves"],
    "משקפי מגן": ["safety", "glasses", "goggles", "eyewear"], "משקפיים": ["glasses", "goggles"],
    "מגן": ["protection", "guard", "protective"], "מיגון": ["protection", "protective"],
    "בטיחות": ["safety"], "אוזניות": ["earmuffs", "hearing", "protection"],
    "אטמי אוזניים": ["earplugs", "hearing"], "קסדה": ["helmet", "hard hat"],
    "קסדות": ["helmets"], "נעל": ["shoe", "boot"], "נעליים": ["shoes", "boots", "footwear"],
    "מגף": ["boot"], "מגפיים": ["boots"], "אפוד": ["vest"], "אפודה": ["vest"],
    "חליפה": ["suit", "coverall"], "מסכה": ["mask", "respirator"], "מסכות": ["masks", "respirators"],
    "נשמית": ["respirator"], "רתמה": ["harness"], "רתמות": ["harnesses"],
    "חבל": ["rope", "lanyard"], "שילוט": ["signage", "sign", "label"], "שלט": ["sign", "label"],
    "תווית": ["label"], "תוויות": ["labels"], "מדבקה": ["label", "sticker"],
    "מטף": ["extinguisher"], "כיבוי אש": ["fire", "extinguisher"], "אש": ["fire"],
    "ארון": ["cabinet"], "כספת": ["safe"], "עגלה": ["cart", "trolley"],
    "מדפסת": ["printer"], "סוללה": ["battery"], "מטען": ["charger"],
    "מק\"ט": ["sku", "catalog", "part"], "מקט": ["sku", "part"], "דגם": ["model"],
    "אדום": ["red"], "כחול": ["blue"], "צהוב": ["yellow"], "ירוק": ["green"], "שחור": ["black"],
    "לבן": ["white"], "כתום": ["orange"], "אפור": ["gray"],
    "ניילון": ["nylon"], "פלדה": ["steel"], "אלומיניום": ["aluminum"], "פלסטיק": ["plastic"],
    "גומי": ["rubber"], "נחושת": ["brass", "copper"], "פליז": ["brass"],
    # Safety / LOTO / PPE
    "בטיחותי": ["safety"], "מגן פנים": ["face", "shield"], "מסוכך": ["shield"],
    "מחסום": ["barrier"], "גדר": ["fence", "barrier"], "חסימה": ["blocker", "lockout"],
    "ננעל": ["lockable", "lock"], "hasp": ["hasp"], "האספ": ["hasp"],
    "שרשרת": ["chain"], "מנעול שילוב": ["combination", "lock"], "מפתח": ["key"],
    "כובע קשיח": ["hard hat", "helmet"], "אוזניה": ["earmuff"], "מגן שמיעה": ["hearing", "protection"],
    "נשימה": ["respiratory", "respirator"], "מסנן": ["filter", "cartridge"], "פילטר": ["filter"],
    "סרבל": ["coverall"], "חלוק": ["gown"], "סינר": ["apron"], "ברך": ["knee", "pad"],
    "עמידות": ["resistant"], "עמיד למים": ["waterproof"], "נגד אש": ["fire", "resistant", "flame"],
    "נגד חיתוך": ["cut", "resistant"], "מבודד": ["insulated", "non-conductive"],
    "לא מוליך": ["non-conductive"], "מתח גבוה": ["high", "voltage"], "חשמל": ["electrical"],
    "ראשון": ["first"], "עזרה ראשונה": ["first aid"], "ערכה": ["kit"],
    # Lighting
    "לד": ["led"], "פנס יד": ["flashlight"], "זרקור": ["floodlight", "spotlight"],
    "נטען": ["rechargeable"], "עמיד לפיצוץ": ["explosion", "proof", "intrinsically", "safe"],
    # Electronics / consumer (bug: 3D printers, robotics)
    "מדפסת תלת מימד": ["3d", "printer"], "תלת מימד": ["3d"], "פילמנט": ["filament"],
    "שואב": ["vacuum"], "שואב אבק": ["vacuum", "vacuum cleaner"],
    "שואב רובוטי": ["robot", "robotic", "vacuum"],
    "שואב אבק רובוטי": ["robot", "robotic", "vacuum", "robovac"],
    "שואב אבק ידני": ["handheld", "cordless", "stick", "vacuum"],
    "רובוט": ["robot"], "רובוטי": ["robot", "robotic", "robovac"],
    "ידני": ["handheld", "cordless", "stick", "handstick", "manual"],
    "אלחוטי": ["cordless", "wireless"], "מוט": ["stick"],
    "שוטף": ["wet", "mop", "washer"], "יבש ורטוב": ["wet", "dry"],
    "חזק": ["strong", "powerful", "suction", "power"], "חזקה": ["strong", "powerful", "suction"],
    "עוצמתי": ["powerful", "high", "power"], "עוצמה": ["power", "suction"],
    "שאיבה": ["suction"], "שאיבה חזקה": ["strong suction", "powerful", "high suction"],
    "רחפן": ["drone"], "מצלמה": ["camera"], "כבל": ["cable"], "מתאם": ["adapter"],
    "חיישן": ["sensor"], "בקר": ["controller"], "לוח": ["board", "panel"],
    # Generic commerce
    "מוצר": ["product"], "פריט": ["item"], "ציוד": ["equipment"], "כלי": ["tool"],
    "כלים": ["tools"], "אביזר": ["accessory"], "אביזרים": ["accessories"],
    "חלף": ["spare", "part"], "חלפים": ["spare", "parts"], "סט": ["set", "kit"],
    "גודל": ["size"], "מידה": ["size"], "משקל": ["weight"], "מחיר": ["price"],
}


def _expand_english_terms(query: str) -> List[str]:
    """Return English search terms for a (possibly Hebrew) query via the lexicon."""
    q = str(query or "")
    terms: List[str] = []
    # multi-word phrases first
    for phrase, eng in HE_EN_LEXICON.items():
        if " " in phrase and phrase in q:
            terms.extend(eng)
    for tok in re.findall(r"[֐-׿\"']+", q):
        for key in (tok, tok.strip("\"'")):
            if key in HE_EN_LEXICON:
                terms.extend(HE_EN_LEXICON[key])
            elif len(key) > 3 and key[0] in "בכלמשהו" and key[1:] in HE_EN_LEXICON:
                terms.extend(HE_EN_LEXICON[key[1:]])
    # Learned terms (accumulated from the online model) for this exact query.
    entry = _load_learned().get(_normalize_query_key(q))
    learned_terms = entry.get("terms") if isinstance(entry, dict) else entry
    if learned_terms:
        for t in learned_terms:
            terms.extend(re.findall(r"[A-Za-z0-9]+", str(t).lower()))
    # de-dup, keep order
    seen: Set[str] = set()
    out: List[str] = []
    for t in terms:
        if t not in seen:
            seen.add(t); out.append(t)
    return out


# Accessory/consumable signals in a product name — lightly demoted at rerank so
# the main product outranks its spare parts for an intent query. Plurals count: a
# question about "labels" wants labels, so a label printer is then not demoted.
_ACCESSORY_RE = re.compile(
    r"\b(solution|cloth|bag|brush|filter|spare|accessor\w*|dock|refill|cartridge|"
    r"sticker|label|mop pad|mop cloth|dust bag|roller|adapter|charger|holster|mount)(?:e?s)?\b",
    re.IGNORECASE,
)


_HEBREW_STOPWORDS = frozenset("""
של על את עם מה מי איך כמה למה מתי איפה יש אין לא כן זה זו זאת הוא היא הם הן אני אנחנו אתה את או גם רק כל אם כי לי לך לו לה
שלי שלך אצל עד אבל גם אז כבר עוד מאוד יותר פחות האם אפשר צריך רוצה
""".split())
# One-letter prefixes Hebrew attaches to a word (the, and, in, to, from, that, as).
# Stripped only when a real word is left: "התקנה" -> "תקנה", but "מנוי" stays whole.
_HEBREW_PREFIX_MIN_REST = {"ה": 3, "ו": 3, "ב": 3, "ל": 3, "מ": 4, "ש": 4, "כ": 4}


def _hebrew_word_groups(text: str) -> List[List[str]]:
    """Each meaningful Hebrew word of a query, with the form it takes without a prefix."""
    groups: List[List[str]] = []
    for word in re.findall(r"[א-ת]+", str(text or "")):
        if len(word) < 2 or word in _HEBREW_STOPWORDS:
            continue
        forms = [word]
        rest = _HEBREW_PREFIX_MIN_REST.get(word[0])
        if rest and len(word) - 1 >= rest and word[1:] not in _HEBREW_STOPWORDS:
            forms.append(word[1:])
        if forms not in groups:
            groups.append(forms)
    return groups


def _hebrew_tsquery_tokens(text: str) -> List[str]:
    """Hebrew words as prefix-matching tsquery terms. The index already holds Hebrew
    words, but the query used to drop them, so a Hebrew question matched no text at all
    and only a close vector could answer it."""
    return [f"{form}:*" for forms in _hebrew_word_groups(text) for form in forms]


def _hebrew_coverage(query: str, rows: List[Dict[str, Any]]):
    """How much of a Hebrew question each candidate row answers, rare words counting
    more than common ones. In "פרי טיוי עוב על אפל טיוי" the brand name is on every
    page and "אפל" is the actual question, so it must decide the ranking."""
    groups = _hebrew_word_groups(query)
    if not groups or not rows:
        return lambda row: 0.0

    def text_of(row: Dict[str, Any]) -> str:
        return f"{row.get('product_name') or ''} {row.get('description') or ''}"

    texts = [text_of(row) for row in rows]
    frequency = [sum(1 for text in texts if any(form in text for form in forms)) for forms in groups]
    weights = [math.log((len(rows) + 1) / (count + 1)) + 0.05 for count in frequency]
    total = sum(weights) or 1.0

    def coverage(row: Dict[str, Any]) -> float:
        text = text_of(row)
        return sum(weight for forms, weight in zip(groups, weights) if any(form in text for form in forms)) / total

    return coverage


def _build_or_tsquery(query: str, extra_terms: Optional[List[str]] = None) -> str:
    """Build a sanitized OR tsquery from the query's English and Hebrew words + extra terms."""
    tokens = [t for t in re.findall(r"[A-Za-z0-9]+", str(query or "").lower()) if t not in STOPWORDS and len(t) > 1]
    tokens.extend(_hebrew_tsquery_tokens(query))
    for t in (extra_terms or []):
        # Letters of any alphabet: a catalog spells "fēnix" and "vívomove" with accents.
        for w in re.findall(r"[^\W_]+", str(t).lower()):
            if w not in STOPWORDS and len(w) > 1:
                tokens.append(w)
    seen: Set[str] = set()
    ordered = [t for t in tokens if not (t in seen or seen.add(t))]
    return " | ".join(ordered)


# ---- Learned query expansion: cache Gemini's translations so the system
# ---- accumulates a Hebrew->English mapping over time (learns from the online model).
_LEARNED_LOCK = threading.RLock()
_LEARNED_TERMS: Optional[Dict[str, List[str]]] = None
_LEARNED_BY_SCOPE: Dict[str, Dict[str, Any]] = {}


def _learned_path() -> Path:
    if company_scope.get():
        identity = hashlib.sha256(company_scope.get().encode()).hexdigest()
        return Path(settings.STATE_ROOT) / "query_learning" / f"{identity}.json"
    return Path(settings.STATE_ROOT) / "learned_query_terms.json"


def _normalize_query_key(q: str) -> str:
    return re.sub(r"\s+", " ", str(q or "").strip().lower())


def _load_learned() -> Dict[str, List[str]]:
    global _LEARNED_TERMS
    if company_scope.get():
        path = _learned_path()
        cache_key = str(path)
        with _LEARNED_LOCK:
            if cache_key not in _LEARNED_BY_SCOPE:
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    _LEARNED_BY_SCOPE[cache_key] = data if isinstance(data, dict) else {}
                except (OSError, ValueError):
                    _LEARNED_BY_SCOPE[cache_key] = {}
            store = _LEARNED_BY_SCOPE[cache_key]
            for key in list(store):
                if isinstance(store[key], dict) and store[key].get("expires_at", float("inf")) <= time.time():
                    del store[key]
            return store
    if _LEARNED_TERMS is None:
        try:
            data = json.loads(_learned_path().read_text(encoding="utf-8"))
            _LEARNED_TERMS = data if isinstance(data, dict) else {}
        except Exception:
            _LEARNED_TERMS = {}
    return _LEARNED_TERMS


def _save_learned(key: str, entry: Any) -> None:
    """Persist what we learned about a query (dict {terms, accessory} or a list)."""
    if not key:
        return
    if isinstance(entry, list):
        entry = {"terms": list(entry), "accessory": False}
    elif not isinstance(entry, dict):
        entry = {"terms": [], "accessory": False}
    with _LEARNED_LOCK:
        store = _load_learned()
        previous = store.get(key, {})
        history = list(previous.get("history", [])) if isinstance(previous, dict) else []
        if previous:
            history.append({k: v for k, v in previous.items() if k != "history"})
        manual = entry.get("source") == "operator-correction"
        entry = {**entry, "learned_at": int(time.time()), "expires_at": int(time.time()) + (315360000 if manual else settings.QUERY_CACHE_TTL),
                 "model_version": settings.GEMINI_MODEL, "source": entry.get("source", "query-understanding"), "history": history[-5:],
                 "revision": (previous.get("revision", 0) if isinstance(previous, dict) else 0) + 1}
        store[key] = entry
        while len(store) > 2000:
            del store[next(iter(store))]
        try:
            path = _learned_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.tmp")
            tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, path)
        except Exception as exc:
            logger.warning("Could not persist learned query terms: %s", exc)


def _learned_wants_accessory(query: str) -> Optional[bool]:
    entry = _load_learned().get(_normalize_query_key(query))
    return entry.get("accessory") if isinstance(entry, dict) else None


def local_learning_status(company_id: str) -> Dict[str, Any]:
    token = company_scope.set(company_id.strip().lower())
    try:
        entries = _load_learned()
        return {"company_id": company_id, "model_version": embedding_service.fingerprint,
                "learning_type": "persistent-query-memory", "entries": len(entries),
                "revision": sum(v.get("revision", 1) if isinstance(v, dict) else 1 for v in entries.values()),
                "corrected_entries": sum(isinstance(v, dict) and v.get("source") == "operator-correction" for v in entries.values())}
    finally:
        company_scope.reset(token)


def correct_local_query(company_id: str, query: str, terms: List[str], wants_accessory: bool = False) -> Dict[str, Any]:
    if not query.strip() or len(query) > 500 or not 1 <= len(terms) <= 12 or any(not t.strip() or len(t) > 80 for t in terms):
        raise ValueError("Supply a query and 1-12 concise correction terms")
    token = company_scope.set(company_id.strip().lower())
    try:
        _save_learned(_normalize_query_key(query), {"terms": [t.strip().lower() for t in terms], "accessory": wants_accessory, "source": "operator-correction"})
        return local_learning_status(company_id)
    finally:
        company_scope.reset(token)


def _query_wants_accessory(query: str, english_terms: List[str]) -> bool:
    """Does the user actually want an accessory/spare part? Prefer what we learned."""
    learned = _learned_wants_accessory(query)
    if learned is not None:
        return bool(learned)
    return bool(_ACCESSORY_RE.search(query) or any(_ACCESSORY_RE.search(t) for t in english_terms))


def _gemini_understand(query: str) -> Optional[Dict[str, Any]]:
    """Ask the online model (Gemini) to understand a query: English keywords + intent.

    The result is cached (learned) so our own system handles the same query next
    time without another online call.
    """
    try:
        from .gemini_service import gemini_service
    except Exception:
        return None
    key = gemini_service.get_api_key()
    if not key:
        return None
    prompt = (
        "You understand product-catalog search queries for an English catalog. "
        "The query may be in Hebrew. Analyze it and return ONLY a JSON object:\n"
        '{"terms": [4-8 concise english search keywords: product type, synonyms, key '
        'attributes like cordless/robot/handheld/suction], '
        '"wants_accessory": true only if the user is explicitly asking for a spare part, '
        'consumable or accessory (bag, filter, brush, cloth, cleaning solution) rather than '
        'the main product}.\n'
        f'Query: "{query}"'
    )
    try:
        import httpx
        model = settings.GEMINI_MODEL or "gemini-3.8-flash"
        endpoint = f"{gemini_service.base_url}/{model}:generateContent"
        with httpx.Client(timeout=clip(settings.QUERY_AI_TIMEOUT, 0.5)) as client:
            resp = client.post(endpoint, json={
                "contents": [{"parts": [{"text": prompt}]}],
                # gemini-3.x flash are thinking models: disable thinking for this simple
                # keyword-extraction task (faster/cheaper) and give the answer real room,
                # otherwise reasoning tokens exhaust the budget and the output comes back empty.
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1,
                                     "maxOutputTokens": 1024, "thinkingConfig": {"thinkingBudget": 0}},
            }, headers={"x-goog-api-key": key})
        if resp.status_code == 200:
            parts = ((resp.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
            raw = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
            cleaned = re.sub(r"^```(?:json)?\s*", "", str(raw).strip())
            cleaned = re.sub(r"\s*```$", "", cleaned).strip()
            match = re.search(r"\{.*\}", cleaned, re.S)
            if match:
                cleaned = match.group(0)
            if not cleaned:
                return None
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                terms: List[str] = []
                raw_terms = parsed.get("terms")
                if not isinstance(raw_terms, list) or not isinstance(parsed.get("wants_accessory"), bool):
                    return None
                for t in raw_terms[:12]:
                    if not isinstance(t, str) or len(t) > 80:
                        continue
                    for w in re.findall(r"[A-Za-z0-9 ]+", str(t).lower()):
                        if w.strip():
                            terms.append(w.strip())
                return {"terms": terms[:12], "accessory": parsed["wants_accessory"]}
    except Exception as exc:
        logger.info("Gemini query understanding failed: %s", exc)
    return None


# What a search's optional online steps need left of its time budget (core/deadline.py):
# asking the online model to understand a weak question, and searching again with what
# it answered. Under it the step is skipped and the local answer is returned; a skipped
# question is asked again the next time, since nothing was learned.
ONLINE_STEP_SECONDS = 3.0
RETRY_SECONDS = 2.0


def _limit_statements(cur) -> None:
    """Have the database cancel a statement that would run past the request's budget, for
    the rest of this transaction (0 = no limit). A second is the least it is given, so a
    budget already spent by an earlier step does not cancel a query that would have finished."""
    left = remaining()
    cur.execute("SELECT set_config('statement_timeout', %s, true)",
                (str(0 if left is None else max(1000, int(left * 1000))),))


STOPWORDS = {
    "a", "an", "and", "or", "the", "for", "with", "from", "all", "of", "to", "in", "on", "by", "at",
    "של", "עם", "או", "את", "על", "זה", "אל", "כל", "הוא", "היא", "הם", "הן"
}
# Hebrew words that are Hebrew, never a spelled-out catalog name.
_KNOWN_HEBREW = frozenset(_HEBREW_STOPWORDS | set(HE_EN_LEXICON) | STOPWORDS)


_CODE_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-_./]*[A-Za-z0-9]")


def _catalog_numbers_in(query: str) -> List[str]:
    """Catalog numbers named inside a longer question: "מנעול 1630MDRED", "ל-X125ML".
    A word counts when it has a digit and a letter, or at least four digits, so "7" in
    "fēnix 7" or "500" in "Mossberg 500" is a model, not a number to look up."""
    found: List[str] = []
    for token in _CODE_TOKEN_RE.findall(str(query or "")):
        if not re.search(r"\d", token) or not (re.search(r"[A-Za-z]", token) or len(token) >= 4):
            continue
        if _is_plausible_catalog_number(token) and token not in found:
            found.append(token)
    return found[:3]


def _named_first(named: List[ProductItem], response: SearchResponse, limit: int) -> SearchResponse:
    """The products a question names by catalog number, ahead of everything else."""
    if not named:
        return response
    seen = {item.doc_id for item in named}
    merged = (named + [item for item in response.results if item.doc_id not in seen])[:limit]
    response.results = merged
    response.count = len(merged)
    response.total = max(response.total, len(merged))
    return response


def _company_version(company_id: str) -> Optional[str]:
    try:
        return active_manifest(settings.OUT_ROOT, company_id).get("version")
    except (OSError, ValueError):
        return None


def _hebrew_words(company_id: str):
    """The Hebrew words in the company's text index (company_vocabulary.HebrewWords)."""
    from .company_vocabulary import HebrewWords, cached

    def load():
        with db_manager.get_connection() as conn, conn.cursor() as cur:
            cur.execute("""SELECT word, count(*) AS rows FROM products, unnest(tsvector_to_array(tsv_content)) AS word
                           WHERE company_id = %s AND word ~ '^[א-ת]+$' GROUP BY word""", (company_id,))
            counts = [(r["word"], r["rows"]) for r in cur.fetchall()]
            cur.execute("SELECT count(*) AS rows FROM products WHERE company_id = %s", (company_id,))
            return HebrewWords(counts, cur.fetchone()["rows"])

    return cached("hebrew-words", company_id, _company_version(company_id), load)


# A word held by this share of a company's rows or more -- "שעון" for a watch maker --
# finds nearly everything and orders nothing, and is the slow part of the lookup.
_COMMON_WORD_SHARE = 0.4


def _glued_word_queries(company_id: str, word_groups: List[List[str]]) -> List[str]:
    """One text-index query per Hebrew word of a question, naming the indexed words that
    are it with a prefix glued on or an ending added. The index keeps "לשעון" whole, so
    "שעון:*" misses it; spelling out every prefix as "לשעון:*" made the database read
    every page's index entry instead of using the index."""
    vocabulary = _hebrew_words(company_id)
    queries = []
    for forms in word_groups:
        words = vocabulary.glued(forms)
        if words and vocabulary.share(words) < _COMMON_WORD_SHARE:
            queries.append(" | ".join(words))
    return queries


def _catalog_names(company_id: str):
    """The Latin words of the company's catalog names (transliteration.CatalogNames)."""
    from .transliteration import company_names

    def load() -> List[str]:
        with db_manager.get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT DISTINCT product_name FROM products WHERE company_id = %s", (company_id,))
            return [str(r["product_name"] or "") for r in cur.fetchall()]

    return company_names(company_id, _company_version(company_id), load)


def _spelled_names(query: str, company_id: str) -> List[str]:
    """The company's Latin catalog names that the query spells in Hebrew letters:
    "פניקס" -> fēnix, "מוסברג" -> mossberg. See transliteration.py."""
    if not company_id or not re.search(r"[א-ת]", str(query or "")):
        return []
    from .transliteration import spell_query

    try:
        return spell_query(_catalog_names(company_id), query, _KNOWN_HEBREW)
    except Exception as exc:
        logger.info("Hebrew spellings of catalog names skipped: %s", exc)
        return []


def _named_models(query: str, company_id: str) -> List[Tuple[str, str]]:
    """The models a question names as a family word and a number: "quatix 7",
    "בפוררנר 265" (forerunner 265). A Hebrew family word counts through its spelling."""
    words = re.findall(r"[^\W_]+", str(query or "").lower())
    models: List[Tuple[str, str]] = []
    for word, number in zip(words, words[1:]):
        if not number.isdigit() or word.isdigit():
            continue
        if re.fullmatch(r"[a-z][a-z\-]{2,}", word) and word not in STOPWORDS:
            families = [word]
        elif re.search(r"[א-ת]", word):
            families = _spelled_names(word, company_id)
        else:
            families = []
        models.extend((family, number) for family in families)
    return models


def _other_model(name: str, models: List[Tuple[str, str]]) -> bool:
    """Whether a result is a sibling of the model asked about: "quatix 6" when the
    question names "quatix 7". The name may put a word or two between the family and
    the number ("Forerunner® שעון מסדרה 570")."""
    for family, number in models:
        found = re.findall(re.escape(family) + r"\W*(?:[^\W\d]+\W+){0,2}?(\d+)", name)
        if found and number not in found:
            return True
    return False


def _catalog_number(row: Dict[str, Any]) -> str:
    for key in ("catalog_number", "sku", "mpn"):
        val = str(row.get(key) or "").strip()
        if _is_plausible_catalog_number(val):
            return val
    return ""


def _pg_price(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("₪", "").replace("$", "").replace("€", "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _pg_doc_id(row: Dict[str, Any]) -> str:
    raw = str(row.get("doc_id") or row.get("url") or row.get("sku") or "").strip()
    if not raw:
        return ""
    cid = str(row.get("company_id") or "").strip().lower()
    if cid:
        return f"{cid}:{hashlib.sha256(raw.encode('utf-8')).hexdigest()}"
    if len(raw) <= 512:
        return raw
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _clip(value: Any, limit: int) -> str:
    return str(value or "")[:limit]


def _apply_rerank(query, scored, limit):
    """Reordered shortlist, or the original when reranking has no opinion. Only the
    candidates that could plausibly make the answer are considered."""
    if len(scored) < 2:
        return scored
    from .reranker import rerank, MAX_CANDIDATES

    window = min(len(scored), max(limit * 3, MAX_CANDIDATES))
    head = scored[:window]
    try:
        order = rerank(query, [entry[3] for entry in head])
    except Exception as exc:
        logger.info("rerank skipped (%s)", exc)
        return scored
    if not order:
        return scored
    reordered = [head[index] for index in order if 0 <= index < len(head)]
    if len(reordered) != len(head):
        return scored
    return reordered + scored[window:]


def _balanced_selection(scored, limit: int):
    """Keeps both kinds of answer present.

    Products and content pages are ranked against each other by one score, so a
    question like "how do I fit this lock" can fill every slot with pages and hide
    the lock itself, or the reverse. When both kinds are available, a minority kind
    is guaranteed roughly a third of the results before ranking takes the rest.
    """
    if limit <= 0 or not scored:
        return []
    by_kind = {"product": [], "page": []}
    for entry in scored:
        kind = "page" if str(entry[3].get("doc_type") or "product") in {"page", "media"} else "product"
        by_kind[kind].append(entry)
    products, pages = by_kind["product"], by_kind["page"]
    if not products or not pages:
        return scored[:limit]
    reserved = max(1, limit // 3)
    minority, majority = (pages, products) if len(pages) <= len(products) else (products, pages)
    kept = minority[:min(reserved, len(minority))]
    keep_ids = {id(entry) for entry in kept}
    for entry in scored:
        if len(kept) >= limit:
            break
        if id(entry) not in keep_ids:
            kept.append(entry)
            keep_ids.add(id(entry))
    kept.sort(key=lambda item: item[0], reverse=True)
    return kept[:limit]


def _vector_list(value: Any) -> Optional[List[float]]:
    """A stored embedding as a plain list of floats. The pgvector driver returns its
    own Vector type, which has no len(), so every later check on the row failed on it
    and took the whole ingest transaction down."""
    if value is None:
        return None
    if hasattr(value, "to_list"):
        value = value.to_list()
    elif hasattr(value, "tolist"):
        value = value.tolist()
    return [float(item) for item in value]


def _row_content_hash(row: Dict[str, Any]) -> str:
    """Identity of the text a row's embedding was built from. Pages carry the hash of
    the whole page plus their chunk index; anything else hashes its own text."""
    raw = row.get("raw_data") or {}
    if str(row.get("doc_type") or "") in {"page", "media"}:
        page_hash = str(raw.get("content_hash") or "")
        return f"{page_hash}:{raw.get('chunk', 0)}" if page_hash else ""
    name = str(row.get("product_name") or row.get("title") or "")
    desc = str(row.get("product_description") or row.get("description") or "")
    if not name and not desc:
        return ""
    return hashlib.sha256(f"{name}|{desc}".encode("utf-8")).hexdigest()


# The vector is derived from the rest of the row, so it never decides whether the row changed.
_FINGERPRINT_IGNORED = ("embedding", "embedding_model")


def _row_fingerprint(row: Dict[str, Any]) -> str:
    """Everything a row stores except its vector. Equal fingerprints mean writing the
    row again would change nothing, so an ingest leaves it -- and its updated_at -- alone.
    Unlike _row_content_hash this covers every field: a product whose price changed
    keeps its text, and its embedding, but must still be written."""
    payload = {key: value for key, value in row.items() if key not in _FINGERPRINT_IGNORED}
    text = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _ingest_doc_id(row: Dict[str, Any]) -> str:
    return str(row.get("doc_id") or "") if row.get("doc_type") in {"page", "media"} else _pg_doc_id(row)


def _media_fields(row, name):
    raw = row.get('raw_data') or {}
    inner = raw.get('raw_data') or {} if isinstance(raw, dict) else {}
    value = row.get(name) or raw.get(name) or inner.get(name) or []
    return value if isinstance(value, list) else []


def _to_product_item(
    row: Dict[str, Any],
    score: float,
    matched: Optional[List[str]] = None,
    snippet: Optional[str] = None,
) -> ProductItem:
    cat = _catalog_number(row)
    sku = str(row.get("sku") or "").strip()
    desc = str(row.get("product_description") or row.get("description") or "")
    raw_specs = row.get("specs") or row.get("specifications_text") or {}
    specs_dict = raw_specs if isinstance(raw_specs, dict) else ({"details": str(raw_specs)} if raw_specs else {})
    return ProductItem(
        doc_id=str(row.get("doc_id") or row.get("url") or ""),
        doc_type=str(row.get("doc_type")) if row.get("doc_type") in {"page", "media"} else "product",
        media=_media_fields(row, "media"), citations=_media_fields(row, "citations"),
        product_name=str(row.get("product_name") or row.get("title") or "Unnamed Product"),
        vendor=str(row.get("vendor") or "unknown"),
        catalog_number=cat or None,
        sku=sku or cat or None,
        mpn=str(row.get("mpn") or "") or None,
        gtin=str(row.get("gtin") or "") or None,
        url=str(row.get("url") or "") or None,
        image_url=str(row.get("image_url") or (row.get("image_urls") or [""])[0] or "") or None,
        description=desc or None,
        snippet=snippet if snippet is not None else (desc[:240] if desc else None),
        specs=specs_dict,
        category=str(row.get("category") or "") or None,
        score=score,
        matched_fields=matched,
    )


def _infer_company_id(products_file: Path, root: Path) -> str:
    try:
        rel = products_file.resolve().relative_to(Path(root).resolve())
        parts = rel.parts
        if "companies" in parts:
            index = parts.index("companies")
            if len(parts) > index + 2:
                return str(parts[index + 1]).strip().lower()
    except Exception:
        pass
    return ""


def _norm(val: Any) -> str:
    if isinstance(val, list):
        return " ".join(_norm(x) for x in val if x)
    if isinstance(val, dict):
        return " ".join(f"{k}:{v}" for k, v in val.items() if v)
    return str(val or "").strip()


def _tokenize(text: str) -> List[str]:
    tokens = re.findall(r"[\w\d]+", str(text or "").lower())
    return [t for t in tokens if len(t) > 1 and t not in STOPWORDS]


def _dot_product(vec_a: List[float], vec_b: List[float]) -> float:
    return sum(a * b for a, b in zip(vec_a, vec_b))


# Every products column a found row is read with; the vectors and payloads stay in the database.
PRODUCT_READ_COLUMNS = ("id, doc_id, company_id, vendor, sku, mpn, gtin, catalog_number, product_name, category, "
                        "price, price_currency, availability, url, image_url, description, specs, standards, pdf_urls, "
                        "raw_data, created_at, updated_at, embedding_model, doc_type")


def _embedding_text(doc_type: str, name: str, heading: str, description: str, category: Any, vendor: Any, specs: Any) -> str:
    """What a stored row is embedded as. A page is matched on what it says: the
    product formula repeats the name and mixes in category, vendor and specs, none of
    which a content page has, and truncates the body to 220 characters."""
    if doc_type in {"page", "media"}:
        return f"{name}. {heading}. {description}"[:2000]
    return f"{name}. {name}. {category or ''} {vendor or ''}. {description[:220]} {_norm(specs or {})[:120]}"


def _heading(row: Dict[str, Any]) -> str:
    raw = row.get("raw_data")
    return str(raw.get("heading") or "") if isinstance(raw, dict) else ""


def _index_embedding_text(row: Dict[str, Any]) -> str:
    """What the in-memory index embeds for a row. A page is its title and text; a
    product is name-forward (repeated) so its identity and type drive similarity more
    than the marketing description does."""
    vendor = str(row.get("vendor") or "unknown").lower()
    name = str(row.get("product_name") or row.get("title") or "")
    desc = str(row.get("product_description") or row.get("description") or "")
    if row.get("doc_type") in {"page", "media"}:
        return f"{name}. {desc}"[:2000]
    specs = _norm(row.get("specs") or row.get("specifications_text") or {})
    category = str(row.get("category") or row.get("product_type") or "")
    return f"{name}. {name}. {category} {vendor}. {desc[:220]} {specs[:120]}"


class InMemoryCatalogIndex:
    """Ultra-fast in-memory vector matrix and inverted index for sub-millisecond local search."""

    def __init__(self) -> None:
        self.products: List[Dict[str, Any]] = []
        self.doc_ids: List[str] = []
        self.embeddings: Any = None
        self.raw_embeddings: List[List[float]] = []
        self.inverted_index: Dict[str, Set[int]] = defaultdict(set)
        self.vendor_index: Dict[str, Set[int]] = defaultdict(set)
        self.company_index: Dict[str, Set[int]] = defaultdict(set)
        self.last_loaded_time: float = 0.0
        self.total_products: int = 0

    def clear(self) -> None:
        self.products.clear()
        self.doc_ids.clear()
        self.embeddings = None
        self.raw_embeddings.clear()
        self.inverted_index.clear()
        self.vendor_index.clear()
        self.company_index.clear()
        self.total_products = 0

    def build_from_root(self, out_root: Optional[str] = None, *, overrides: Optional[Dict[str, Path]] = None) -> int:
        root = Path(out_root or str(settings.OUT_ROOT))
        if not root.exists():
            return 0

        self.clear()
        discovered_files = list(catalog_files(root, overrides=overrides))

        all_rows = []
        all_vecs = []

        for p_file in discovered_files:
            vendor_dir = p_file.parent.name
            if vendor_dir.startswith("_"):
                continue
            inferred_company = _infer_company_id(p_file, root)

            try:
                with open(p_file, "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            row = json.loads(line)
                            row["vendor"] = str(row.get("vendor") or row.get("brand") or vendor_dir or "unknown").strip()
                            row["company_id"] = str(inferred_company or row.get("company_id") or "").strip().lower()
                            if not is_ingestible_product(row):
                                continue
                            all_rows.append(row)
                        except Exception:
                            continue
            except Exception as exc:
                logger.warning("Error reading catalog file %s: %s", p_file, exc)

        try:
            from .upload_service import load_upload_products
            all_rows.extend(row for row in load_upload_products() if is_ingestible_product(row))
        except Exception as exc:
            logger.warning("Error reading uploaded products: %s", exc)
        try:
            from .curation_service import curate_all_products
            all_rows = curate_all_products(all_rows)
        except Exception as exc:
            logger.warning("Error applying catalog corrections: %s", exc)

        all_rows = filter_ingestible(all_rows)
        from .presentation_service import pages as presentation_pages
        from .content_documents import rows_for_page
        for tenant in (Path(settings.STATE_ROOT) / 'presentations').glob('*'):
            if tenant.is_dir():
                for vendor, page in presentation_pages(tenant.name, root):
                    all_rows.extend(rows_for_page(page, company_id=tenant.name, vendor=vendor))
        from .media_service import search_rows as media_rows
        media_root = Path(settings.STATE_ROOT) / 'media'
        for tenant in media_root.glob('*'):
            if tenant.is_dir() and (tenant / 'media.sqlite3').exists():
                all_rows.extend(media_rows(tenant.name, root))
        if not all_rows:
            return 0

        fingerprint = embedding_service.fingerprint
        stale = [row for row in all_rows
                 if not row.get("embedding") or len(row["embedding"]) != embedding_service.dim
                 or row.get("embedding_model") != fingerprint]
        if stale:
            for row, vector in zip(stale, embedding_service.embed_batch([_index_embedding_text(row) for row in stale])):
                row["embedding"] = vector
                row["embedding_model"] = fingerprint

        for idx, row in enumerate(all_rows):
            doc_id = str(row.get("doc_id") or row.get("url") or f"doc_{idx}")
            vendor = str(row.get("vendor") or "unknown").lower()
            name = str(row.get("product_name") or row.get("title") or "")
            sku = str(row.get("sku") or "").strip()
            catalog_number = _catalog_number(row)
            if catalog_number and not str(row.get("catalog_number") or "").strip():
                row["catalog_number"] = catalog_number
            identity = sku or catalog_number
            desc = str(row.get("product_description") or row.get("description") or "")
            specs = _norm(row.get("specs") or row.get("specifications_text") or {})

            all_vecs.append(row["embedding"])
            self.products.append(row)
            self.doc_ids.append(doc_id)
            self.vendor_index[vendor].add(idx)
            company_id = str(row.get("company_id") or "").strip().lower()
            if company_id:
                self.company_index[company_id].add(idx)

            # Inverted index tokens
            tokens = _tokenize(f"{name} {identity} {desc} {specs} {vendor}")
            for tok in tokens:
                self.inverted_index[tok].add(idx)
            if identity:
                for clean_sku in re.findall(r"[\w\d]+", identity.lower()):
                    self.inverted_index[clean_sku].add(idx)

        self.raw_embeddings = all_vecs
        if all_vecs and HAS_NUMPY:
            self.embeddings = np.array(all_vecs, dtype=np.float32)
            norms = np.linalg.norm(self.embeddings, axis=1, keepdims=True)
            norms[norms == 0] = 1e-9
            self.embeddings = self.embeddings / norms

        self.total_products = len(self.products)
        self.last_loaded_time = time.time()
        logger.info("InMemoryCatalogIndex built with %d products in %.3fs", self.total_products, time.time() - self.last_loaded_time)
        return self.total_products

    def search(
        self,
        query: str,
        vendors: Optional[List[str]] = None,
        company_id: Optional[str] = None,
        limit: int = 10,
        include_related: bool = True,
        related_k: int = 5,
    ) -> Tuple[List[Tuple[Dict[str, Any], float, List[str]]], List[Dict[str, Any]]]:
        """Sub-millisecond vectorized vector search + fast inverted index RRF."""
        if self.total_products == 0:
            return [], []

        target_indices: Optional[Set[int]] = None
        cid = str(company_id or "").strip().lower()
        if cid:
            target_indices = set(self.company_index.get(cid, set()))
            if not target_indices:
                return [], []
        if vendors:
            vendor_indices: Set[int] = set()
            for v in vendors:
                vendor_indices.update(self.vendor_index.get(v.lower(), set()))
            target_indices = vendor_indices if target_indices is None else (target_indices & vendor_indices)
            if not target_indices:
                return [], []

        q = query.strip()
        if not q:
            # Return recent items
            slice_indices = list(target_indices or range(self.total_products))[:limit]
            results = [(self.products[i], 100.0, ["Catalog Item"]) for i in slice_indices]
            return results, []

        # Multi-Domain Intent & Symptom Reasoning
        reasoning = domain_reasoner.reason_query(q)
        expanded_terms = reasoning.expanded_keywords or []
        detected_entities = reasoning.detected_entities or []

        q_tokens = _tokenize(q)
        for term in expanded_terms:
            for tok in _tokenize(term):
                if tok not in q_tokens:
                    q_tokens.append(tok)

        # Build compound semantic query with domain expansion
        full_semantic_text = f"{q} {' '.join(detected_entities)} {' '.join(expanded_terms[:4])}".strip()
        try:
            q_vec_list = embedding_service.embed_text(full_semantic_text)
        except Exception:
            logger.warning("Embedding unavailable; using lexical catalog search")
            q_vec_list = [0.0] * embedding_service.dim

        # 1. Vector Cosine Similarities
        if HAS_NUMPY and self.embeddings is not None:
            q_vec = np.array(q_vec_list, dtype=np.float32)
            q_norm = np.linalg.norm(q_vec)
            if q_norm > 0:
                q_vec = q_vec / q_norm
            sims = np.dot(self.embeddings, q_vec)
        else:
            sims = [_dot_product(emb, q_vec_list) for emb in self.raw_embeddings]

        # 2. Text Keyword Matching
        text_scores = [0.0] * self.total_products
        matched_tokens_by_idx: Dict[int, List[str]] = defaultdict(list)

        # Direct Query tokens (weight: 2.0)
        direct_tokens = _tokenize(q)
        for tok in direct_tokens:
            posting = self.inverted_index.get(tok, set())
            for idx in posting:
                text_scores[idx] += 2.0
                matched_tokens_by_idx[idx].append(tok)

        # Domain expanded entities (weight: 1.5)
        for ent in detected_entities:
            for tok in _tokenize(ent):
                posting = self.inverted_index.get(tok, set())
                for idx in posting:
                    text_scores[idx] += 1.5
                    matched_tokens_by_idx[idx].append(f"Domain Match ({ent})")

        # General expanded tokens (weight: 0.8)
        for tok in q_tokens:
            if tok not in direct_tokens:
                posting = self.inverted_index.get(tok, set())
                for idx in posting:
                    text_scores[idx] += 0.8
                    matched_tokens_by_idx[idx].append(tok)

        # Exact / Substring SKU check
        sku_clean = re.sub(r"[^\w\d]", "", q.lower())
        if len(sku_clean) >= 3:
            for idx, p in enumerate(self.products):
                p_sku = re.sub(r"[^\w\d]", "", str(p.get("sku") or p.get("catalog_number") or p.get("mpn") or "").lower())
                if p_sku and sku_clean in p_sku:
                    text_scores[idx] += 6.0
                    matched_tokens_by_idx[idx].append("Exact SKU Match")

        # 3. Hybrid Scoring (60% Vector, 40% Text)
        valid_indices = target_indices if target_indices is not None else range(self.total_products)
        scored_items: List[Tuple[int, float]] = []

        for idx in valid_indices:
            v_sim = max(0.0, float(sims[idx]))
            t_score = float(text_scores[idx])

            combined_score = (v_sim * 0.65 + min(t_score, 4.0) / 4.0 * 0.35) * 100.0
            # Same-company rows can still rank on weak cosine. Require a lexical hit
            # or a clearly strong vector match so "Globex" does not surface Acme SKUs.
            if t_score <= 0 and v_sim < 0.38:
                continue
            if combined_score > 0.5 or t_score > 0:
                scored_items.append((idx, combined_score))

        # Sort descending
        scored_items.sort(key=lambda x: x[1], reverse=True)
        top_items = scored_items[:limit]

        final_results = []
        for idx, score in top_items:
            prod = self.products[idx]
            match_labels = []
            sim_pct = int(float(sims[idx]) * 100)
            if sim_pct > 30:
                match_labels.append(f"Vector Similarity ({sim_pct}%)")
            if matched_tokens_by_idx[idx]:
                match_labels.append(f"Matched: {', '.join(set(matched_tokens_by_idx[idx]))}")
            final_results.append((prod, round(score, 2), match_labels))

        # Related items
        related = []
        if include_related and final_results:
            top_vendor = str(final_results[0][0].get("vendor") or "").lower()
            top_doc_id = str(final_results[0][0].get("doc_id") or "")
            top_company = str(final_results[0][0].get("company_id") or "").lower()
            count = 0
            for idx in self.vendor_index.get(top_vendor, set()):
                p = self.products[idx]
                if str(p.get("doc_id") or "") == top_doc_id:
                    continue
                if top_company and str(p.get("company_id") or "").lower() != top_company:
                    continue
                related.append(p)
                count += 1
                if count >= related_k:
                    break

        return final_results, related


class SearchService:
    def __init__(self) -> None:
        self._publication_lock = threading.RLock()
        self._index_lock = threading.Lock()
        self._local_index = InMemoryCatalogIndex()

    @property
    def local_index(self) -> InMemoryCatalogIndex:
        """The in-memory catalog, which answers when PostgreSQL cannot. It is built on
        first use rather than at import: with the database up nothing reads it, and
        building it meant embedding rows before the server could start."""
        self._ensure_index_loaded()
        return self._local_index

    @local_index.setter
    def local_index(self, index: InMemoryCatalogIndex) -> None:
        self._local_index = index

    def _ensure_index_loaded(self) -> None:
        if self._local_index.total_products:
            return
        # One build at a time, into a replacement: a reader never sees a half-built index.
        with self._index_lock:
            if not self._local_index.total_products:
                replacement = InMemoryCatalogIndex()
                replacement.build_from_root()
                self._local_index = replacement

    def _index_in_use(self) -> bool:
        """Whether the in-memory index has been built. When it has not, a publish has
        nothing to refresh: the first reader builds it from the published catalog."""
        return bool(getattr(self._local_index, "total_products", 0))

    def reload_index(self) -> int:
        replacement = InMemoryCatalogIndex()
        count = replacement.build_from_root()
        self.local_index = replacement
        return count

    def _generate_snippet(self, description: str, query: str, max_len: int = 240) -> str:
        body = re.sub(r"\s+", " ", str(description or "")).strip()
        if not body:
            return ""
        if len(body) <= max_len:
            return body

        q = query.lower().strip()
        if not q:
            return body[:max_len - 3] + "..."

        idx = body.lower().find(q)
        if idx < 0:
            tokens = _tokenize(q)
            for t in tokens:
                idx = body.lower().find(t)
                if idx >= 0:
                    break

        if idx < 0:
            return body[:max_len - 3] + "..."

        half = max_len // 2
        start = max(0, idx - half)
        end = min(len(body), start + max_len)
        snippet = body[start:end]
        if start > 0:
            snippet = "..." + snippet
        if end < len(body):
            snippet = snippet + "..."
        return snippet

    def ingest_from_out(self, out_root: Optional[str] = None, company_id: Optional[str] = None, *, refresh_local: bool = True, publication_version: Optional[str] = None) -> Dict[str, Any]:
        root = out_root or str(settings.OUT_ROOT)
        if not os.path.exists(root):
            return {"ok": False, "ingested": 0, "error": f"Path not found: {root}"}

        all_rows = []
        errors = []
        cid = str(company_id or "").strip().lower()
        root_path = Path(root)

        discovered_files = list(catalog_files(root_path, cid or None))

        for products_file_path in discovered_files:
            vendor_dir = products_file_path.parent.name
            if vendor_dir.startswith("_"):
                continue

            batch_rows = []
            try:
                with open(products_file_path, "r", encoding="utf-8") as f:
                    for line_number, line in enumerate(f, 1):
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            row = json.loads(line)
                            if not isinstance(row, dict):
                                raise ValueError("Product must be an object")
                            row["vendor"] = str(row.get("vendor") or vendor_dir)
                            batch_rows.append(row)
                        except (ValueError, TypeError) as exc:
                            errors.append(f"{vendor_dir}/products.jsonl:{line_number}: {exc}")

                inferred = cid or _infer_company_id(products_file_path, root_path)
                batch_rows = filter_ingestible(batch_rows, company_id=inferred)
                all_rows.extend(batch_rows)
            except Exception as exc:
                logger.error("Failed to ingest %s: %s (catalog files left in place)", products_file_path, exc)
                errors.append(f"{vendor_dir}: {exc}")

        # Uploaded files are kept outside the crawl runs (see upload_service), so every
        # company ingest -- a crawl publish or an upload -- adds them from there.
        from .upload_service import load_upload_products, upload_page_files
        from .curation_service import curate_products, load as load_curation, page_curator
        # What the operator removed or corrected by hand outlasts every re-crawl.
        curation = load_curation(cid) if cid else None
        if cid:
            all_rows.extend(load_upload_products(cid))
            all_rows = curate_products(curation, all_rows)
            all_rows = filter_ingestible(all_rows, company_id=cid)

        # Content pages are ingested in the same call as products, never separately:
        # a company ingest replaces every row for the tenant, so pages loaded on
        # their own would be deleted by the next catalog ingest.
        from .content_documents import collect_page_rows, drop_repeated_sections
        page_rows, page_errors = collect_page_rows(root_path, cid or None, dedupe=False,
                                                   extra_files=upload_page_files(cid) if cid else None,
                                                   curate=page_curator(curation))
        page_rows, repeated_sections = drop_repeated_sections(page_rows)
        errors.extend(page_errors)
        product_count = len(all_rows)
        from .media_service import search_rows as collect_media_rows
        media_rows = collect_media_rows(cid, root_path) if cid else []
        all_rows = all_rows + page_rows + media_rows

        result = {"ok": False, "ingested": 0, "candidate_products": product_count,
                  "candidate_pages": len(page_rows), "candidate_media": len(media_rows), "repeated_sections_dropped": repeated_sections,
                  "vendors": sorted({str(row.get("vendor") or "unknown") for row in all_rows}),
                  "in_memory_index_size": self._local_index.total_products, "pgvector_active": False}
        if errors:
            return {**result, "error": "; ".join(errors[:5]), "errors": errors, "rejected": len(errors)}
        if not all_rows:
            return {**result, "error": "No valid products or pages to ingest"}
        is_pg_ready = db_manager.is_connected() or db_manager.connect()
        if not is_pg_ready:
            return {**result, "error": "PostgreSQL is unavailable; previous searchable catalog was preserved"}
        try:
            count = self.ingest_products(all_rows, is_pg_ready=True, replace_company=cid or None,
                                         publication_version=publication_version)
        except Exception as exc:
            logger.error("Catalog transaction failed: %s", exc)
            return {**result, "pgvector_active": True, "error": str(exc)}
        if count != len(all_rows):
            return {**result, "pgvector_active": True, "ingested": count, "error": "Incomplete catalog ingestion"}
        result.update(ok=True, ingested=count, pgvector_active=True,
                      changes={**(getattr(self, "last_ingest_changes", None) or {}),
                               "repeated_sections_dropped": repeated_sections})
        if refresh_local and self._index_in_use():
            try:
                replacement = InMemoryCatalogIndex()
                replacement.build_from_root(root)
                self.local_index = replacement
                result["in_memory_index_size"] = replacement.total_products
            except Exception as exc:
                logger.error("In-memory index rebuild failed: %s", exc)
                result["warning"] = f"Local index refresh failed: {exc}"
        return result

    def _reusable_embeddings(self, rows, replace_company, fingerprint):
        """Stored embeddings for the rows about to be written, keyed by doc_id, as
        (content_hash, embedding). Only rows embedded with the current model qualify:
        a vector from another model is not comparable with today's queries."""
        wanted = [str(row.get("doc_id") or "") for row in rows if row.get("doc_id")]
        if not wanted:
            return {}
        found = {}
        try:
            with db_manager.get_connection() as conn, conn.cursor() as cur:
                cur.execute(
                    """SELECT doc_id, doc_type, product_name, description, embedding, raw_data
                       FROM products
                       WHERE doc_id = ANY(%s) AND embedding_model = %s
                         AND (%s = '' OR company_id = %s)""",
                    (wanted, fingerprint, replace_company or "", replace_company or ""),
                )
                for record in cur.fetchall():
                    embedding = record.get("embedding")
                    if embedding is None:
                        continue
                    # raw_data holds the whole row as it was ingested, so a page's
                    # own metadata sits one level in under its own "raw_data" key.
                    payload = record.get("raw_data") or {}
                    if not isinstance(payload, dict):
                        payload = {}
                    inner = payload.get("raw_data")
                    stored = {
                        "doc_type": record.get("doc_type"),
                        "product_name": record.get("product_name"),
                        "description": record.get("description"),
                        "raw_data": inner if isinstance(inner, dict) else payload,
                    }
                    found[str(record["doc_id"])] = (_row_content_hash(stored), _vector_list(embedding))
        except Exception as exc:
            # Never let this stop an ingest; the cost is only that everything is
            # embedded again, which is what happened before this existed.
            logger.warning("Could not read stored embeddings for reuse: %s", exc)
            return {}
        return found

    def ingest_products(self, rows: List[Dict[str, Any]], is_pg_ready: bool = False, *, replace_company: Optional[str] = None, publication_version: Optional[str] = None) -> int:
        if not rows:
            return 0

        if not is_pg_ready:
            return 0
        fingerprint = embedding_service.fingerprint
        # Re-crawling a knowledge base usually finds most pages unchanged, but every
        # row arrives without an embedding and would be re-embedded from scratch.
        # Embedding is the expensive part of an ingest, so reuse the stored vector
        # whenever the text behind it is byte-for-byte the same.
        reusable = self._reusable_embeddings(rows, replace_company, fingerprint)
        reused = 0
        for row in rows:
            if not row.get("embedding"):
                cached = reusable.get(str(row.get("doc_id") or ""))
                if cached is not None and cached[0] and cached[0] == _row_content_hash(row):
                    row["embedding"] = cached[1]
                    row["embedding_model"] = fingerprint
                    reused += 1
            emb = row.get("embedding")
            if row.get("embedding_model") != fingerprint or not emb or len(emb) != settings.VECTOR_DIM:
                full_text = _embedding_text(
                    str(row.get("doc_type") or "product"),
                    str(row.get("product_name") or row.get("title") or ""),
                    _heading(row),
                    str(row.get("product_description") or row.get("description") or ""),
                    row.get("category"), row.get("vendor"), row.get("specs"))
                row["embedding"] = embedding_service.embed_text(full_text)
                row["embedding_model"] = fingerprint
        if reused:
            logger.info("Reused %d/%d stored embeddings; only changed rows were embedded", reused, len(rows))
        self.last_ingest_changes = None
        changes = {"unchanged": 0, "updated": 0, "added": 0, "removed": 0}
        if is_pg_ready:
            try:
                with db_manager.get_connection() as conn, conn.transaction():
                    with conn.cursor() as cur:
                        stored: Dict[str, str] = {}
                        if replace_company:
                            if any(str(row.get("company_id") or "").lower() != replace_company for row in rows):
                                raise ValueError("Cross-company rows cannot be ingested")
                            stored = self._stored_fingerprints(cur, replace_company, fingerprint)
                            wanted_ids = list(dict.fromkeys(_ingest_doc_id(row) for row in rows))
                            # Only what the new crawl no longer has is deleted. Everything
                            # else is compared below, and unchanged rows are not touched.
                            cur.execute("DELETE FROM products WHERE company_id = %s AND NOT (doc_id = ANY(%s))",
                                        (replace_company, wanted_ids))
                            changes["removed"] = len(set(stored) - set(wanted_ids))
                        insert_sql = """
                        INSERT INTO products (
                            doc_id, company_id, vendor, product_name, sku, mpn, gtin,
                            catalog_number, price, price_currency, availability,
                            url, image_url, description, specs, category,
                            pdf_urls, embedding, embedding_model, raw_data, doc_type, updated_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                        ON CONFLICT (doc_id) DO UPDATE SET
                            company_id = EXCLUDED.company_id,
                            doc_type = EXCLUDED.doc_type,
                            product_name = EXCLUDED.product_name,
                            sku = EXCLUDED.sku,
                            mpn = EXCLUDED.mpn,
                            catalog_number = EXCLUDED.catalog_number,
                            price = EXCLUDED.price,
                            price_currency = EXCLUDED.price_currency,
                            availability = EXCLUDED.availability,
                            url = EXCLUDED.url,
                            image_url = EXCLUDED.image_url,
                            description = EXCLUDED.description,
                            specs = EXCLUDED.specs,
                            category = EXCLUDED.category,
                            pdf_urls = EXCLUDED.pdf_urls,
                            embedding = EXCLUDED.embedding,
                            embedding_model = EXCLUDED.embedding_model,
                            raw_data = EXCLUDED.raw_data,
                            updated_at = NOW();
                        """
                        for row in rows:
                            try:
                                doc_id = _ingest_doc_id(row)
                                if not doc_id:
                                    raise ValueError("Product has no persistent source identity")
                                if replace_company:
                                    previous = stored.get(doc_id)
                                    if previous and previous == _row_fingerprint(row):
                                        changes["unchanged"] += 1
                                        continue
                                    changes["updated" if doc_id in stored else "added"] += 1

                                vendor = _clip(row.get("vendor") or "unknown", 100)
                                row_company = _clip(str(row.get("company_id") or "").strip().lower(), 100)
                                name = str(row.get("product_name") or row.get("title") or "")
                                sku = _clip(row.get("sku") or "", 100)
                                mpn = _clip(row.get("mpn") or "", 100)
                                gtin = _clip(row.get("gtin") or "", 32)
                                cat_num = _clip(_catalog_number(row), 120)
                                price = _pg_price(row.get("price"))
                                curr = _clip(row.get("price_currency") or "ILS", 12)
                                avail = _clip(row.get("availability") or "In Stock", 120)
                                url = str(row.get("url") or "")
                                img = str(row.get("image_url") or (row.get("image_urls") or [""])[0] or "")
                                desc = str(row.get("product_description") or row.get("description") or "")
                                specs = row.get("specs") or row.get("specifications_text") or {}
                                if isinstance(specs, str):
                                    specs = {"details": specs}
                                cat = _clip(row.get("category") or "", 255)

                                doc_type = str(row.get("doc_type")) if row.get("doc_type") in {"page", "media"} else "product"
                                emb = row.get("embedding")
                                if not emb or len(emb) != settings.VECTOR_DIM:
                                    emb = embedding_service.embed_text(_embedding_text(doc_type, name, _heading(row), desc, cat, vendor, specs))

                                cur.execute(
                                    insert_sql,
                                    (
                                        doc_id, row_company, vendor, name, sku, mpn, gtin,
                                        cat_num, price, curr, avail,
                                        url, img, desc, json.dumps(specs), cat,
                                        row.get("pdf_urls") or [],
                                        emb,
                                        fingerprint,
                                        json.dumps(row, default=str),
                                        doc_type,
                                    )
                                )
                            except Exception as row_exc:
                                raise ValueError(f"Product ingestion failed for {_pg_doc_id(row)[:80]}: {row_exc}") from row_exc
                        if publication_version:
                            self._ensure_publication_table(cur)
                            cur.execute("""INSERT INTO catalog_publications (company_id, version, products)
                                           VALUES (%s, %s, %s) ON CONFLICT (company_id) DO UPDATE
                                           SET version = EXCLUDED.version, products = EXCLUDED.products""",
                                        (replace_company, publication_version, len(rows)))
            except Exception as exc:
                logger.error("PGVector batch insert error: %s", exc)
                raise
            if replace_company:
                self.last_ingest_changes = changes
                logger.info("Ingest %s: %d unchanged, %d updated, %d added, %d removed", replace_company,
                            changes["unchanged"], changes["updated"], changes["added"], changes["removed"])

        return len(rows)

    def warm_company_words(self) -> None:
        """Builds each company's word lists before the first question needs them: for
        ronlight's 11,500 pages the Hebrew list takes about 3 seconds."""
        if not (db_manager.is_connected() or db_manager.connect()):
            return
        with db_manager.get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT DISTINCT company_id FROM products WHERE company_id <> ''")
            companies = [r["company_id"] for r in cur.fetchall()]
        for company_id in companies:
            _hebrew_words(company_id)
            _catalog_names(company_id)

    def refresh_stale_embeddings(self, *, batch_size: int = 128, pause: float = 0.05) -> int:
        """Embeds again every row stored with another embedding model. Search compares
        only vectors of the current model, so such a row was invisible to the semantic
        half of search until its company published again: gamida's whole catalog, stored
        before the model was recorded, went without it for weeks. Runs in the background
        after start-up; a row an ingest rewrites meanwhile is left to the ingest."""
        fingerprint = embedding_service.fingerprint
        if fingerprint.startswith("hash:"):
            # The model did not load. Never replace real vectors with the offline fallback.
            return 0
        if not (db_manager.is_connected() or db_manager.connect()):
            return 0
        done, last_id = 0, 0
        while True:
            with db_manager.get_connection() as conn, conn.cursor() as cur:
                cur.execute("""SELECT id, doc_type, product_name, description, category, vendor, specs,
                                      raw_data -> 'raw_data' ->> 'heading' AS heading
                               FROM products WHERE embedding_model <> %s AND id > %s ORDER BY id LIMIT %s""",
                            (fingerprint, last_id, batch_size))
                records = cur.fetchall()
            if not records:
                break
            last_id = records[-1]["id"]
            vectors = embedding_service.embed_batch([
                _embedding_text(str(r.get("doc_type") or "product"), str(r.get("product_name") or ""),
                                str(r.get("heading") or ""), str(r.get("description") or ""),
                                r.get("category"), r.get("vendor"), r.get("specs"))
                for r in records])
            with db_manager.get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.executemany("UPDATE products SET embedding = %s, embedding_model = %s WHERE id = %s AND embedding_model <> %s",
                                [(vector, fingerprint, r["id"], fingerprint) for r, vector in zip(records, vectors)])
            done += len(records)
            time.sleep(pause)
        if done:
            logger.info("Embedded %d rows again that were stored with another embedding model", done)
        return done

    @staticmethod
    def _stored_fingerprints(cur: Any, company_id: str, model: str) -> Dict[str, str]:
        """doc_id -> fingerprint of every row the company has stored. A row embedded
        with another model gets an empty fingerprint, so it is written again."""
        # The vector is left out in SQL: it is most of a row's size and not compared.
        cur.execute("""SELECT doc_id, embedding_model, raw_data - 'embedding' - 'embedding_model' AS raw_data
                       FROM products WHERE company_id = %s""", (company_id,))
        found: Dict[str, str] = {}
        for record in cur.fetchall() or []:
            payload = record.get("raw_data")
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except ValueError:
                    payload = None
            same_model = record.get("embedding_model") == model and isinstance(payload, dict)
            found[str(record.get("doc_id"))] = _row_fingerprint(payload) if same_model else ""
        return found

    @staticmethod
    def _ensure_publication_table(cur: Any) -> None:
        cur.execute("""CREATE TABLE IF NOT EXISTS catalog_publications (
                       company_id VARCHAR(100) PRIMARY KEY, version TEXT NOT NULL,
                       products INTEGER NOT NULL)""")

    def _committed_publication(self, cid: str) -> Optional[Dict[str, Any]]:
        with db_manager.get_connection() as conn:
            with conn.cursor() as cur:
                self._ensure_publication_table(cur)
                cur.execute("SELECT version, products FROM catalog_publications WHERE company_id = %s", (cid,))
                return cur.fetchone()

    def _activate_publication(self, cid: str, run_root: str, products: int) -> Dict[str, Any]:
        replacement = None
        if self._index_in_use():
            replacement = InMemoryCatalogIndex()
            replacement.build_from_root(str(settings.OUT_ROOT), overrides={cid: Path(run_root) / "companies" / cid})
        # Readers continue on the old catalog while the replacement is built.
        with catalog_write():
            manifest = publish_run(settings.OUT_ROOT, cid, run_root, products=products)
            finish_publication(settings.OUT_ROOT, cid)
            if replacement is not None:
                self.local_index = replacement
        return manifest

    def publish_catalog(self, cid: str, run_root: str) -> Dict[str, Any]:
        from .crawler_process import crawler_lease

        with self._publication_lock, crawler_lease(Path(settings.STATE_ROOT) / "catalog-publication.lock"):
            with catalog_write():
                journal = begin_publication(settings.OUT_ROOT, cid, run_root)
            committed = None
            result = self.ingest_from_out(run_root, cid, refresh_local=False, publication_version=journal["version"])
            if not result.get("ok"):
                try:
                    committed = self._committed_publication(cid)
                    if not committed or committed.get("version") != journal["version"]:
                        with catalog_write():
                            abort_publication(settings.OUT_ROOT, cid)
                        return result
                except Exception:
                    # A lost commit acknowledgement is resolved from the durable DB marker.
                    return {**result, "publication_pending": True}
            try:
                count = int(result.get("ingested") or (committed or {}).get("products") or 0)
                manifest = self._activate_publication(cid, run_root, count)
                return {**result, "ok": True, "error": None, "ingested": count, "catalog_version": manifest["version"]}
            except Exception as exc:
                return {**result, "ok": False, "publication_pending": True,
                        "error": f"Catalog activation needs recovery: {exc}"}

    def recover_publications(self) -> List[Dict[str, Any]]:
        from .crawler_process import crawler_lease

        recovered = []
        with self._publication_lock, crawler_lease(Path(settings.STATE_ROOT) / "catalog-publication.lock"):
            for path in (Path(settings.OUT_ROOT) / "_publishing").glob("*.json"):
                cid = path.stem
                try:
                    journal = publication_journal(settings.OUT_ROOT, cid)
                    committed = self._committed_publication(cid)
                    if committed and committed.get("version") == journal.get("version"):
                        manifest = self._activate_publication(cid, journal["run_root"], int(committed["products"]))
                        recovered.append({"company_id": cid, "ok": True, "ingested": committed["products"],
                                          "catalog_version": manifest["version"]})
                    else:
                        with catalog_write():
                            abort_publication(settings.OUT_ROOT, cid)
                        recovered.append({"company_id": cid, "ok": False, "error": "Uncommitted catalog publication was rolled back"})
                except Exception as exc:
                    logger.warning("Publication recovery pending for %s: %s", cid, exc)
        return recovered

    @within(lambda: settings.SEARCH_DEADLINE_SECONDS)
    @measure_search
    @learning_context
    @catalog_reader
    def search(self, req: SearchRequest, allowed_vendors: Optional[List[str]] = None) -> SearchResponse:
        q = (req.query or req.q or "").strip()
        limit = max(1, min(req.limit, 100))
        company_id = str(req.company_id or "").strip().lower()
        brand_vendors = list(req.vendors or [])
        if req.brand_hint and not brand_vendors:
            brand_vendors = [str(req.brand_hint)]
        if company_id:
            target_vendors = brand_vendors
        else:
            target_vendors = brand_vendors or list(allowed_vendors or [])

        doc_type = str(req.doc_type or "").strip().lower()
        if company_id:
            # A company that keeps only one kind of data answers only from that kind,
            # whatever the caller asked for -- rows of a switched-off kind may still
            # sit in the database from before the switch.
            from .company_service import company_service, doc_types_for
            allowed = doc_types_for(company_service.company_data_types(company_id))
            if len(allowed) == 1:
                if doc_type and doc_type not in {allowed[0], 'media', 'page'}:
                    doc_type = allowed[0]
                from .index_service import index_service
                source_names = [i['name'] for i in index_service.get_indexes(company_id)
                                if i['kind'] in company_service.company_data_types(company_id)]
                if source_names:
                    selected_names = {v.lower() for v in target_vendors} if target_vendors else None
                    target_vendors = [v for v in source_names if selected_names is None or v.lower() in selected_names]
                    if not target_vendors:
                        return SearchResponse(query=q)
                else:
                    doc_type = allowed[0]

        is_pg_ready = not publication_pending(settings.OUT_ROOT, company_id) and (db_manager.is_connected() or db_manager.connect())
        if req.require_vector and not is_pg_ready:
            raise RuntimeError("PGVector search is unavailable")

        exact = self._exact_catalog_search(q, target_vendors, company_id, limit, is_pg_ready) if q and doc_type not in {"page", "media"} else None
        if exact is not None:
            return exact
        # A question that names a catalog number ("מנעול 1630MDRED") gets that product
        # first. The number alone was found; inside a sentence it scored as one word
        # among many and lost to every other padlock.
        named: List[ProductItem] = []
        if q and doc_type not in {"page", "media"}:
            for code in _catalog_numbers_in(q):
                found = self._exact_catalog_search(code, target_vendors, company_id, limit, is_pg_ready)
                if found is not None:
                    named.extend(item for item in found.results if item.doc_id not in {n.doc_id for n in named})

        def _dispatch() -> SearchResponse:
            if is_pg_ready and q:
                found = self._pgvector_hybrid_search(q, target_vendors, limit, req.include_related, req.related_k,
                                                    company_id=company_id, doc_type=doc_type,
                                                    **({"require_vector": True} if req.require_vector else {}))
            elif is_pg_ready and not q:
                found = self._pgvector_recent_products(target_vendors, limit, company_id=company_id)
            else:
                found = self._fast_inmemory_search(q, target_vendors, limit, req.include_related, req.related_k, company_id=company_id)
            from .media_service import filter_response
            return filter_response(found, company_id, doc_type)

        response = _dispatch()

        # Smart, self-improving layer: the first time we see a Hebrew query whose
        # results look weak OR mis-ranked (an accessory on top when the user did not
        # ask for one), ask the online model (Gemini) to understand it, TEACH our
        # system (persist the terms + intent), and re-run. Every later time the same
        # query resolves from our own learned memory with no online call.
        from .search_quality import evaluating
        if q and not evaluating.get() and getattr(settings, "GEMINI_QUERY_FALLBACK", True) and enough_for(ONLINE_STEP_SECONDS):
            has_hebrew = bool(re.search(r"[֐-׿]", q))
            q_key = _normalize_query_key(q)
            if has_hebrew and q_key not in _load_learned():
                top = response.results[0].score if response.results else 0.0
                top_name = (response.results[0].product_name or "").lower() if response.results else ""
                top_is_accessory = bool(_ACCESSORY_RE.search(top_name)) and not _query_wants_accessory(q, _expand_english_terms(q))
                if (not response.results) or top < settings.GEMINI_FALLBACK_MIN_SCORE or top_is_accessory:
                    understanding = learn_once(q, _gemini_understand)
                    # Only persist a real understanding; a transient online failure is
                    # left uncached so it can be learned on a later attempt.
                    if understanding is not None:
                        _save_learned(q_key, understanding)
                        if understanding.get("terms") and enough_for(RETRY_SECONDS):
                            retry = _dispatch()
                            if retry.results:
                                return _named_first(named, retry, limit)
        return _named_first(named, response, limit)

    def _exact_catalog_search(self, query, vendors, company_id, limit, pg_ready):
        if not _is_plausible_catalog_number(query):
            return None
        rows = []
        if pg_ready:
            try:
                with db_manager.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            f"SELECT {PRODUCT_READ_COLUMNS} FROM products WHERE (%s = '' OR company_id = %s) "
                            "AND (%s::text[] IS NULL OR vendor = ANY(%s::text[])) "
                            "AND (lower(catalog_number) = lower(%s) OR lower(sku) = lower(%s) OR lower(mpn) = lower(%s)) LIMIT %s",
                            (company_id, company_id, vendors or None, vendors or None, query, query, query, limit),
                        )
                        rows = cur.fetchall()
            except Exception:
                pg_ready = False
        if not pg_ready:
            self._ensure_index_loaded()
            allowed = {v.lower() for v in vendors}
            rows = [row for row in self.local_index.products if
                    (not company_id or row.get("company_id") == company_id) and
                    (not allowed or str(row.get("vendor") or "").lower() in allowed) and
                    any(str(row.get(k) or "").lower() == query.lower() for k in ("catalog_number", "sku", "mpn"))][:limit]
        if not rows:
            return None
        products = [_to_product_item(row, 100.0, ["Exact Catalog Match"]) for row in rows]
        return SearchResponse(results=products, count=len(products), total=len(products), query=query, vendors_searched=vendors)

    def _pgvector_hybrid_search(
        self,
        query: str,
        vendors: List[str],
        limit: int,
        include_related: bool,
        related_k: int,
        company_id: str = "",
        doc_type: str = "",
        require_vector: bool = False,
    ) -> SearchResponse:
        # Cross-lingual: expand Hebrew terms to English so Hebrew queries match
        # English catalogs via full-text (and augment the embedding text too).
        english_terms = _expand_english_terms(query)
        spelled = _spelled_names(query, company_id)
        english_terms = english_terms + [term for term in spelled if term not in english_terms]
        augmented = (str(query or "") + " " + " ".join(english_terms)).strip()
        try:
            query_embedding = embedding_service.embed_text(augmented)
        except Exception:
            if require_vector:
                raise RuntimeError("Query embedding is unavailable")
            return self._fast_inmemory_search(query, vendors, limit, include_related, related_k, company_id=company_id)
        ts_query = _build_or_tsquery(query, english_terms) or "zzzznomatchzzzz"
        vendor_filter = vendors if vendors else None
        company_filter = company_id or ""
        doc_type_filter = doc_type if doc_type in {"product", "page", "media"} else ""

        # Each half is its own top-k: an ORDER BY ... LIMIT that the vector index can
        # serve, numbered afterwards. The window function beside a bare LIMIT used to
        # decide which rows survived by accident, and the index then gave at most
        # ef_search (40) rows *before* the company filter -- for a company with 5% of
        # the rows, almost none.
        sql = """
        WITH semantic_search AS (
            SELECT *, 1 - distance AS vector_similarity, ROW_NUMBER() OVER (ORDER BY distance) AS rank_semantic
            FROM (
                SELECT id, doc_id, product_name, vendor, sku, mpn, catalog_number, url, image_url, description, specs, category, doc_type, raw_data,
                       embedding <=> %s::vector AS distance
                FROM products
                WHERE (%s::text[] IS NULL OR vendor = ANY(%s::text[]))
                  AND (%s = '' OR company_id = %s)
                  AND (%s = '' OR doc_type = %s)
                  AND embedding_model = %s
                ORDER BY embedding <=> %s::vector
                LIMIT %s
            ) nearest
        ),
        text_search AS (
            SELECT *, ROW_NUMBER() OVER (ORDER BY text_rank DESC) AS rank_text
            FROM (
                SELECT id, doc_id, product_name, vendor, sku, mpn, catalog_number, url, image_url, description, specs, category, doc_type, raw_data,
                       ts_rank_cd(tsv_content, to_tsquery('english', %s)) AS text_rank
                FROM products
                WHERE tsv_content @@ to_tsquery('english', %s)
                  AND (%s::text[] IS NULL OR vendor = ANY(%s::text[]))
                  AND (%s = '' OR company_id = %s)
                  AND (%s = '' OR doc_type = %s)
                ORDER BY text_rank DESC, id
                LIMIT %s
            ) matching
        )
        SELECT 
            coalesce(s.id, t.id) AS id,
            coalesce(s.doc_id, t.doc_id) AS doc_id,
            coalesce(s.product_name, t.product_name) AS product_name,
            coalesce(s.vendor, t.vendor) AS vendor,
            coalesce(s.sku, t.sku) AS sku,
            coalesce(s.mpn, t.mpn) AS mpn,
            coalesce(s.catalog_number, t.catalog_number) AS catalog_number,
            coalesce(s.url, t.url) AS url,
            coalesce(s.image_url, t.image_url) AS image_url,
            coalesce(s.description, t.description) AS description,
            coalesce(s.specs, t.specs) AS specs,
            coalesce(s.category, t.category) AS category,
            coalesce(s.doc_type, t.doc_type) AS doc_type,
            coalesce(s.raw_data, t.raw_data) AS raw_data,
            coalesce(s.vector_similarity, 0.0) AS vector_similarity,
            coalesce(t.text_rank, 0.0) AS text_rank,
            (coalesce(1.0 / (60 + s.rank_semantic), 0.0) + coalesce(1.0 / (60 + t.rank_text), 0.0)) AS rrf_score
        FROM semantic_search s
        FULL OUTER JOIN text_search t ON s.id = t.id
        ORDER BY rrf_score DESC, coalesce(s.id, t.id)
        LIMIT %s;
        """
        candidates = max(limit, limit * 4, settings.CANDIDATE_BUDGET) if settings.CANDIDATE_BUDGET else limit
        per_half = max(60, candidates)

        results: List[ProductItem] = []
        try:
            with db_manager.get_connection() as conn, conn.transaction():
                with conn.cursor() as cur:
                    # Filtered nearest-neighbour search: keep walking the index until the
                    # filtered rows fill the limit (pgvector 0.8), from a wider start.
                    cur.execute("SELECT set_config('hnsw.iterative_scan', 'relaxed_order', true), "
                                "set_config('hnsw.ef_search', '100', true)")
                    _limit_statements(cur)
                    cur.execute(
                        sql,
                        (
                            query_embedding, vendor_filter, vendor_filter, company_filter, company_filter,
                            doc_type_filter, doc_type_filter, embedding_service.fingerprint, query_embedding, per_half,
                            ts_query, ts_query, vendor_filter, vendor_filter, company_filter, company_filter,
                            doc_type_filter, doc_type_filter, per_half,
                            candidates,
                        )
                    )
                    rows = cur.fetchall()
                    word_groups = _hebrew_word_groups(query)
                    word_queries = _glued_word_queries(company_filter, word_groups) if word_groups and company_filter else []
                    if word_queries:
                        # Hebrew glues prefixes onto words ("לסטרימר", "באפל"), and the
                        # text index only matches from the start of a word, so it misses
                        # pages that plainly contain the word. Add the tenant's rows that
                        # do, most matched words first. Asked of the text index with the
                        # prefixes spelled out: a LIKE over every page's full text took
                        # about 3 of ronlight's 3.5 seconds per question.
                        # Each word is looked up in the index on its own and only row ids are
                        # counted, so no page's text is read; the full rows are read for the
                        # 120 kept.
                        one_word = """SELECT id FROM products
                                      WHERE company_id = %s AND (%s = '' OR doc_type = %s)
                                        AND (%s::text[] IS NULL OR vendor = ANY(%s::text[]))
                                        AND embedding_model = %s AND tsv_content @@ to_tsquery('english', %s)"""
                        word_params = []
                        for word_query in word_queries:
                            word_params += [company_filter, doc_type_filter, doc_type_filter, vendor_filter, vendor_filter,
                                            embedding_service.fingerprint, word_query]
                        known = {r.get("id") for r in rows}
                        _limit_statements(cur)
                        cur.execute(
                            f"""WITH matched AS (
                                    SELECT id, count(*) AS words FROM ({" UNION ALL ".join([one_word] * len(word_queries))}) hit
                                    GROUP BY id
                                ),
                                best AS (
                                    SELECT p.id, m.words, p.embedding <=> %s::vector AS distance
                                    FROM matched m JOIN products p ON p.id = m.id
                                    ORDER BY m.words DESC, distance, p.id
                                    LIMIT 120
                                )
                                SELECT p.id, p.doc_id, p.product_name, p.vendor, p.sku, p.mpn, p.catalog_number, p.url, p.image_url,
                                       p.description, p.specs, p.category, p.doc_type, p.raw_data,
                                       1 - b.distance AS vector_similarity, 0.0 AS text_rank
                                FROM best b JOIN products p ON p.id = b.id
                                ORDER BY b.words DESC, b.distance, p.id""",
                            (*word_params, query_embedding),
                        )
                        rows = list(rows) + [r for r in cur.fetchall() if r.get("id") not in known]
                    # Terms that signal the intended product (query + English expansion).
                    boost_terms = {t for t in re.findall(r"[a-z0-9]+", (query + " " + " ".join(english_terms)).lower())
                                   if t not in STOPWORDS and len(t) > 1 and not t.isdigit()} | set(spelled)
                    # A model number counts only as a whole word of the name: "quatix 7"
                    # is not "quatix 6", and "Forerunner 70" is not "Forerunner 970".
                    model_numbers = set(re.findall(r"\d+", query))
                    named_models = _named_models(query, company_id) if model_numbers else []
                    wants_accessory = _query_wants_accessory(query, english_terms)
                    coverage_of = _hebrew_coverage(query, rows)
                    scored = []
                    for r in rows:
                        sim = float(r.get("vector_similarity") or 0.0)
                        txt = float(r.get("text_rank") or 0.0)
                        coverage = coverage_of(r)
                        if txt <= 0 and coverage < 0.3 and sim < 0.34:
                            continue
                        if str(r.get("doc_type") or "") in {"page", "media"}:
                            # A long legal page contains every word of any question; a
                            # short answer that contains them says far more.
                            shortness = min(1.0, (1200.0 / max(len(str(r.get("description") or "")), 1200)) ** 0.5)
                            txt *= shortness
                            coverage *= shortness
                        name = str(r.get("product_name") or "").lower()
                        # Reward the query's terms appearing in the product NAME (identity),
                        # and lightly demote accessories/consumables so the main product wins.
                        name_hits = sum(1 for t in boost_terms if t in name)
                        if model_numbers:
                            name_hits += len(model_numbers & set(re.findall(r"\d+", name)))
                        name_boost = min(0.22, 0.08 * name_hits)
                        base = sim * 0.72 + min(txt, 1.0) * 0.28 + name_boost + 0.3 * coverage
                        # Demote accessories/consumables multiplicatively (scales with the
                        # score) so a main product outranks even a highly-similar spare part —
                        # unless the user (per learned intent) actually wants an accessory.
                        is_accessory = bool(_ACCESSORY_RE.search(name)) and not wants_accessory
                        final = base * 0.45 if is_accessory else base
                        if named_models and _other_model(name, named_models):
                            final *= 0.75
                        scored.append((final, sim, txt, r))

                    scored.sort(key=lambda x: x[0], reverse=True)
                    if not scored and rows:
                        # Nothing cleared the bar. A question can share no indexed word
                        # with the page that answers it, so offer the closest few
                        # passages rather than an empty answer -- but only when they
                        # are close to each other and not merely the least bad.
                        best = max(float(r.get("vector_similarity") or 0.0) for r in rows)
                        if best >= 0.2:
                            scored = sorted(
                                ((float(r.get("vector_similarity") or 0.0) * 0.72, float(r.get("vector_similarity") or 0.0), 0.0, r)
                                 for r in rows if float(r.get("vector_similarity") or 0.0) >= best - 0.04),
                                key=lambda x: x[0], reverse=True,
                            )[:3]
                    # Retrieval is good at narrowing thousands to a shortlist and only
                    # fair at ordering it, because neither the vector nor the term
                    # overlap ever saw the query and the text together. Reorder the
                    # shortlist before trimming to what the caller asked for.
                    scored = _apply_rerank(query, scored, limit)
                    selected = _balanced_selection(scored, limit) if not doc_type_filter else scored[:limit]
                    for final, sim, txt, r in selected:
                        score = round(max(final, 0.0) * 100, 2)
                        matched = []
                        if sim > 0.4:
                            matched.append(f"PGVector Semantic ({int(sim*100)}%)")
                        if txt > 0.01:
                            matched.append("Full-Text GIN Match")
                        results.append(_to_product_item(
                            r,
                            score,
                            matched,
                            snippet=self._generate_snippet(r.get("description") or "", query),
                        ))
        except Exception as exc:
            if require_vector:
                raise RuntimeError("PGVector query failed") from exc
            logger.warning("PGVector Hybrid Search execution failed, using fast in-memory fallback: %s", exc)
            return self._fast_inmemory_search(query, vendors, limit, include_related, related_k, company_id=company_id)

        related: List[ProductItem] = []
        if include_related and results:
            first_vendor = results[0].vendor
            try:
                with db_manager.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            f"SELECT {PRODUCT_READ_COLUMNS} FROM products WHERE vendor = %s AND doc_id != %s AND (%s = '' OR company_id = %s) LIMIT %s;",
                            (first_vendor, results[0].doc_id, company_id or "", company_id or "", related_k)
                        )
                        for r in cur.fetchall():
                            related.append(_to_product_item(
                                r,
                                30.0,
                                ["Vendor Related"],
                                snippet=self._generate_snippet(r.get("description") or "", query),
                            ))
            except Exception:
                pass

        return SearchResponse(
            ok=True,
            count=len(results),
            total=len(results),
            results=results,
            related=related,
            vendors_searched=vendors,
            query=query,
        )

    def _pgvector_recent_products(self, vendors: List[str], limit: int, company_id: str = "") -> SearchResponse:
        results: List[ProductItem] = []
        vendor_filter = vendors if vendors else None
        company_filter = company_id or ""
        try:
            with db_manager.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        f"SELECT {PRODUCT_READ_COLUMNS} FROM products WHERE (%s::text[] IS NULL OR vendor = ANY(%s::text[])) AND (%s = '' OR company_id = %s) ORDER BY updated_at DESC LIMIT %s;",
                        (vendor_filter, vendor_filter, company_filter, company_filter, limit)
                    )
                    for r in cur.fetchall():
                        results.append(_to_product_item(
                            r,
                            100.0,
                            ["Recent Catalog Items"],
                            snippet=self._generate_snippet(r.get("description") or "", ""),
                        ))
        except Exception as exc:
            logger.warning("Failed to fetch recent products from PG: %s", exc)
            return self._fast_inmemory_search("", vendors, limit, False, 0, company_id=company_id)

        return SearchResponse(ok=True, count=len(results), total=len(results), results=results, query="")

    def _fast_inmemory_search(
        self,
        query: str,
        vendors: List[str],
        limit: int,
        include_related: bool,
        related_k: int,
        company_id: str = "",
    ) -> SearchResponse:
        """High-performance vectorized memory search with inverted index."""
        self._ensure_index_loaded()

        # Cross-lingual: append English equivalents so Hebrew queries hit the
        # English inverted index too.
        english_terms = _expand_english_terms(query)
        search_query = (str(query or "") + " " + " ".join(english_terms)).strip() if english_terms else query

        raw_results, raw_related = self.local_index.search(
            query=search_query,
            vendors=vendors,
            company_id=company_id or None,
            limit=limit,
            include_related=include_related,
            related_k=related_k,
        )

        results: List[ProductItem] = []
        for r, score, matched in raw_results:
            results.append(
                _to_product_item(
                    r,
                    score,
                    matched,
                    snippet=self._generate_snippet(r.get("product_description") or r.get("description") or "", query),
                )
            )

        related: List[ProductItem] = []
        if include_related:
            for r in raw_related:
                related.append(
                    _to_product_item(
                        r,
                        30.0,
                        ["Vendor Related"],
                        snippet=self._generate_snippet(r.get("product_description") or r.get("description") or "", query),
                    )
                )

        return SearchResponse(
            ok=True,
            count=len(results),
            total=len(results),
            results=results,
            related=related,
            vendors_searched=vendors,
            query=query,
        )


search_service = SearchService()
