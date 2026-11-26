"""Orchestrates one inbound message end-to-end:

dedupe -> owner echo / commands -> filter funnel -> extract -> dialog -> render.

Channel adapters (WhatsApp webhook, Gmail poller, CLI) build an InboundMessage,
call Assistant.handle(), and send whatever OutgoingMessages come back.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import datetime, timezone

from app.catalog.models import Catalog
from app.config import Settings
from app.domain import (
    ContactKind,
    ConversationStatus,
    DialogState,
    InboundMessage,
    Language,
    OutgoingMessage,
)
from app.pipeline.dialog import Greet, Handoff, next_step
from app.pipeline.extract import Extractor, RuleBasedExtractor
from app.pipeline.filter import Action, CateringClassifier, decide
from app.pipeline.respond import render
from app.store.memory import Flag, MemoryStore
from app.text import detect_language, mask_address, normalize_address

log = logging.getLogger("catering.service")

OWNER_COMMANDS = {"/bot off": ConversationStatus.HUMAN, "/bot on": ConversationStatus.BOT}


class Assistant:
    def __init__(
        self,
        catalog: Catalog,
        store: MemoryStore,
        settings: Settings | None = None,
        extractor: Extractor | None = None,
        classifier: CateringClassifier | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self.catalog = catalog
        self.store = store
        self.settings = settings or Settings()
        self.extractor = extractor or RuleBasedExtractor(catalog)
        self.classifier = classifier
        self.clock = clock

    def handle(self, msg: InboundMessage) -> list[OutgoingMessage]:
        started = time.perf_counter()
        if not self.store.mark_processed(msg.channel, msg.channel_msg_id):
            log.info("duplicate message ignored", extra={"msg_id": msg.channel_msg_id})
            return []
        self.store.remember_message(msg.channel_msg_id)

        now = self.clock()
        address = normalize_address(msg.sender)
        contact = self.store.get_or_create_contact(address, msg.sender_name)
        conv = self.store.get_or_create_conversation(contact.id, msg.channel)

        if msg.from_owner:
            self._handle_owner_message(conv, msg, now)
            return []

        reply_to_known = msg.reply_to_id is not None and self.store.is_known_message(msg.reply_to_id)
        decision = decide(
            msg,
            contact,
            conv,
            self.catalog,
            now=now,
            owner_active_hours=self.settings.owner_active_hours,
            reply_to_known=reply_to_known,
            classifier=self.classifier,
            classifier_threshold=self.settings.classifier_threshold,
        )
        log.info(
            "filter decision",
            extra={
                "sender": mask_address(address),
                "action": decision.action.value,
                "reason": decision.reason,
                "ai_used": decision.ai_used,
            },
        )

        if decision.action in (Action.IGNORE, Action.SILENT):
            return []
        if decision.action == Action.FLAG:
            self._learn_personal(contact, decision.ai_said_personal)
            self.store.add_flag(Flag(contact.id, decision.reason, msg.text[:80], now))
            return []
        if not self.settings.bot_enabled:
            self.store.add_flag(Flag(contact.id, "bot_disabled", msg.text[:80], now))
            return []

        language = detect_language(msg.text, default=contact.language or Language.HE)
        contact.language = language
        returning = contact.kind == ContactKind.CLIENT and conv.dialog_state == DialogState.NEW

        if decision.action == Action.HANDOFF:
            new_conv = conv.model_copy(deep=True)
            actions = [] if conv.greeted else [Greet(returning=returning)]
            if decision.handoff_reason:
                actions.append(Handoff(decision.handoff_reason))
            new_conv.greeted = True
            new_conv.dialog_state = DialogState.HANDED_OFF
        else:
            extraction = self.extractor.extract(msg.text, now.date())
            new_conv, actions = next_step(conv, extraction, self.catalog, language, returning)

        outgoing = render(
            actions,
            self.catalog,
            language,
            collected=new_conv.collected,
            contact_name=contact.name,
            exclude_media=set(new_conv.media_sent),
            max_media=self.settings.max_media_per_reply,
        )
        for out in outgoing:
            if out.ref_id and self.catalog.media_asset(out.ref_id):
                new_conv.media_sent.append(out.ref_id)

        if new_conv.dialog_state == DialogState.HANDED_OFF:
            new_conv.status = ConversationStatus.HUMAN
            self.store.add_flag(Flag(contact.id, f"handoff_{decision.reason}", msg.text[:80], now))
        if contact.kind == ContactKind.UNKNOWN:
            contact.kind = ContactKind.CLIENT
        if conv.dialog_state == DialogState.NEW and new_conv.dialog_state != DialogState.NEW:
            self.store.record_inquiry(contact.id)

        self.store.save_conversation(new_conv)
        self.store.save_contact(contact)
        log.info(
            "reply rendered",
            extra={
                "sender": mask_address(address),
                "messages": len(outgoing),
                "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            },
        )
        return outgoing

    def _handle_owner_message(self, conv, msg: InboundMessage, now: datetime) -> None:
        """Owner wrote in this chat (WhatsApp echo / sent mail): bot steps back."""
        command = msg.text.strip().lower()
        if command in OWNER_COMMANDS:
            conv.status = OWNER_COMMANDS[command]
            if conv.status == ConversationStatus.BOT:
                conv.last_owner_msg_at = None
                if conv.dialog_state == DialogState.HANDED_OFF:
                    conv.dialog_state = DialogState.COLLECTING
        else:
            conv.last_owner_msg_at = now
        self.store.save_conversation(conv)

    def _learn_personal(self, contact, ai_said_personal: bool) -> None:
        if not ai_said_personal or contact.kind != ContactKind.UNKNOWN:
            return
        contact.personal_strikes += 1
        if contact.personal_strikes >= self.settings.personal_strikes_to_learn:
            contact.kind = ContactKind.PERSONAL
        self.store.save_contact(contact)
