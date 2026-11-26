# ADR 0002 — Deterministic dialog engine, no agent framework

**Status:** accepted

## Context
The business requires that the bot never invents prices or services, follows fixed rules, and behaves predictably. The conversation itself is a short, fixed process: identify the event, narrow the menu variant, send the menu and photos, collect guests and date, answer FAQs, and hand over.

## Decision
- The dialog is a **pure Python function** `next_step(conversation, extraction, catalog, language, returning) -> (conversation, actions)`. The same input always gives the same output, and every transition is unit-tested.
- The AI's only job on the live path is **extraction**: free-form Hebrew in, a fixed pydantic `Extraction` out, at temperature 0, with no tools and no data access.
- Replies are rendered from **owner-editable templates** and catalog data only.

## Alternatives considered
- **LangChain / LangGraph / autonomous agents:** these add abstraction and non-determinism without adding control for a flow this small. LangGraph is a reasonable candidate if the flows later become long, branching or multi-step.

## Consequences
- The rule-based extractor works with no AI at all (cost $0). An LLM extractor is a drop-in for messages the rules can't parse, and is checked with an eval set.
- New behaviour means new code plus tests, not prompt tweaks.
