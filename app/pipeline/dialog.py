"""Deterministic dialog engine.

`next_step(conversation, extraction, catalog, language, returning)` is a pure
function: same inputs -> same new state and same actions. No AI, no I/O.
Every business decision (which menu, which photos, what to ask, when to hand
over) is made here, in plain, unit-tested code.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.catalog.models import Catalog
from app.domain import Conversation, DialogState, HandoffReason, Language
from app.pipeline.extract import Extraction

MAX_CLARIFY = 2  # after this many messages we can't understand, hand over


# ---- actions (what to do, rendered later by respond.py) ---------------------
@dataclass(frozen=True)
class Greet:
    returning: bool


@dataclass(frozen=True)
class Ask:
    field: str  # event_type | kashrut | meal_time | style | guests | date
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class SendMenu:
    menu_id: str


@dataclass(frozen=True)
class SendMedia:
    tags: tuple[str, ...]


@dataclass(frozen=True)
class AnswerFaq:
    faq_id: str


@dataclass(frozen=True)
class SendPrice:
    menu_id: str


@dataclass(frozen=True)
class Acknowledge:
    pass


@dataclass(frozen=True)
class Handoff:
    reason: HandoffReason


DialogAction = Greet | Ask | SendMenu | SendMedia | AnswerFaq | SendPrice | Acknowledge | Handoff


def next_step(
    conversation: Conversation,
    ext: Extraction,
    catalog: Catalog,
    language: Language,
    returning: bool = False,
) -> tuple[Conversation, list[DialogAction]]:
    conv = conversation.model_copy(deep=True)
    actions: list[DialogAction] = []

    if not conv.greeted:
        actions.append(Greet(returning=returning))
        conv.greeted = True

    learned = _merge(conv, ext)

    # Anything a human must answer: stop here, the owner continues.
    if ext.handoff_reason:
        return _handoff(conv, actions, ext.handoff_reason)

    actions.extend(AnswerFaq(fid) for fid in ext.faq_ids)

    menu = None
    first_menu = False
    collected = conv.collected
    if collected.event_type:
        candidates = catalog.menus_for(
            collected.event_type, language, collected.kashrut, collected.meal_time, collected.style
        )
        if not candidates:
            return _handoff(conv, actions, HandoffReason.NO_MENU)
        attr = catalog.distinguishing_attribute(candidates)
        if attr:
            options = tuple(catalog.attribute_options(candidates, attr))
            actions.append(Ask(attr, options))
            conv.awaiting = attr
            conv.dialog_state = DialogState.COLLECTING
        else:
            menu = candidates[0]
            if menu.id not in conv.menus_sent:
                actions.append(SendMenu(menu.id))
                conv.menus_sent.append(menu.id)
                conv.dialog_state = DialogState.MENU_SENT
                first_menu = True

    if ext.wants_price:
        if menu is None and conv.menus_sent:
            menu = catalog.menu(conv.menus_sent[-1])
        if menu is not None:
            if catalog.price_for(menu.id) is None:
                return _handoff(conv, actions, HandoffReason.NO_PRICE)
            actions.append(SendPrice(menu.id))

    media_tags = list(ext.media_tags)
    if collected.event_type and (first_menu or (ext.wants_photos and not media_tags)):
        media_tags.append(collected.event_type.value)
    if media_tags and (ext.wants_photos or first_menu or ext.media_tags):
        actions.append(SendMedia(tuple(dict.fromkeys(media_tags))))

    if not any(isinstance(a, Ask) for a in actions):
        question = _next_question(conv)
        if question:
            actions.append(Ask(question))
            conv.awaiting = question
            if conv.dialog_state == DialogState.NEW:
                conv.dialog_state = DialogState.COLLECTING
        else:
            conv.awaiting = None

    understood = learned or ext.has_signal()
    if not understood:
        conv.clarify_count += 1
        nothing_left_to_ask = conv.dialog_state == DialogState.MENU_SENT and not _next_question(conv)
        if conv.clarify_count >= MAX_CLARIFY or nothing_left_to_ask:
            return _handoff(conv, [a for a in actions if isinstance(a, Greet)], HandoffReason.UNCLEAR)
    else:
        conv.clarify_count = 0
        if not _has_content(actions):
            actions.append(Acknowledge())

    return conv, actions


def _merge(conv: Conversation, ext: Extraction) -> bool:
    """Copy newly provided details into the conversation. Later values override
    earlier ones, so customers can change their minds. Returns True if anything was learned."""
    c = conv.collected
    before = c.model_dump()
    if ext.event_type and ext.event_type != c.event_type:
        c.event_type = ext.event_type
        # a different event invalidates variant choices made for the old one
        c.kashrut = c.meal_time = c.style = None
    for field in ("kashrut", "meal_time", "style", "event_date", "budget"):
        value = getattr(ext, field)
        if value is not None:
            setattr(c, field, value)
    if ext.guests:
        c.guests = ext.guests
    elif conv.awaiting == "guests":
        plausible = [n for n in ext.numbers if 5 <= n <= 5000]
        if plausible:
            c.guests = max(plausible)
    return c.model_dump() != before


def _next_question(conv: Conversation) -> str | None:
    c = conv.collected
    if c.event_type is None:
        return "event_type"
    if conv.dialog_state != DialogState.MENU_SENT:
        return None
    if c.guests is None:
        return "guests"
    if c.event_date is None:
        return "date"
    return None


def _has_content(actions: list[DialogAction]) -> bool:
    return any(not isinstance(a, Greet) for a in actions)


def _handoff(
    conv: Conversation, actions: list[DialogAction], reason: HandoffReason
) -> tuple[Conversation, list[DialogAction]]:
    conv.dialog_state = DialogState.HANDED_OFF
    conv.awaiting = None
    return conv, [*actions, Handoff(reason)]
