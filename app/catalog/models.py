"""Business-approved content. The bot may only say what is in here."""

from __future__ import annotations

from functools import cached_property
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain import EventType, Kashrut, Language, MealTime
from app.text import KeywordIndex, normalize

TagCategory = Literal["event", "dish", "setting", "style", "generic"]

# Attributes that distinguish menu variants, asked in this order when ambiguous.
VARIANT_ATTRIBUTES: tuple[str, ...] = ("kashrut", "meal_time", "style")


class Business(BaseModel):
    name_he: str
    name_en: str
    owner_name_he: str
    owner_name_en: str


class Tag(BaseModel):
    slug: str
    category: TagCategory
    he: str
    en: str
    synonyms: list[str] = Field(default_factory=list)

    def label(self, language: Language) -> str:
        return self.he if language == Language.HE else self.en

    def all_terms(self) -> list[str]:
        return [self.he, self.en, *self.synonyms]


class Menu(BaseModel):
    id: str
    event_type: EventType
    kashrut: Kashrut | None = None
    meal_time: MealTime | None = None
    style: str | None = None
    language: Language
    title: str
    file_url: str
    active: bool = True


class Price(BaseModel):
    menu_id: str
    price_per_person: float
    currency: str = "ILS"
    min_guests: int | None = None


class Faq(BaseModel):
    id: str
    triggers: list[str]
    answer_he: str
    answer_en: str | None = None

    def answer(self, language: Language) -> str:
        if language == Language.EN and self.answer_en:
            return self.answer_en
        return self.answer_he


class MediaAsset(BaseModel):
    id: str
    kind: Literal["image", "video"]
    file_url: str
    tags: list[str]
    approved: bool = False
    sendable: bool = False
    quality: int = Field(default=3, ge=1, le=5)

    @property
    def can_send(self) -> bool:
        return self.approved and self.sendable


class Catalog(BaseModel):
    model_config = ConfigDict(frozen=False)

    business: Business
    tags: list[Tag]
    menus: list[Menu]
    prices: list[Price] = Field(default_factory=list)
    faq: list[Faq] = Field(default_factory=list)
    media: list[MediaAsset] = Field(default_factory=list)
    catering_keywords: list[str] = Field(default_factory=list)
    automated_sender_domains: list[str] = Field(default_factory=list)

    # ---- validation -------------------------------------------------------
    @model_validator(mode="after")
    def _check_references(self) -> "Catalog":
        menu_ids = [m.id for m in self.menus]
        if len(menu_ids) != len(set(menu_ids)):
            raise ValueError("duplicate menu ids")
        tag_slugs = {t.slug for t in self.tags}
        for price in self.prices:
            if price.menu_id not in menu_ids:
                raise ValueError(f"price for unknown menu '{price.menu_id}'")
        for asset in self.media:
            unknown = set(asset.tags) - tag_slugs
            if unknown:
                raise ValueError(f"media '{asset.id}' has unknown tags {sorted(unknown)}")
        for tag in self.tags:
            if tag.category == "event" and tag.slug not in EventType.__members__.values():
                raise ValueError(f"event tag '{tag.slug}' is not a known EventType")
        variants = [
            (m.event_type, m.kashrut, m.meal_time, m.style, m.language) for m in self.menus if m.active
        ]
        if len(variants) != len(set(variants)):
            raise ValueError("two active menus share the same event/kashrut/meal_time/style/language")
        return self

    # ---- lookups ----------------------------------------------------------
    def tag(self, slug: str) -> Tag | None:
        return next((t for t in self.tags if t.slug == slug), None)

    def event_label(self, event_type: EventType, language: Language) -> str:
        tag = self.tag(event_type.value)
        return tag.label(language) if tag else event_type.value

    def menu(self, menu_id: str) -> Menu | None:
        return next((m for m in self.menus if m.id == menu_id), None)

    def price_for(self, menu_id: str) -> Price | None:
        return next((p for p in self.prices if p.menu_id == menu_id), None)

    def faq_entry(self, faq_id: str) -> Faq | None:
        return next((f for f in self.faq if f.id == faq_id), None)

    def media_asset(self, media_id: str) -> MediaAsset | None:
        return next((m for m in self.media if m.id == media_id), None)

    def menus_for(
        self,
        event_type: EventType,
        language: Language,
        kashrut: Kashrut | None = None,
        meal_time: MealTime | None = None,
        style: str | None = None,
    ) -> list[Menu]:
        """Active menu variants for an event, narrowed by what the customer already said.

        Falls back to the other language if no menu exists in the customer's language.
        """
        for lang in (language, *(l for l in Language if l != language)):
            found = [
                m
                for m in self.menus
                if m.active
                and m.event_type == event_type
                and m.language == lang
                and (kashrut is None or m.kashrut in (None, kashrut))
                and (meal_time is None or m.meal_time in (None, meal_time))
                and (style is None or m.style in (None, style))
            ]
            if found:
                return found
        return []

    @staticmethod
    def distinguishing_attribute(candidates: list[Menu]) -> str | None:
        """First variant attribute that still differs between candidates (what to ask next)."""
        if len(candidates) <= 1:
            return None
        for attr in VARIANT_ATTRIBUTES:
            if len({getattr(m, attr) for m in candidates}) > 1:
                return attr
        return None

    @staticmethod
    def attribute_options(candidates: list[Menu], attr: str) -> list[str]:
        values = []
        for menu in candidates:
            value = getattr(menu, attr)
            if value is not None and value not in values:
                values.append(str(value))
        return values

    def search_media(
        self, tags: list[str], exclude: set[str] | frozenset[str] = frozenset(), limit: int = 3
    ) -> list[MediaAsset]:
        """Approved+sendable media ranked by number of matching tags, then quality."""
        wanted = set(tags)
        if not wanted:
            return []
        scored = []
        for asset in self.media:
            if not asset.can_send or asset.id in exclude:
                continue
            score = len(wanted & set(asset.tags))
            if score:
                scored.append((-score, -asset.quality, asset.id, asset))
        scored.sort(key=lambda row: row[:3])
        return [row[3] for row in scored[:limit]]

    # ---- keyword indexes (built once) --------------------------------------
    @cached_property
    def tag_index(self) -> KeywordIndex:
        return KeywordIndex((t.slug, term) for t in self.tags for term in t.all_terms())

    @cached_property
    def event_index(self) -> KeywordIndex:
        return KeywordIndex(
            (t.slug, term) for t in self.tags if t.category == "event" for term in t.all_terms()
        )

    @cached_property
    def faq_index(self) -> KeywordIndex:
        return KeywordIndex((f.id, term) for f in self.faq for term in f.triggers)

    @cached_property
    def catering_index(self) -> KeywordIndex:
        """Words that by themselves mark a message as a catering inquiry (funnel step 6)."""
        entries = [("catering", w) for w in self.catering_keywords]
        entries += [
            ("catering", term) for t in self.tags if t.category == "event" for term in t.all_terms()
        ]
        return KeywordIndex(entries)

    def is_automated_domain(self, address: str) -> bool:
        domain = address.rpartition("@")[2].lower()
        return any(domain == d or domain.endswith("." + d) for d in self.automated_sender_domains)

    def tag_category(self, slug: str) -> str | None:
        tag = self.tag(slug)
        return tag.category if tag else None

    def normalized_has_event_word(self, text: str) -> bool:
        return self.event_index.matches(normalize(text))
