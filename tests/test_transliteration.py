"""Hebrew spellings of Latin catalog names find the names they spell, and nothing else."""
import pytest

from backend.services import company_vocabulary, transliteration
from backend.services.transliteration import CatalogNames, hebrew_skeleton, latin_skeletons, spell_query


@pytest.mark.parametrize("hebrew, latin", [
    ("פניקס", "fēnix"),
    ("פוררנר", "Forerunner"),
    ("מוסברג", "Mossberg"),
    ("רמינגטון", "Remington"),
    ("ונו", "Venu"),
    ("פלוס", "Plus"),
    ("ג'ימי", "JIMMY"),
    ("מאסטר", "Master"),
    ("גרמין", "Garmin"),
    ("אדג'", "Edge"),
    ("קוואטיקס", "quatix"),
    ("אינסטינקט", "Instinct"),
    ("ברושור", "Brochure"),
    ("קליפס", "clips"),
    ("לייזר", "laser"),
    ("בלוטות'", "Bluetooth"),
])
def test_a_hebrew_spelling_reaches_the_latin_name(hebrew, latin):
    assert hebrew_skeleton(hebrew) in latin_skeletons(latin)


@pytest.mark.parametrize("hebrew, latin", [
    ("קטן", "cotton"),      # an o is written in Hebrew; "קטן" has none
    ("ונו", "phone"),       # the vowel sits in a different place
    ("מנעול", "manual"),    # a letter foreign names are not spelled with
    ("שעון", "sun"),
    ("רובה", "europe"),     # a Latin word that starts with a vowel starts with א
    ("הקיר", "gear"),       # and one that starts with ה starts with h
    ("שלב", "sleep"),       # a long e is written with a yod
    ("ציד", "set"),         # a lone e is not
])
def test_an_ordinary_or_different_word_does_not(hebrew, latin):
    assert hebrew_skeleton(hebrew) not in latin_skeletons(latin)


def test_only_names_in_this_catalog_are_offered():
    names = CatalogNames(["fēnix 7 Series Owner's Manual", "Forerunner 955", "Venu 2 Plus", "Mossberg 500 light"])
    assert spell_query(names, "איך מחברים אוזניות לשעון פניקס 7?", set()) == ["fēnix"]
    assert spell_query(names, "הגדרות בפוררנר 955", set()) == ["forerunner"]   # prefix ב removed
    assert spell_query(names, "פנס לרובה מוסברג", set()) == ["mossberg"]
    assert spell_query(names, "רמינגטון 870", set()) == []                     # not in this catalog


def test_words_the_lexicon_already_translates_are_left_alone():
    names = CatalogNames(["Plus"])
    assert spell_query(names, "פלוס", {"פלוס"}) == []
    assert spell_query(names, "פלוס", set()) == ["plus"]


def test_names_are_rebuilt_when_the_published_version_changes():
    company_vocabulary.forget()
    loads = []

    def load(values):
        def run():
            loads.append(values)
            return values
        return run

    first = transliteration.company_names("acme", "v1", load(["Garmin"]))
    assert transliteration.company_names("acme", "v1", load(["Other"])) is first
    second = transliteration.company_names("acme", "v2", load(["Mossberg"]))
    assert second is not first
    assert spell_query(second, "מוסברג", set()) == ["mossberg"]
    assert len(loads) == 2
    company_vocabulary.forget()


def test_two_bare_consonants_are_not_enough_to_match():
    names = CatalogNames(["Sur-Lite", "Venu 2"])
    assert spell_query(names, "מסילה צרה", set()) == []    # צרה: S R, nothing written between
    assert spell_query(names, "שעון ונו", set()) == ["venu"]


def test_a_plural_of_a_word_the_lexicon_knows_is_left_alone():
    names = CatalogNames(["Solar", "School"])
    assert spell_query(names, "שתי סוללות", {"סוללה"}) == []
