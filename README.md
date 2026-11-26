# Catering Assistant

A customer-service assistant for a catering business. It answers WhatsApp and Gmail inquiries in Hebrew (English ready), sends the right **approved** menu and photos, and hands over to the owner whenever a human should answer.

The design goal is **predictable behaviour at near-zero cost**: AI is used only where it adds clear value (understanding free-form Hebrew, tagging photos offline), and every business decision is made in plain, tested code.

## Highlights
- **Same phone number and email as today.** WhatsApp Cloud API in *Coexistence* mode next to the WhatsApp Business app; Gmail API on the existing inbox.
- **Cost funnel.** Family, staff, banks, newsletters, groups and chats the owner is handling are filtered out by free rules. Only unclear messages reach a small AI classifier.
- **Deterministic dialog.** A pure-function state machine picks the menu, the photos and the next question. The AI never writes replies.
- **No invented facts.** Replies come from templates, filled only from the catalog. Prices exist only in the `prices` table; when there is no price, the bot hands over.
- **Owner stays in control.** The bot goes silent as soon as the owner writes in a chat. `/bot off` and `/bot on` per chat, plus a global kill switch.
- **Honest.** The bot never claims to be human. If asked, it says it's a digital assistant and hands the chat to the owner.

## Architecture

```mermaid
flowchart TB
  subgraph External["External services"]
    WA[WhatsApp Cloud API]
    GM[Gmail API]
    GC[Google Contacts]
    GD[Google Drive]
  end

  WA -->|webhook| WH["Webhook (FastAPI)<br/>verify signature + dedupe"]
  GM --> GP[Gmail poller]
  WH --> Q[(Queue - SQS)]
  GP --> Q

  subgraph Worker["Worker (Lambda)"]
    F[Filter funnel] --> D[Dialog state machine] --> R[Responder<br/>templates + catalog]
  end
  Q --> F
  R -->|reply| WA
  R -->|reply| GM

  D -. extract only .-> LLM[Small LLM]
  F -. unclear only .-> LLM
  F --> DB[(Postgres)]
  D --> DB
  R --> MS[(Media store<br/>Drive / S3)]

  GC --> J[Sync + tagging jobs<br/>nightly, offline]
  GD --> J
  J --> V[Vision model] --> DB
  J --> MS

  F & D & R --> MON[Monitoring<br/>logs, Sentry, alerts]
```

### The decision funnel

```mermaid
flowchart TB
  IN[Incoming message] --> S1{Family / staff /<br/>learned personal?}
  S1 -- yes --> STOP[No reply - $0]
  S1 -- no --> S2{Automated sender<br/>or noise?}
  S2 -- yes --> STOP
  S2 -- no --> S3{Owner handling<br/>this chat?}
  S3 -- yes --> STOP
  S3 -- no --> S4{Continues a chat<br/>the bot never saw?}
  S4 -- yes --> HO[Hand off to owner]
  S4 -- no --> S5{Open conversation,<br/>event word in contact name,<br/>or catering keyword?}
  S5 -- yes --> DLG[Dialog engine replies]
  S5 -- no --> S6{Small AI check<br/>~$0.0005}
  S6 -- confident catering --> DLG
  S6 -- otherwise --> FLAG[No reply, flagged for owner]
```

More detail, including the database ERD: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Design decisions: [docs/adr](docs/adr).

## Status

| Milestone | State |
|---|---|
| 1. Domain model, catalog, Postgres schema | done |
| 2. Deterministic dialog, templates, CLI simulator | done |
| 3. LLM extractor + classifier (behind `Extractor` / `CateringClassifier` interfaces), eval harness | next |
| 4. Filter funnel | done (contacts sync from Google is next) |
| 5. WhatsApp Cloud API webhook (test number) | planned |
| 6. Gmail poller + threaded replies | planned |
| 7. Drive ingestion, AI photo tagging, review page | planned |
| 8. Monitoring, daily owner summary | planned |
| 9. Coexistence onboarding, history backfill, observe-only week, AWS deploy | planned |

## Run it locally

Requires Python 3.11+.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest                           # unit tests
python -m app.cli                # chat with the bot in the terminal ($0, no WhatsApp, no AI)
```

Simulator options:

```bash
python -m app.cli --name "Dana bar mitzvah Haifa"   # a saved contact with an event word
python -m app.cli --kind family                     # you are on the do-not-answer list
```

Inside the chat: `/owner <text>` simulates the owner writing (the bot steps back), `/owner /bot on` hands the chat back, `/voice` simulates a voice note, `/state` shows what the bot has collected.

Example:

```
you> מתכננת בר מצווה ל-120 איש בערב
bot> היי, תודה שפנית לקייטרינג לדוגמה!
bot> מצורף התפריט שלנו לבר מצווה:
bot> [PDF] תפריט בר מצווה – ערב https://files.example/menus/barmitzvah-evening.pdf
bot> וכמה תמונות מאירועים שלנו:
bot> [image] https://files.example/media/barmitzvah-01.jpg
bot> מה התאריך של האירוע?
```

## Project layout

```
app/
  domain.py            core types (messages, contacts, conversations, enums)
  text.py              Hebrew normalization, prefix-aware keyword matching, PII masking
  catalog/             approved menus, prices, FAQ, tags, media + validation and search
  pipeline/filter.py   the decision funnel
  pipeline/extract.py  message -> structured fields (rule-based; LLM plugs in here)
  pipeline/dialog.py   pure, deterministic state machine
  pipeline/respond.py  actions -> messages, from templates only
  templates/           he.yaml / en.yaml reply wording (owner-editable)
  store/               in-memory store + Postgres schema (SQLAlchemy)
  service.py           orchestration: dedupe -> owner echo -> filter -> extract -> dialog -> render
  cli.py               terminal chat simulator
data/catalog.example.yaml   synthetic catalog (the real one is gitignored)
tests/                      unit + end-to-end tests
docs/                       architecture and ADRs
```

## Security and privacy
- No real customer data or secrets in the repository: `.env`, `data/` (except the synthetic example) and private eval data are gitignored.
- Phone numbers and emails are masked in logs (`+97250***4567`).
- Only media marked `approved` **and** `sendable` can ever be sent. Photos showing guests are not sendable until the owner approves them.
- The LLM sees only the current message and a schema. It has no tools and no data access, so prompt injection has nothing to reach.
- Planned: Fernet encryption of stored message bodies, webhook HMAC verification, least-privilege OAuth scopes, a retention job.
