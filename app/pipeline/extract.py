"""Turn a customer message into structured fields.

`RuleBasedExtractor` is free, deterministic and is the default. An LLM extractor
(milestone 3) implements the same `Extractor` protocol and must return the same
`Extraction` schema, so the dialog engine never sees free-form AI text.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Protocol

from pydantic import BaseModel, Field

from app.catalog.models import Catalog
from app.domain import EventType, HandoffReason, Kashrut, MealTime
from app.text import KeywordIndex, normalize, strip_greetings


class Extraction(BaseModel):
    event_type: EventType | None = None
    guests: int | None = None
    numbers: list[int] = Field(default_factory=list)  # bare numbers, used when we asked "how many?"
    event_date: date | None = None
    budget: int | None = None
    kashrut: Kashrut | None = None
    meal_time: MealTime | None = None
    style: str | None = None
    wants_menu: bool = False
    wants_photos: bool = False
    wants_price: bool = False
    media_tags: list[str] = Field(default_factory=list)
    faq_ids: list[str] = Field(default_factory=list)
    handoff_reason: HandoffReason | None = None

    def has_signal(self) -> bool:
        return bool(
            self.event_type
            or self.guests
            or self.event_date
            or self.kashrut
            or self.meal_time
            or self.style
            or self.wants_menu
            or self.wants_photos
            or self.wants_price
            or self.media_tags
            or self.faq_ids
            or self.handoff_reason
        )


class Extractor(Protocol):
    def extract(self, text: str, today: date) -> Extraction: ...


# More specific events win when several are mentioned ("שבת שבע ברכות" -> sheva_brachot).
EVENT_PRIORITY = [
    EventType.SHEVA_BRACHOT,
    EventType.BAR_MITZVAH,
    EventType.BAT_MITZVAH,
    EventType.WEDDING,
    EventType.ENGAGEMENT,
    EventType.BRIT,
    EventType.SHABBAT,
    EventType.KIDDUSH,
]

_FLAGS: dict[str, list[str]] = {
    "menu": ["תפריט", "תפריטים", "menu", "menus"],
    "photos": ["תמונות", "תמונה", "סרטון", "סרטונים", "דוגמאות", "photos", "pictures", "photo", "video", "videos"],
    "price": ["מחיר", "מחירים", "עולה", "עלות", "הצעת מחיר", "price", "prices", "cost", "quote"],
}

_KASHRUT = {
    Kashrut.MEAT: ["בשרי", "בשרית", "meat"],
    Kashrut.DAIRY: ["חלבי", "חלבית", "dairy"],
}

_MEAL_TIME = {
    MealTime.MORNING: ["בוקר", "צהריים", "צהרים", "brunch", "morning", "lunch"],
    MealTime.EVENING: ["ערב", "dinner", "evening"],
}

# Checked in this order; the first that matches wins.
_HANDOFF: list[tuple[HandoffReason, list[str]]] = [
    (HandoffReason.BOT_QUESTION, ["בוט", "רובוט", "מענה אוטומטי", "אתה אמיתי", "את אמיתית", "bot", "robot", "are you real"]),
    (HandoffReason.HUMAN_REQUEST, ["לדבר עם", "נציג", "נציגה", "בן אדם", "human", "real person"]),
    (HandoffReason.PHONE, ["תתקשר", "תתקשרי", "להתקשר", "טלפון", "דיברנו", "שיחה טלפונית", "call me", "phone"]),
    (HandoffReason.AVAILABILITY, ["פנוי", "פנויה", "פנויים", "זמינות", "available", "availability"]),
]

_GUESTS = re.compile(
    r"(\d{1,4})(?:\s*[-/]\s*(\d{1,4}))?\s*(?:איש|אנשים|אורחים|מוזמנים|סועדים|משתתפים|מנות|guests|people|pax)",
    re.IGNORECASE,
)
_DATE = re.compile(r"(?<!\d)(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?(?!\d)")
_BUDGET = re.compile(r"(?:תקציב|budget)\D{0,15}?(\d[\d,]*)", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\d.])\d{1,5}(?![\d.])")


def _index(mapping: dict) -> KeywordIndex:
    return KeywordIndex((str(key), term) for key, terms in mapping.items() for term in terms)


class RuleBasedExtractor:
    """Deterministic Hebrew/English extractor driven by the catalog's tags and FAQ."""

    def __init__(self, catalog: Catalog):
        self.catalog = catalog
        self._flags = _index(_FLAGS)
        self._kashrut = _index(_KASHRUT)
        self._meal = _index(_MEAL_TIME)
        self._handoff = [(reason, KeywordIndex((reason.value, t) for t in terms)) for reason, terms in _HANDOFF]

    def extract(self, text: str, today: date) -> Extraction:
        norm = strip_greetings(normalize(text))
        ext = Extraction()

        events = [EventType(slug) for slug in self.catalog.event_index.find(norm)]
        for candidate in EVENT_PRIORITY:
            if candidate in events:
                ext.event_type = candidate
                break
        if ext.event_type and ext.event_type != EventType.SHABBAT and EventType.SHABBAT in events:
            ext.meal_time = MealTime.SHABBAT
        elif ext.event_type == EventType.SHABBAT:
            ext.meal_time = MealTime.SHABBAT

        flags = set(self._flags.find(norm))
        ext.wants_menu = "menu" in flags
        ext.wants_photos = "photos" in flags
        ext.wants_price = "price" in flags

        kashrut = self._kashrut.find(norm)
        if kashrut:
            ext.kashrut = Kashrut(kashrut[0])
        if ext.meal_time is None:
            meal = self._meal.find(norm)
            if meal:
                ext.meal_time = MealTime(meal[0])

        for slug in self.catalog.tag_index.find(norm):
            category = self.catalog.tag_category(slug)
            if category in ("dish", "setting"):
                ext.media_tags.append(slug)
            elif category == "style" and ext.style is None:
                ext.style = slug
                ext.media_tags.append(slug)

        ext.faq_ids = self.catalog.faq_index.find(norm)
        ext.guests = _parse_guests(text)
        ext.event_date = _parse_date(text, today)
        # bare numbers, ignoring anything that is part of a date ("12/5" is not 12 guests)
        ext.numbers = [int(n) for n in _NUMBER.findall(_DATE.sub(" ", text))]

        budget = _BUDGET.search(text)
        if budget:
            ext.budget = int(budget.group(1).replace(",", ""))

        for reason, index in self._handoff:
            if index.matches(norm):
                ext.handoff_reason = reason
                break
        if ext.handoff_reason is None and ext.budget is not None:
            ext.handoff_reason = HandoffReason.BUDGET
        return ext


def _parse_guests(text: str) -> int | None:
    match = _GUESTS.search(text)
    if not match:
        return None
    low = int(match.group(1))
    high = int(match.group(2)) if match.group(2) else low
    guests = max(low, high)  # plan for the upper bound of a range
    return guests if 5 <= guests <= 5000 else None


def _parse_date(text: str, today: date) -> date | None:
    for match in _DATE.finditer(text):
        day, month = int(match.group(1)), int(match.group(2))
        year_raw = match.group(3)
        try:
            if year_raw:
                year = int(year_raw)
                year = year + 2000 if year < 100 else year
                return date(year, month, day)
            candidate = date(today.year, month, day)
            return candidate if candidate >= today else date(today.year + 1, month, day)
        except ValueError:
            continue
    return None
