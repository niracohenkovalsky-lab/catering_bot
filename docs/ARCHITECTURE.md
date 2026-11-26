# Architecture

## Request path (live, latency-sensitive)

1. **Webhook** (WhatsApp) or **poller** (Gmail) receives a message. The webhook verifies the `X-Hub-Signature-256` HMAC, stores the message id (unique, so a duplicate does nothing) and answers `200` within milliseconds.
2. The message goes onto a **queue** (SQS). A worker picks it up and retries with backoff on failure; after repeated failures it goes to a dead-letter queue, so no message is lost.
3. **Debounce:** customers often send several short messages in a row. The worker waits about 30 seconds after the last one and handles them as one turn.
4. The **filter funnel** (`app/pipeline/filter.py`) decides: ignore, stay silent, flag, hand off, or answer.
5. The **extractor** turns text into structured fields (`Extraction`). It is rule-based today; an LLM implementation must return the same schema.
6. The **dialog engine** (`app/pipeline/dialog.py`) is a pure function: `(conversation, extraction, catalog) -> (new conversation, actions)`.
7. The **responder** (`app/pipeline/respond.py`) renders actions with templates and catalog data, then the channel adapter sends them.

Targets (from the NFR): a full reply within 10 s, a holding message if processing passes 10 s, and an alert plus fallback at 60 s. "Sent to provider" and "delivered/read" are tracked separately using WhatsApp status webhooks.

## Offline path (cost-sensitive, never blocks customers)

- **Contacts sync** (Google People API): marks Family/Staff and imports names. Names that contain an event word, such as "Dana bar mitzvah", mark the contact as a client.
- **History backfill** (once, at onboarding): imports WhatsApp Coexistence history (about 6 months) and Gmail threads. It creates contacts and inquiries and marks chats the owner is actively handling as `human`.
- **Drive ingestion + photo tagging:**
  1. List the chosen folders, then use the changes feed for incremental runs. Skip files whose checksum hasn't changed.
  2. Folder and file names → tags, for free.
  3. Resize, strip GPS data, perceptual hash for near-duplicates.
  4. Vision model (batch API), constrained to the tag vocabulary. Returns tags, confidence, quality, `people_visible`, and short descriptions in Hebrew and English.
  5. Owner review page. Only `approved AND sendable` media can be sent.

## Data model

```mermaid
erDiagram
  CONTACTS ||--o{ CONVERSATIONS : has
  CONVERSATIONS ||--o{ MESSAGES : contains
  CONTACTS ||--o{ INQUIRIES : makes
  MENUS ||--o{ PRICES : priced_by
  MEDIA_ASSETS ||--o{ MEDIA_TAGS : tagged
  TAGS ||--o{ MEDIA_TAGS : labels
  TAGS ||--o{ TAG_SYNONYMS : known_as
  CONVERSATIONS ||--o{ SENT_MEDIA : sent
  MEDIA_ASSETS ||--o{ SENT_MEDIA : sent_in

  CONTACTS {
    int id PK
    string kind "client|family|staff|personal|unknown|blocked"
    string phone_e164 UK
    string email UK
    string language
    int personal_strikes
  }
  CONVERSATIONS {
    int id PK
    int contact_id FK
    string channel
    string status "bot|human|closed"
    string dialog_state
    jsonb collected
    timestamp last_owner_msg_at
  }
  MESSAGES {
    int id PK
    int conversation_id FK
    string channel_msg_id UK
    bytes body_encrypted
    string filter_decision
    string delivery_status
  }
  INQUIRIES {
    int id PK
    int contact_id FK
    string event_type
    date event_date
    int guests
    string status
  }
  MENUS {
    string id PK
    string event_type
    string kashrut
    string meal_time
    string style
    string language
    bool active
  }
  PRICES {
    int id PK
    string menu_id FK
    float price_per_person
    int min_guests
  }
  MEDIA_ASSETS {
    string id PK
    string drive_file_id UK
    string checksum
    string phash
    int quality
    bool people_visible
    bool approved
    bool sendable
  }
  TAGS {
    string slug PK
    string category
    string label_he
    string label_en
  }
  TAG_SYNONYMS {
    int id PK
    string tag_slug FK
    string term
  }
  MEDIA_TAGS {
    string media_id FK
    string tag_slug FK
    string source "manual|folder|ai"
    float confidence
  }
  SENT_MEDIA {
    int conversation_id FK
    string media_id FK
  }
```

`faq`, `business_info` and `audit_log` are standalone tables (see `app/store/models.py`).

## Why these choices
See the ADRs in [docs/adr](adr):
1. [Official WhatsApp Cloud API with Coexistence](adr/0001-whatsapp-cloud-api-coexistence.md)
2. [Deterministic dialog, no agent framework](adr/0002-deterministic-dialog.md)
3. [PostgreSQL](adr/0003-postgresql.md)
4. [Lambda + SQS, no workflow engine yet](adr/0004-hosting-and-workflows.md)
5. [No RAG / vector DB in the MVP](adr/0005-no-rag.md)
