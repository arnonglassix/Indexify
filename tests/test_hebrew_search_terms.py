"""Hebrew questions reach full-text search, and lost-text queries are not counted.

"התקנה על סטרימר" and "פרי טיוי עוב על אפל טיוי" returned nothing: the full-text
query kept only Latin letters, so a Hebrew question matched no indexed word, and
the pages that answer it were not close enough by vector alone to pass the floor.
"""

from backend.services.search_quality import has_letters
from backend.services.search_service import _build_or_tsquery, _hebrew_coverage


def parts(query):
    return _build_or_tsquery(query).split(" | ")


def test_hebrew_words_reach_full_text_search_with_prefix_matching():
    terms = parts("התקנה על סטרימר")
    assert "סטרימר:*" in terms  # also matches "סטרימרים"
    assert "התקנה:*" in terms and "תקנה:*" in terms
    assert not any(term.startswith("על") for term in terms)


def test_a_misspelled_word_still_matches_by_prefix():
    assert "עוב:*" in parts("פרי טיוי עוב על אפל טיוי")  # "עובד"
    assert "אפל:*" in parts("פרי טיוי עוב על אפל טיוי")


def test_short_words_keep_their_first_letter_and_question_words_are_dropped():
    terms = parts("כמה עולה מנוי")
    assert "מנוי:*" in terms and "נוי:*" not in terms
    assert not any(term.startswith("כמה") for term in terms)


def test_english_tokens_are_unchanged_and_mixed_queries_keep_both():
    terms = parts("Apple TV סטרימר")
    assert "apple" in terms and "סטרימר:*" in terms
    assert not any(term.endswith(":*") for term in terms if term.isascii())


def test_the_rare_word_of_a_question_decides_which_page_answers_it():
    channel = {"product_name": "ערוץ אוכל", "description": "פרי טיוי מציגה ערוץ אוכל בפרי טיוי"}
    devices = {"product_name": "באילו מכשירים", "description": "פרי טיוי זמינה על אפל טיוי וסמסונג"}
    other = {"product_name": "ערוץ ספורט", "description": "פרי טיוי ספורט"}
    coverage = _hebrew_coverage("פרי טיוי עוב על אפל טיוי", [channel, devices, other])
    assert coverage(devices) > coverage(channel) + 0.3


def test_a_page_that_names_the_device_outranks_one_that_only_says_install():
    guide = {"product_name": "התקנה על סטרימר", "description": "מדריך התקנה לסטרימר"}
    terms = {"product_name": "תנאי שימוש", "description": "התקנה של השירות כפופה לתנאים"}
    coverage = _hebrew_coverage("התקנה על סטרימר", [guide, terms, {"product_name": "", "description": "ערוצים"}])
    assert coverage(guide) > coverage(terms)
    assert _hebrew_coverage("Apple TV", [guide])(guide) == 0.0


def test_queries_that_lost_their_letters_are_not_customer_searches():
    assert not has_letters("??? ?????? ??????")
    assert not has_letters("  ?? 123 ")
    assert has_letters("התקנה על סטרימר") and has_letters("4K TV")
