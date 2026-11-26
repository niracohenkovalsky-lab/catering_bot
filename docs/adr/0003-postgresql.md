# ADR 0003 — PostgreSQL as the single database

**Status:** accepted

## Context
The data is relational:
- contacts → conversations → messages
- media ↔ tags (many-to-many)
- menus chosen by several attributes

The system also needs uniqueness (no double replies), transactions (two workers must never answer the same message), and free-form queries (tag search, reports).

## Decision
PostgreSQL, hosted on Neon or Supabase (free tier) at first, with Docker locally.

## Why not NoSQL
- **DynamoDB:** cheap and serverless, but many-to-many tag search and changing query needs are awkward.
- **MongoDB:** document flexibility is already covered by Postgres `JSONB`.

## Why not MySQL
Postgres offers several things MySQL lacks or does less well:
- `JSONB` with GIN indexes
- array types
- `pg_trgm` fuzzy matching (Hebrew spelling variants)
- full-text search
- `pgvector` if semantic search is ever justified
- `SELECT ... FOR UPDATE SKIP LOCKED` for job processing
- strong free serverless hosting

## Consequences
One database to run, back up and secure. The schema is in `app/store/models.py`; JSON columns fall back to plain JSON on SQLite for tests.
