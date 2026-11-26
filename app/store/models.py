"""Postgres schema (SQLAlchemy 2.0). Mirrors the core entities in docs/ARCHITECTURE.md.

JSON columns use JSONB on Postgres and plain JSON elsewhere, so the schema can
also be created on SQLite in tests.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JsonType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class ContactRow(Base):
    __tablename__ = "contacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), default="unknown", index=True)
    name: Mapped[str | None] = mapped_column(String(200))
    phone_e164: Mapped[str | None] = mapped_column(String(20), unique=True)
    email: Mapped[str | None] = mapped_column(String(320), unique=True)
    language: Mapped[str | None] = mapped_column(String(2))
    google_contact_id: Mapped[str | None] = mapped_column(String(100))
    personal_strikes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    conversations: Mapped[list["ConversationRow"]] = relationship(back_populates="contact")


class ConversationRow(Base):
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("contact_id", "channel"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"), index=True)
    channel: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="bot")
    dialog_state: Mapped[str] = mapped_column(String(16), default="new")
    collected: Mapped[dict] = mapped_column(JsonType, default=dict)
    awaiting: Mapped[str | None] = mapped_column(String(32))
    last_owner_msg_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    contact: Mapped[ContactRow] = relationship(back_populates="conversations")


class MessageRow(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), index=True)
    direction: Mapped[str] = mapped_column(String(3))  # in | out
    channel_msg_id: Mapped[str] = mapped_column(String(200), unique=True)  # dedupe: no double replies
    body_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)  # Fernet, app-level encryption
    filter_decision: Mapped[str | None] = mapped_column(String(40))
    delivery_status: Mapped[str | None] = mapped_column(String(16))  # sent|delivered|read|failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class InquiryRow(Base):
    __tablename__ = "inquiries"
    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"), index=True)
    event_type: Mapped[str | None] = mapped_column(String(32))
    event_date: Mapped[date | None] = mapped_column(Date)
    guests: Mapped[int | None] = mapped_column(Integer)
    budget: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="new")


class MenuRow(Base):
    __tablename__ = "menus"
    __table_args__ = (UniqueConstraint("event_type", "kashrut", "meal_time", "style", "language"),)
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(32), index=True)
    kashrut: Mapped[str | None] = mapped_column(String(8))
    meal_time: Mapped[str | None] = mapped_column(String(16))
    style: Mapped[str | None] = mapped_column(String(16))
    language: Mapped[str] = mapped_column(String(2))
    title: Mapped[str] = mapped_column(String(200))
    file_url: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class PriceRow(Base):
    __tablename__ = "prices"
    id: Mapped[int] = mapped_column(primary_key=True)
    menu_id: Mapped[str] = mapped_column(ForeignKey("menus.id"), index=True)
    price_per_person: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="ILS")
    min_guests: Mapped[int | None] = mapped_column(Integer)
    valid_until: Mapped[date | None] = mapped_column(Date)


class FaqRow(Base):
    __tablename__ = "faq"
    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    triggers: Mapped[list] = mapped_column(JsonType, default=list)
    answer_he: Mapped[str] = mapped_column(Text)
    answer_en: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class MediaAssetRow(Base):
    __tablename__ = "media_assets"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    drive_file_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    checksum: Mapped[str | None] = mapped_column(String(64), index=True)  # skip unchanged files
    phash: Mapped[str | None] = mapped_column(String(32))  # near-duplicate detection
    kind: Mapped[str] = mapped_column(String(8))  # image | video
    file_url: Mapped[str] = mapped_column(Text)
    description_he: Mapped[str | None] = mapped_column(Text)
    description_en: Mapped[str | None] = mapped_column(Text)
    quality: Mapped[int] = mapped_column(Integer, default=3)
    people_visible: Mapped[bool] = mapped_column(Boolean, default=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    sendable: Mapped[bool] = mapped_column(Boolean, default=False)


class TagRow(Base):
    __tablename__ = "tags"
    slug: Mapped[str] = mapped_column(String(60), primary_key=True)
    category: Mapped[str] = mapped_column(String(16))
    label_he: Mapped[str] = mapped_column(String(100))
    label_en: Mapped[str] = mapped_column(String(100))


class TagSynonymRow(Base):
    __tablename__ = "tag_synonyms"
    __table_args__ = (UniqueConstraint("tag_slug", "term"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tag_slug: Mapped[str] = mapped_column(ForeignKey("tags.slug"), index=True)
    term: Mapped[str] = mapped_column(String(100))
    language: Mapped[str] = mapped_column(String(2))


class MediaTagRow(Base):
    __tablename__ = "media_tags"
    media_id: Mapped[str] = mapped_column(ForeignKey("media_assets.id"), primary_key=True)
    tag_slug: Mapped[str] = mapped_column(ForeignKey("tags.slug"), primary_key=True, index=True)
    source: Mapped[str] = mapped_column(String(8))  # manual | folder | ai
    confidence: Mapped[float | None] = mapped_column(Float)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)


class SentMediaRow(Base):
    __tablename__ = "sent_media"
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"), primary_key=True)
    media_id: Mapped[str] = mapped_column(ForeignKey("media_assets.id"), primary_key=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BusinessInfoRow(Base):
    __tablename__ = "business_info"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value_he: Mapped[str] = mapped_column(Text)
    value_en: Mapped[str | None] = mapped_column(Text)


class AuditLogRow(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor: Mapped[str] = mapped_column(String(8))  # bot | owner | system
    action: Mapped[str] = mapped_column(String(40))
    ref: Mapped[str | None] = mapped_column(String(120))  # ids only, never PII
