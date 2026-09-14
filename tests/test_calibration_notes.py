"""Calibration notes: the operator says what a crawl missed, calibration acts on it,
the next crawl checks it, and only fixes that worked are learned."""

import math

import pytest

import backend.services.calibration_notes as notes
from backend.core.config import settings
from backend.services.index_service import IndexService

SITE = "https://tv.example"
PRICE_NOTE = "שאלתי כמה עולה מנוי ולא קיבלתי"


class Response:
    def __init__(self, status, body=""):
        self.status_code = status
        self.content = body.encode("utf-8")


class Session:
    def __init__(self, pages):
        self.pages = pages

    def get(self, url, timeout=20, allow_redirects=True):
        return Response(200, self.pages[url]) if url in self.pages else Response(404)


def bag_of_words(text):
    """A deterministic stand-in for the embedding model: similar wording, similar vector."""
    vector = [0.0] * 256
    for word in text.lower().split():
        vector[sum(word.encode("utf-8")) % 256] += 1.0
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def no_teacher(text, kind):
    raise AssertionError("the online teacher must not be asked")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STATE_ROOT", tmp_path)
    monkeypatch.setattr(notes, "_embed", bag_of_words)


def sitemap(*paths):
    return "<urlset>" + "".join(f"<url><loc>{SITE}{path}</loc></url>" for path in paths) + "</urlset>"


def site_session():
    return Session({
        f"{SITE}/robots.txt": "User-agent: *\nDisallow: */sign-up\n",
        f"{SITE}/sitemap.xml": sitemap("/", "/aboutus", "/tvchannels/1", "/help-center/1", "/help-center/2"),
        f"{SITE}/": "<html><body>FreeTV 49.90 ₪ לחודש מנוי</body></html>",
        f"{SITE}/aboutus": "<html><body>מנוי ב-64.90 ₪</body></html>",
        f"{SITE}/tvchannels/1": "<html><body>ערוץ ספורט</body></html>",
    })


HELP_DOCS = [
    {"url": f"{SITE}/help-center/1", "title": "איך מבטלים", "text": "ביטול מנוי דרך האזור האישי"},
    {"url": f"{SITE}/help-center/2", "title": "מכשירים", "text": "טלוויזיה חכמה"},
]


def help_center_index(**extra):
    return {"name": "TV", "kind": "content", "scope": "section", "start_urls": [f"{SITE}/help-center"],
            "allowed_hosts": ["tv.example"], "include_url_patterns": ["/help-center"], "exclude_url_patterns": [],
            "max_pages": 150, **extra}


def test_terms_keep_numbers_paths_quotes_and_meaningful_words():
    terms = notes.extract_terms('שאלתי כמה עולה מנוי ולא קיבלתי "49.90" גם /tvchannels חסר')
    assert "49.90" in terms["phrases"] and "49.90" in terms["numbers"]
    assert terms["paths"] == ["/tvchannels"]
    assert terms["words"] == ["עולה", "מנוי"]


def test_a_price_question_matches_a_page_showing_a_price():
    terms = notes.extract_terms("כמה עולה מנוי")
    assert notes.evidence_in("מנוי ב-64.90 ₪ לחודש", terms)
    assert not notes.evidence_in("ביטול מנוי דרך האזור האישי", terms)
    assert notes.evidence_in("כל המחירים שלנו", notes.extract_terms("המחירים"))


def test_a_word_matches_with_or_without_vowel_letters():
    """FreeTV's home page writes "מינוי"; the operator wrote "מנוי"."""
    terms = notes.extract_terms("כמה עולה מנוי")
    assert notes.evidence_in("מינוי חודשי ב-49.90 ₪", terms)
    assert notes.evidence_in("תוכנית חודשית", notes.extract_terms("תכנית"))
    assert notes.evidence_in("תכנית חודשית", notes.extract_terms("תוכנית"))


@pytest.mark.parametrize("text, kind, intent", [
    ("הדפים חוזרים ריקים, רק תפריט", "content", "empty_text"),
    ("נסחבו דפי הרשמה מיותרים", "content", "unwanted_pages"),
    ("נסחבו רק 40 דפים", "content", "too_few_pages"),
    ('אין מק"ט בתוצאות', "catalog", "missing_field"),
    (PRICE_NOTE, "content", "missing_content"),
    ("חסרים דפי הערוצים /tvchannels", "content", "missing_section"),
    ("חסרים מוצרים", "catalog", "missing_products"),
])
def test_common_phrasings_are_understood_without_the_teacher(text, kind, intent):
    assert notes.understand("acme", text, kind, teacher=no_teacher)["intent"] == intent


def test_the_teacher_is_asked_for_new_phrasing_and_only_proven_fixes_are_reused(monkeypatch):
    monkeypatch.setattr(settings, "QUERY_AI_BUDGET", 10)
    calls = []

    def teacher(text, kind):
        calls.append(text)
        return {"intent": "missing_section", "terms": ["ערוצים"], "paths": ["/tvchannels"]}

    text = "איפה כל הערוצים של האתר"
    first = notes.understand("acme", text, "content", teacher=teacher)
    assert (first["intent"], first["source"], calls) == ("missing_section", "gemini", [text])

    similar = "איפה כל הערוצים של האתר בבקשה"
    notes.remember("acme", text, first, None)
    assert notes.understand("acme", similar, "content", teacher=lambda t, k: None)["source"] != "local-model"

    notes.remember("acme", text, first, True)
    again = notes.understand("acme", similar, "content", teacher=no_teacher)
    assert (again["source"], again["intent"]) == ("local-model", "missing_section")
    assert "/tvchannels" in again["terms"]["paths"]
    # Another company learns nothing from it.
    assert notes.understand("beta", text, "content", teacher=lambda t, k: None)["source"] != "local-model"


