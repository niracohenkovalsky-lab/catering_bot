"""In-memory store used by tests and the CLI simulator.

The Postgres implementation (app/store/models.py + a repository) exposes the
same methods; the service only depends on this interface.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app.domain import Channel, Contact, ContactKind, Conversation


@dataclass
class Flag:
    contact_id: int
    reason: str
    text_preview: str
    at: datetime


@dataclass
class MemoryStore:
    contacts: dict[str, Contact] = field(default_factory=dict)
    conversations: dict[tuple[int, Channel], Conversation] = field(default_factory=dict)
    processed_ids: set[str] = field(default_factory=set)
    known_message_ids: set[str] = field(default_factory=set)
    flags: list[Flag] = field(default_factory=list)
    inquiries: dict[int, int] = field(default_factory=dict)  # contact_id -> number of past inquiries
    _next_id: int = 1

    def _id(self) -> int:
        value = self._next_id
        self._next_id += 1
        return value

    # Idempotency: True the first time an id is seen, False for duplicates.
    def mark_processed(self, channel: Channel, channel_msg_id: str) -> bool:
        key = f"{channel}:{channel_msg_id}"
        if key in self.processed_ids:
            return False
        self.processed_ids.add(key)
        return True

    def remember_message(self, channel_msg_id: str) -> None:
        self.known_message_ids.add(channel_msg_id)

    def is_known_message(self, channel_msg_id: str) -> bool:
        return channel_msg_id in self.known_message_ids

    def get_or_create_contact(self, address: str, name: str | None = None) -> Contact:
        contact = self.contacts.get(address)
        if contact is None:
            contact = Contact(id=self._id(), address=address, name=name)
            self.contacts[address] = contact
        elif name and not contact.name:
            contact.name = name
        return contact

    def set_contact_kind(self, address: str, kind: ContactKind, name: str | None = None) -> Contact:
        contact = self.get_or_create_contact(address, name)
        contact.kind = kind
        return contact

    def save_contact(self, contact: Contact) -> None:
        self.contacts[contact.address] = contact

    def get_or_create_conversation(self, contact_id: int, channel: Channel) -> Conversation:
        key = (contact_id, channel)
        conv = self.conversations.get(key)
        if conv is None:
            conv = Conversation(id=self._id(), contact_id=contact_id, channel=channel)
            self.conversations[key] = conv
        return conv

    def save_conversation(self, conv: Conversation) -> None:
        self.conversations[(conv.contact_id, conv.channel)] = conv

    def add_flag(self, flag: Flag) -> None:
        self.flags.append(flag)

    def past_inquiries(self, contact_id: int) -> int:
        return self.inquiries.get(contact_id, 0)

    def record_inquiry(self, contact_id: int) -> None:
        self.inquiries[contact_id] = self.inquiries.get(contact_id, 0) + 1
