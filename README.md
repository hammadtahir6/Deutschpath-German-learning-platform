# DeutschPath
German-learning SaaS for Pakistani learners. Next.js + FastAPI + PostgreSQL.

## Status
- landing/index.html: milestone 1 static landing page
- apps/api: FastAPI skeleton (config, db, argon2 hashing, health endpoint, tests)
- apps/web: not created yet (see below)

## Setup
    cp .env.example .env
    docker compose up -d db

### API
    cd apps/api
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    pytest
    uvicorn app.main:app --reload     # http://localhost:8000/docs

### Web
    cd apps
    npx create-next-app@latest web --ts --tailwind --app --eslint
    cd web && npx shadcn@latest init && npm i motion zod react-hook-form @tanstack/react-query

### Migrations (next step)
    cd apps/api && alembic init alembic   # then point env.py at Base.metadata

## Next milestone
Port landing/index.html into Next.js, then auth + core schema.
