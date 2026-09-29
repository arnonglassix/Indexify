"""Hebrew spellings of the Latin brand and model names in a company's catalog.

Customers write catalog names in Hebrew letters -- "פניקס 7" for fēnix 7, "מוסברג" for
Mossberg, "פוררנר" for Forerunner -- and the catalog never spells them that way, so
neither the text index nor the vector finds them. Both spellings are reduced to the same
sound skeleton: consonant classes, plus the vowels Hebrew actually writes (ו for o/u,
י for i). A Hebrew word is matched only to a Latin word that the company's own catalog
names contain, so the expansion can only point at something that exists.

Skeleton alphabet: P (b p f v w), K (k c q g), S (s z ts sh), T (t d th), J (j soft g,
ג' ז' צ'), Y (a leading y), L M N R, and the vowels o and i. A word that starts with a
vowel starts with A (Hebrew writes it with א) and one that starts with h with H (ה), so
"רובה" is not "europe" and "הקיר" is not "gear". Repeats collapse.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter
from typing import Dict, Iterable, List, Optional, Set

from .company_vocabulary import cached

logger = logging.getLogger("holycow.transliteration")

_FINAL_FORMS = str.maketrans("ךםןףץ", "כמנפצ")
_GERESH = "'׳`’"
_HEBREW_CONSONANTS = {
    "ב": "P", "פ": "P", "ג": "K", "ד": "T", "ז": "S", "ט": "T", "ת": "T", "כ": "K",
    "ק": "K", "ל": "L", "מ": "M", "נ": "N", "ס": "S", "ש": "S", "צ": "S", "ר": "R",
}
# With a geresh these letters spell sounds Hebrew lacks: ג' j, ז' zh, צ' ch, ת' th.
_HEBREW_GERESH = {"ג": "J", "ז": "J", "צ": "J", "ת": "T", "ד": "T"}
# Letters that transliterations of foreign names almost never use, so a word holding one
# is taken to be Hebrew: "מעורר", "חמצן".
_NATIVE_LETTERS = frozenset("עח")

_VOWELS = "aeiouy"
_MAX_VARIANTS = 64
_WORD_RE = re.compile(r"[^\W\d_]+")
_HEBREW_WORD_RE = re.compile(r"[א-ת][א-ת'׳`’\"]*")


def _collapse(tokens: Iterable[str]) -> str:
    out: List[str] = []
    for token in tokens:
        for char in token:
            if not out or out[-1] != char:
                out.append(char)
    return "".join(out)


def hebrew_skeleton(word: str) -> Optional[str]:
    """The sound skeleton of a Hebrew word, or None when it looks like a Hebrew word
    rather than a spelled-out foreign name."""
    text = str(word or "").strip().strip('"').translate(_FINAL_FORMS)
    if not text or any(char in _NATIVE_LETTERS for char in text):
        return None
    tokens: List[str] = []
    i = 0
    while i < len(text):
        char = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if char in _GERESH or char == '"':
            i += 1
            continue
        if nxt and nxt in _GERESH and char in _HEBREW_GERESH:
            tokens.append(_HEBREW_GERESH[char])
            i += 2
            continue
        if char == "ו":
            if nxt == "ו":
                tokens.append("P")
                i += 2
                continue
            tokens.append("P" if i == 0 else "o")
        elif char == "י":
            tokens.append("Y" if i == 0 else "i")
            if nxt == "י":
                i += 1
        elif char in "אה":
            if i == 0:
                tokens.append("A" if char == "א" else "H")
        elif char in _HEBREW_CONSONANTS:
            tokens.append(_HEBREW_CONSONANTS[char])
        else:
            return None
        i += 1
    skeleton = _collapse(tokens)
    return skeleton or None


def _latin_units(word: str) -> List[List[str]]:
    """Each sound of a Latin word as its possible skeleton spellings."""
    w = word
    units: List[List[str]] = []
    if w[:1] in _VOWELS.replace("y", ""):
        units.append(["A"])
    elif w[:1] == "h":
        units.append(["H"])
    i = 0

    def at(k: int) -> str:
        return w[k] if 0 <= k < len(w) else ""

    while i < len(w):
        c, n = w[i], at(i + 1)
        pair = c + n
        if w.startswith("sch", i):
            units.append(["S", "SK"])
            i += 3
            continue
        if pair in {"ph"}:
            units.append(["P"])
        elif pair == "th":
            units.append(["T"])
        elif pair == "sh":
            units.append(["S"])
        elif pair == "ch":
            units.append(["K", "S", "J"])
        elif pair in {"ck", "kh"}:
            units.append(["K"])
        elif pair == "qu":
            units.append(["KP", "Ko"])
        elif pair in {"ts", "tz"}:
            units.append(["S", "TS"])
        elif pair == "dg":
            units.append(["J", "TJ", "TK"])
        else:
            if c == "x":
                units.append(["KS"])
            elif c == "c":
                units.append(["S", "K"] if n in {"e", "i", "y"} else ["K"])
            elif c == "g":
                units.append(["K", "J"] if n in {"e", "i", "y"} else ["K"])
            elif c in "bpfv":
                units.append(["P"])
            elif c == "w":
                units.append(["o"] if at(i - 1) in _VOWELS and i > 0 else ["P"])
            elif c == "y":
                units.append(["Y"] if (i == 0 or at(i - 1) in _VOWELS) and n in _VOWELS and n else ["i"])
            elif c in "kq":
                units.append(["K"])
            elif c in "dt":
                units.append(["T"])
            elif c in "sz":
                units.append(["S"])
            elif c == "j":
                units.append(["J"])
            elif c in "lmnr":
                units.append([c.upper()])
            elif c == "h":
                pass
            elif c == "a":
                # "laser" sounds lei-zer and is written with a yod; "master" is not.
                units.append(["", "i"] if at(i + 1) not in _VOWELS and at(i + 2) in _VOWELS and at(i + 2) else [""])
            elif c == "e":
                # A lone e is not written ("Venu" ונו, "Remington" רמינגטון); a long one
                # is: "sleep" סליפ, "neo" ניאו, "team" טים.
                units.append(["i"] if n in _VOWELS and n else [""])
            elif c == "i":
                units.append(["i"])
            elif c == "o":
                units.append(["o"])
            elif c == "u":
                # Written in "plus" (פלוס), not in "runner" (פוררנר).
                units.append(["o", ""])
            i += 1
            continue
        i += 2
    return units


def latin_skeletons(word: str) -> Set[str]:
    """Every sound skeleton a Latin word can be spelled as in Hebrew, bounded."""
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", str(word or "").lower())
                    if not unicodedata.combining(ch))
    if not plain.isascii() or not plain.isalpha():
        return set()
    variants = [[]]
    for options in _latin_units(plain):
        variants = [v + [option] for v in variants for option in options][:_MAX_VARIANTS]
    return {s for s in (_collapse(v) for v in variants) if s}


def _consonants(skeleton: str) -> int:
    return sum(1 for char in skeleton if char.isupper() and char not in "AH")


def _distinctive(skeleton: str) -> bool:
    """Enough sound to tell words apart: three consonants, or two and a written vowel
    ("ונו" venu, "לוק" lock). Two bare consonants -- "צרה" -- fit too many words."""
    consonants = _consonants(skeleton)
    return consonants >= 3 or (consonants == 2 and any(char in "oi" for char in skeleton))


class CatalogNames:
    """The Latin words in one company's catalog names, findable by their Hebrew sound."""

    def __init__(self, names: Iterable[str]) -> None:
        counts: Counter = Counter()
        for name in names:
            for token in _WORD_RE.findall(str(name or "").lower()):
                if len(token) >= 3 and not re.search(r"[א-ת]", token):
                    counts[token] += 1
        self.by_skeleton: Dict[str, Counter] = {}
        for token, count in counts.items():
            for skeleton in latin_skeletons(token):
                if _distinctive(skeleton):
                    self.by_skeleton.setdefault(skeleton, Counter())[token] += count
        self.words = len(counts)

    def spell(self, hebrew_word: str) -> List[str]:
        """The catalog's Latin words that sound like this Hebrew word, most used first."""
        skeleton = hebrew_skeleton(hebrew_word)
        if not skeleton or not _distinctive(skeleton):
            return []
        found = self.by_skeleton.get(skeleton)
        return [word for word, _ in found.most_common(2)] if found else []


