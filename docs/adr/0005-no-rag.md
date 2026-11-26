# ADR 0005 — No RAG or vector database in the MVP

**Status:** accepted

## Context
The bot must answer only with approved content, and the content set is small: tens of menus, a few FAQ answers, and a few thousand photos.

## Decision
- Content is **classified ahead of time** into a fixed tag vocabulary with synonyms. Menus and FAQ are hand-curated, and photos are tagged by a vision model then reviewed by the owner.
- At chat time, retrieval is a **keyword → tag → SQL** lookup, which takes milliseconds and costs nothing.
- No embeddings, no vector database, no generated answers.

## Revisit when
Customers regularly ask for things the tag vocabulary can't express, such as visual similarity ("something like this photo"). `pgvector` in the same Postgres instance would then be the first step, not a separate vector store.
