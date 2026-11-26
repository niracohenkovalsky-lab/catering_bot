"""The decision funnel: should the bot answer this message at all?

Steps are ordered cheapest-first. Only step 7 may call an AI model, and only
for messages that every free check left unclear. When unsure: stay silent and
flag for the owner - a missed customer is flagged, a bot answering family is worse.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol

from app.catalog.models import Catalog
from app.domain import (
    DO_NOT_ANSWER,
    Channel,
    Contact,
    Conversation,
    ConversationStatus,
    DialogState,
    HandoffReason,
    InboundMessage,
    MessageKind,
)
from app.text import KeywordIndex, normalize

NOISE_KINDS = frozenset({MessageKind.STICKER, MessageKind.REACTION, MessageKind.OTHER})
AUTOMATED_CATEGORIES = frozenset({"promotions", "updates", "social", "forums"})
NO_REPLY_MARKERS = ("noreply", "no-reply", "donotreply", "do-not-reply", "mailer-daemon")

CONTINUATION = KeywordIndex(
    ("continuation", t)
    for t in [
        "דיברנו",
        "כמו שסיכמנו",
        "כפי שסיכמנו",
        "בהמשך לשיחתנו",
        "בהמשך לשיחה",
        "as discussed",
        "following our call",
    ]
)


class Action(StrEnum):
    IGNORE = "ignore"  # not for the bot; no trace except a counter
    SILENT = "silent"  # owner is handling this chat
    DIALOG = "dialog"  # catering conversation -> dialog engine
    HANDOFF = "handoff"  # catering, but a human must answer
    FLAG = "flag"  # unclear: no reply, owner sees it in the daily summary


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: str
    ai_used: bool = False
    handoff_reason: HandoffReason | None = None
    ai_said_personal: bool = False


class CateringClassifier(Protocol):
    def classify(self, text: str) -> tuple[bool, float]:
        """Return (is_catering_inquiry, confidence 0..1)."""


def decide(
    msg: InboundMessage,
    contact: Contact,
    conversation: Conversation,
    catalog: Catalog,
    *,
    now: datetime,
    owner_active_hours: int,
    reply_to_known: bool,
    classifier: CateringClassifier | None = None,
    classifier_threshold: float = 0.8,
) -> Decision:
    # 1. Do-not-answer list (family, staff, learned personal, blocked)
    if contact.kind in DO_NOT_ANSWER:
        return Decision(Action.IGNORE, f"contact_{contact.kind}")

    # 2. Automated senders (email)
    if msg.channel == Channel.EMAIL:
        if _is_automated_email(msg, catalog):
            return Decision(Action.IGNORE, "automated_email")

    # 3. Channel noise
    if msg.is_group:
        return Decision(Action.IGNORE, "group_chat")
    if msg.kind in NOISE_KINDS:
        return Decision(Action.IGNORE, f"noise_{msg.kind}")

    # 4. Owner is handling this conversation
    if conversation.status == ConversationStatus.HUMAN:
        return Decision(Action.SILENT, "conversation_owned_by_human")
    if conversation.last_owner_msg_at and now - conversation.last_owner_msg_at < timedelta(
        hours=owner_active_hours
    ):
        return Decision(Action.SILENT, "owner_recently_active")

    text = normalize(msg.text)
    is_open = conversation.dialog_state not in (DialogState.NEW, DialogState.HANDED_OFF)
    looks_catering = is_open or catalog.catering_index.matches(text) or (
        contact.name is not None and catalog.normalized_has_event_word(contact.name)
    )

    # Voice notes: no speech-to-text in the MVP
    if msg.kind == MessageKind.VOICE:
        if looks_catering:
            return Decision(Action.HANDOFF, "voice_note", handoff_reason=HandoffReason.VOICE)
        return Decision(Action.FLAG, "voice_note_unknown_sender")

    # 5. Continuation of a conversation the bot never saw -> owner, not intake
    if not is_open and (
        (msg.reply_to_id is not None and not reply_to_known) or CONTINUATION.matches(text)
    ):
        return Decision(Action.HANDOFF, "continuation", handoff_reason=HandoffReason.CONTINUATION)

    # 5b. Open catering conversation
    if is_open:
        return Decision(Action.DIALOG, "open_conversation")

    # 6a. Contact saved with an event word in the name ("Dana bar mitzvah Haifa")
    if contact.name and catalog.normalized_has_event_word(contact.name):
        return Decision(Action.DIALOG, "contact_name_event_word")

    # 6b. Catering keyword in the message
    if catalog.catering_index.matches(text):
        return Decision(Action.DIALOG, "catering_keyword")

    # 7. Small AI classifier, only for the unclear remainder
    if classifier is None or not text:
        return Decision(Action.FLAG, "unclear_no_classifier")
    is_catering, confidence = classifier.classify(msg.text)
    if is_catering and confidence >= classifier_threshold:
        return Decision(Action.DIALOG, "ai_classifier", ai_used=True)
    return Decision(
        Action.FLAG,
        "ai_low_confidence" if is_catering else "ai_not_catering",
        ai_used=True,
        ai_said_personal=not is_catering and confidence >= classifier_threshold,
    )


def _is_automated_email(msg: InboundMessage, catalog: Catalog) -> bool:
    headers = {k.lower(): v for k, v in msg.headers.items()}
    if "list-unsubscribe" in headers:
        return True
    if headers.get("auto-submitted", "no").lower() != "no":
        return True
    if headers.get("precedence", "").lower() in {"bulk", "list", "junk"}:
        return True
    if (msg.email_category or "").lower() in AUTOMATED_CATEGORIES:
        return True
    local = msg.sender.partition("@")[0].lower()
    if any(marker in local for marker in NO_REPLY_MARKERS):
        return True
    return catalog.is_automated_domain(msg.sender)
