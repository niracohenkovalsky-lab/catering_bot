"""Hebrew/English text utilities: normalization, keyword matching, language, PII masking."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from app.domain import Language

_MAQAF = "־"
_NIQQUD = re.compile(r"[֑-ֽֿ-ׇ]")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_SPACES = re.compile(r"\s+")
_HEBREW_LETTER = re.compile(r"[א-ת]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")

# One-letter Hebrew prefixes that attach to words: ו ה ב ל מ ש כ ("לבר מצווה", "בחתונה")
HEBREW_PREFIXES = "והבלמשכ"

GREETINGS = (
    "בוקר טוב",
    "ערב טוב",
    "צהריים טובים",
    "צהרים טובים",
    "לילה טוב",
    "שבוע טוב",
    "שבת שלום",
    "good morning",
    "good evening",
)


def normalize(text: str) -> str:
    """Lowercase, strip niqqud and punctuation, collapse whitespace."""
    text = unicodedata.normalize("NFC", text).replace(_MAQAF, " ").replace("_", " ")
    text = _NIQQUD.sub("", text).lower()
    text = _PUNCT.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


def strip_greetings(normalized: str) -> str:
    """Remove greetings so 'ערב טוב' is not read as an evening event."""
    out = f" {normalized} "
    for greeting in GREETINGS:
        out = out.replace(f" {normalize(greeting)} ", " ")
    return _SPACES.sub(" ", out).strip()


def term_pattern(term: str) -> re.Pattern[str]:
    """Whole-word pattern for a (normalized) term, allowing up to 3 Hebrew prefixes."""
    body = r"\s+".join(re.escape(part) for part in normalize(term).split())
    return re.compile(rf"(?<!\S)[{HEBREW_PREFIXES}]{{0,3}}{body}(?!\S)")


class KeywordIndex:
    """Maps many surface terms to a key. find() returns keys in order of appearance."""

    def __init__(self, entries: Iterable[tuple[str, str]]):
        self._patterns: list[tuple[str, re.Pattern[str]]] = [
            (key, term_pattern(term)) for key, term in entries if normalize(term)
        ]

    def find(self, normalized_text: str) -> list[str]:
        hits: list[tuple[int, str]] = []
        for key, pattern in self._patterns:
            match = pattern.search(normalized_text)
            if match:
                hits.append((match.start(), key))
        seen: set[str] = set()
        ordered: list[str] = []
        for _, key in sorted(hits):
            if key not in seen:
                seen.add(key)
                ordered.append(key)
        return ordered

    def matches(self, normalized_text: str) -> bool:
        return any(p.search(normalized_text) for _, p in self._patterns)


def detect_language(text: str, default: Language = Language.HE) -> Language:
    hebrew = len(_HEBREW_LETTER.findall(text))
    latin = len(_LATIN_LETTER.findall(text))
    if hebrew == 0 and latin == 0:
        return default
    return Language.HE if hebrew >= latin else Language.EN


def normalize_address(raw: str, default_country_code: str = "972") -> str:
    """E.164 for phones, lowercase for emails."""
    raw = raw.strip()
    if "@" in raw:
        return raw.lower()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        return f"+{digits}"
    if digits.startswith("00"):
        return f"+{digits[2:]}"
    if digits.startswith("0"):
        return f"+{default_country_code}{digits[1:]}"
    return f"+{digits}"


def mask_address(address: str) -> str:
    """For logs: '+972501234567' -> '+97250***4567', 'dana@x.com' -> 'd***@x.com'."""
    if "@" in address:
        local, _, domain = address.partition("@")
        return f"{local[:1]}***@{domain}"
    if len(address) <= 8:
        return "***"
    return f"{address[:6]}***{address[-4:]}"
