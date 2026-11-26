# ADR 0001 — Official WhatsApp Cloud API with Coexistence

**Status:** accepted

## Context
The owner has used one phone number for years for customers, staff and family, and will not change it. Automation must not put that number at risk.

## Decision
Move the number to the free WhatsApp Business app on the same phone (chat history is kept) and connect it to the Meta Cloud API in **Coexistence** mode. The owner keeps using the phone as before. The API receives incoming messages plus "echoes" of the owner's own messages, which the bot uses to step back.

## Alternatives rejected
- **Unofficial linked-device tools (GOWA, Baileys):** they work with regular WhatsApp, but break WhatsApp's terms and risk a ban of the owner's long-time number.
- **Assistant mode** (the bot drafts, the owner taps send): zero risk, but not automatic.
- **A new business number:** rejected by the owner.

## Consequences
- Development and testing use Meta's free test number. The real number is connected only after validation.
- To verify before onboarding: Coexistence availability in the owner's country, and its feature limits (groups aren't delivered to the API).
- Inbound messages arrive only by webhook, since Meta has no inbox-polling API.
