# Architecture
Modular monolith. apps/web (Next.js App Router, TS strict) talks to apps/api (FastAPI)
over REST at /api/v1. PostgreSQL via SQLAlchemy 2 + Alembic.
Revision engine: deterministic (SM-2/FSRS + error-tag counters). AI tutor and billing
sit behind provider interfaces and stay disabled until configured.