def _word_forms(word: str) -> List[str]:
    """The word and the word without a one-letter prefix or a plural ending."""
    forms = [word]
    if len(word) >= 5 and word[0] in "בהולמשכ":
        forms.append(word[1:])
    for form in list(forms):
        if len(form) >= 6 and form.endswith(("ים", "ות")):
            forms.append(form[:-2])
    return forms


def spell_query(names: CatalogNames, query: str, known_hebrew: Set[str]) -> List[str]:
    """Latin catalog words for the query's Hebrew words that are not ordinary Hebrew
    (`known_hebrew`: stopwords and words the lexicon already translates)."""
    terms: List[str] = []
    for word in _HEBREW_WORD_RE.findall(str(query or "")):
        forms = _word_forms(word.strip('"'))
        # A plural of a word the lexicon knows is Hebrew too: "סוללות" of "סוללה".
        known = {form for form in forms} | {form[:-2] + "ה" for form in forms if form.endswith("ות")}
        if any(form.strip(_GERESH) in known_hebrew for form in known):
            continue
        for form in forms:
            found = names.spell(form)
            if found:
                terms.extend(t for t in found if t not in terms)
                break
    return terms


def company_names(company_id: str, version: Optional[str], load) -> CatalogNames:
    """The company's catalog names, rebuilt when its published version changes.
    `load` returns the names (product_name of every row)."""
    return cached("latin-names", company_id, version, lambda: CatalogNames(load()))
