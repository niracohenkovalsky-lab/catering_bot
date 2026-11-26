"""Core domain types shared by every layer. No I/O here."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Channel(StrEnum):
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    CLI = "cli"


class Language(StrEnum):
    HE = "he"
    EN = "en"


class ContactKind(StrEnum):
    CLIENT = "client"
    FAMILY = "family"
    STAFF = "staff"
    PERSONAL = "personal"  # learned: not a customer
    UNKNOWN = "unknown"
    BLOCKED = "blocked"


DO_NOT_ANSWER = frozenset(
    {ContactKind.FAMILY, ContactKind.STAFF, ContactKind.PERSONAL, ContactKind.BLOCKED}
)


class MessageKind(StrEnum):
    TEXT = "text"
    VOICE = "voice"
    IMAGE = "image"
    VIDEO = "video"
    DOCUMENT = "document"
    STICKER = "sticker"
    REACTION = "reaction"
    OTHER = "other"


class EventType(StrEnum):
    WEDDING = "wedding"
    BAR_MITZVAH = "bar_mitzvah"
    BAT_MITZVAH = "bat_mitzvah"
    BRIT = "brit"
    KIDDUSH = "kiddush"
    SHEVA_BRACHOT = "sheva_brachot"
    ENGAGEMENT = "engagement"
    SHABBAT = "shabbat"
    OTHER = "other"


class Kashrut(StrEnum):
    MEAT = "meat"
    DAIRY = "dairy"


class MealTime(StrEnum):
    MORNING = "morning"
    EVENING = "evening"
    SHABBAT = "shabbat"


class HandoffReason(StrEnum):
    BOT_QUESTION = "bot_question"
    HUMAN_REQUEST = "human_request"
    PHONE = "phone"
    AVAILABILITY = "availability"
    BUDGET = "budget"
    VOICE = "voice"
    NO_MENU = "no_menu"
    NO_PRICE = "no_price"
    UNCLEAR = "unclear"
    CONTINUATION = "continuation"


class ConversationStatus(StrEnum):
    BOT = "bot"
    HUMAN = "human"
    CLOSED = "closed"


class DialogState(StrEnum):
    NEW = "new"
    COLLECTING = "collecting"
    MENU_SENT = "menu_sent"
    HANDED_OFF = "handed_off"


class InboundMessage(BaseModel):
    """A channel-agnostic incoming message (built by the WhatsApp/Gmail adapters)."""

    channel: Channel
    channel_msg_id: str
    sender: str  # phone (E.164) or lowercase email
    sender_name: str | None = None  # name as saved in the owner's contacts
    kind: MessageKind = MessageKind.TEXT
    text: str = ""
    received_at: datetime
    from_owner: bool = False  # WhatsApp "message echo" / mail sent by owner
    is_group: bool = False
    reply_to_id: str | None = None  # WhatsApp context.id / email In-Reply-To
    headers: dict[str, str] = Field(default_factory=dict)  # email headers
    email_category: str | None = None  # gmail: primary/promotions/updates/social


class Contact(BaseModel):
    id: int
    address: str
    name: str | None = None
    kind: ContactKind = ContactKind.UNKNOWN
    language: Language | None = None
    personal_strikes: int = 0  # times the AI judged a message personal


class EventDetails(BaseModel):
    event_type: EventType | None = None
    guests: int | None = None
    event_date: date | None = None
    kashrut: Kashrut | None = None
    meal_time: MealTime | None = None
    style: str | None = None
    budget: int | None = None


class Conversation(BaseModel):
    id: int
    contact_id: int
    channel: Channel
    status: ConversationStatus = ConversationStatus.BOT
    dialog_state: DialogState = DialogState.NEW
    collected: EventDetails = Field(default_factory=EventDetails)
    awaiting: str | None = None
    greeted: bool = False
    clarify_count: int = 0
    menus_sent: list[str] = Field(default_factory=list)
    media_sent: list[str] = Field(default_factory=list)
    last_owner_msg_at: datetime | None = None


class OutgoingMessage(BaseModel):
    kind: MessageKind
    text: str = ""
    file_url: str | None = None
    ref_id: str | None = None  # menu id / media id, for audit and sent_media
