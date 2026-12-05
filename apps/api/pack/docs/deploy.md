# Deploying DeutschPath

## Website (now)
1. Push the repo to GitHub.
2. Vercel -> New Project -> import the repo, Root Directory: apps/web.
3. Add the NEXT_PUBLIC_* values from .env.local.example in Project Settings -> Environment Variables.
   Only real contact details; empty values are hidden.
4. Before launch: have the Privacy policy and Terms reviewed by a qualified legal adviser.

## API (when you connect the app)
- Host FastAPI on Render/Railway/Fly with a managed Postgres (Neon, Supabase, or the host's own).
- Set ENVIRONMENT=production (turns on Secure cookies), DATABASE_URL, SECRET_KEY, CORS_ORIGINS=https://your-domain.
- Run migrations on deploy: alembic upgrade head
- Web and API should share a parent domain (e.g. app.example.com / api.example.com) so the SameSite=Lax cookie works.
- The in-memory rate limiter is per-process; move to Redis before running more than one worker.