def test_a_missing_price_note_widens_the_crawl_to_where_the_price_is():
    index = help_center_index()
    updated, record = notes.calibrate_with_note("acme", index, PRICE_NOTE, documents=HELP_DOCS,
                                                session=site_session(), teacher=no_teacher)
    assert (record["intent"], record["status"]) == ("missing_content", "applied")
    assert updated["scope"] == "site" and updated["include_url_patterns"] == []
    assert f"{SITE}/" in record["evidence"] and f"{SITE}/aboutus" in record["evidence"]
    assert f"{SITE}/tvchannels/1" not in record["evidence"]
    assert "כל האתר" in record["explanation"]
    assert updated["calibration_notes"][-1]["id"] == record["id"]
    assert index["include_url_patterns"] == ["/help-center"]


def test_a_note_about_content_already_captured_changes_nothing():
    docs = HELP_DOCS + [{"url": f"{SITE}/help-center/43", "title": "מחיר", "text": "מנוי ב-49.90 ₪"}]
    session = Session({f"{SITE}/sitemap.xml": sitemap("/help-center/1", "/help-center/2", "/help-center/43")})
    updated, record = notes.calibrate_with_note("acme", help_center_index(), PRICE_NOTE, documents=docs,
                                                session=session, teacher=no_teacher)
    assert record["status"] == "resolved" and record["changes"] == {}
    assert f"{SITE}/help-center/43" in record["explanation"]
    assert updated["include_url_patterns"] == ["/help-center"]


def test_captured_content_is_resolved_even_when_some_listed_pages_failed_to_download():
    """A whole-site crawl already covers every listed page. When the answer is in the
    captured pages, a listed page that was not kept is a download failure to retry,
    not a reason to call the note unresolved."""
    docs = HELP_DOCS + [{"url": f"{SITE}/", "title": "FreeTV", "text": "מינוי 49.90 ₪"}]
    index = help_center_index(scope="site", include_url_patterns=[], start_urls=[f"{SITE}/"])
    updated, record = notes.calibrate_with_note("acme", index, PRICE_NOTE, documents=docs,
                                                session=site_session(), teacher=no_teacher)
    assert record["status"] == "resolved" and record["changes"] == {}
    assert "לא נשמרו בסחיבה האחרונה" in record["explanation"]
    assert updated["include_url_patterns"] == []


def test_a_named_section_is_added_to_the_crawl():
    updated, record = notes.calibrate_with_note("acme", help_center_index(), "חסרים דפי הערוצים /tvchannels",
                                                documents=HELP_DOCS, session=Session({}), teacher=no_teacher)
    assert updated["include_url_patterns"] == ["/help-center", "/tvchannels"]
    assert updated["scope"] == "site" and record["status"] == "applied"


def test_empty_pages_turn_on_the_browser():
    updated, record = notes.calibrate_with_note("acme", help_center_index(use_playwright=False), "הדפים ריקים",
                                                documents=HELP_DOCS, session=Session({}), teacher=no_teacher)
    assert updated["use_playwright"] is True and record["changes"] == {"use_playwright": True}


def test_unwanted_pages_named_by_path_are_excluded():
    updated, _ = notes.calibrate_with_note("acme", help_center_index(), "נסחבו דפים מיותרים של /help-center/old",
                                           documents=HELP_DOCS, session=Session({}), teacher=no_teacher)
    assert updated["exclude_url_patterns"] == ["/help-center/old"]


def test_verification_marks_a_note_by_what_the_crawl_captured():
    updated, _ = notes.calibrate_with_note("acme", help_center_index(), PRICE_NOTE, documents=HELP_DOCS,
                                           session=site_session(), teacher=no_teacher)
    resolved, outcomes = notes.verify_notes(updated, HELP_DOCS + [{"url": f"{SITE}/", "title": "FreeTV", "text": "מנוי 49.90 ₪"}])
    assert resolved[-1]["status"] == "resolved" and outcomes[0][1] is True
    unresolved, outcomes = notes.verify_notes(updated, HELP_DOCS)
    assert unresolved[-1]["status"] == "unresolved" and outcomes[0][1] is False


def test_after_a_crawl_notes_are_checked_saved_and_the_fix_is_learned(monkeypatch, tmp_path):
    import backend.services.index_service as index_module

    svc = IndexService(indexes_dir=str(tmp_path / "indexes"))
    monkeypatch.setattr(index_module, "index_service", svc)
    updated, _ = notes.calibrate_with_note("acme", help_center_index(), PRICE_NOTE, documents=HELP_DOCS,
                                           session=site_session(), teacher=no_teacher)
    svc.save_indexes("acme", [updated], sync_company=False)
    assert svc.get_indexes("acme")[0]["calibration_notes"][-1]["status"] == "applied"

    after_crawl = HELP_DOCS + [{"url": f"{SITE}/", "title": "FreeTV", "text": "מנוי 49.90 ₪"}]
    monkeypatch.setattr(notes, "captured_documents", lambda cid, name, kind: after_crawl)
    assert notes.verify_after_crawl("acme") == {"resolved": 1, "unresolved": 0}
    stored = svc.get_indexes("acme")[0]["calibration_notes"][-1]
    assert stored["status"] == "resolved" and stored["checked_at"]
    assert notes.memory_status("acme") == {"entries": 1, "solved": 1}

    # The same complaint in other words is now solved by the local model.
    again = notes.understand("acme", PRICE_NOTE + " תשובה", "content", teacher=no_teacher)
    assert again["source"] == "local-model"
    # A second check neither re-saves nor counts the same success twice.
    assert notes.verify_after_crawl("acme") == {}
    assert notes.memory_status("acme")["solved"] == 1
