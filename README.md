# Research Paper Analyzer

Personal research assistant platform: ingests and structurally decomposes
math/physics papers, checks research ideas against literature + your own
corpus for novelty, and grows a persistent knowledge base over time.

Status: **Phase 1 (Auth & Foundation) complete.** Ingestion, novelty-check,
visualization, and corpus features are not yet built — see `pipeline (current)`
for the full staged plan.

## Stack

- **Backend**: FastAPI + SQLAlchemy + PostgreSQL + Alembic
- **Frontend**: Next.js 15 (App Router) + TypeScript
- **Auth**: argon2 password hashing, JWT access/refresh tokens with rotation,
  httpOnly cookies (frontend never touches raw tokens in JS)

## Prerequisites

- Python 3.11+
- Node.js 20+
- Docker (for local Postgres) — or your own Postgres instance

## Setup

### 1. Database

```bash
docker compose up -d
```

This starts Postgres on `localhost:5432` with user/password `postgres` and
database `research_analyzer` (see `docker-compose.yml`). If you're using your
own Postgres instance instead, just point `DATABASE_URL` at it in step 2.

### 2. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env — at minimum, set JWT_SECRET_KEY to a real random value:
#   openssl rand -hex 32

alembic revision --autogenerate -m "initial schema"
alembic upgrade head

uvicorn app.main:app --reload --port 8000
```

Backend is now running at `http://localhost:8000`. API docs at
`http://localhost:8000/docs`.

### 3. Frontend

```bash
cd frontend
npm install

echo "BACKEND_URL=http://localhost:8000" > .env.local

npm run dev
```

Frontend is now running at `http://localhost:3000`.

## Verifying it works

1. Go to `http://localhost:3000/register`, create an account
2. Log in at `/login`
3. You should land on `/dashboard`, showing your email and role
4. Check `audit_log` in Postgres — you should see `user_registered` and
   `user_logged_in` rows tied to your user id

## Project layout

```
backend/
  app/
    core/       — config, security (hashing/JWT), auth dependency injection
    db/         — SQLAlchemy engine/session setup
    models/     — User, RefreshToken, AuditLog
    schemas/    — Pydantic request/response models
    routers/    — API routes (auth.py for now; ingestion/novelty/corpus
                  routers get added here in later phases)
    services/   — business logic (audit.py — reusable logging used by
                  every future service)
  alembic/      — DB migrations

frontend/
  app/
    api/auth/   — Next.js API routes that proxy to the backend and manage
                  httpOnly cookies (tokens never reach client-side JS)
    login/, register/, dashboard/  — pages
  lib/          — shared config
```

## Design notes / decisions made

- **Role model**: single enum column (`admin` / `researcher`) on `users`,
  not a separate roles table. Simple for single-user-now, and an easy
  migration to a join table later if multi-role-per-user is ever needed.
- **Token storage**: httpOnly cookies set by Next.js API routes, not
  localStorage. The frontend never handles raw JWTs in client JS — this
  mitigates XSS-based token theft.
- **Refresh rotation**: every `/auth/refresh` call revokes the used refresh
  token and issues a brand new access+refresh pair. The frontend's
  `/api/auth/refresh` route updates both cookies accordingly — if you're
  extending this, remember a refresh response always carries a new refresh
  token too, not just a new access token.
- **Audit log schema**: generic (`action_type`, `target_id`, `extra_data`
  JSONB) on purpose, so Phase 3's novelty-check logging and Phase 4's
  watchlist alerts can reuse it without a migration.

## Known gaps / things to check before relying on this

- **Not tested against real Postgres in this environment** — no Postgres
  or network access was available in the sandbox this was built in. Model
  metadata was verified structurally (table/column/FK inspection) and all
  auth logic (hashing, JWT issuance/decoding, tamper rejection) was
  functionally tested, but the actual `alembic upgrade head` +
  register/login/refresh flow against a live Postgres instance has not
  been run end-to-end. Do this first after cloning.
- **Frontend has two unresolved npm audit findings** (moderate/high,
  in Next's PostCSS-related build tooling) that only resolve on Next.js 16,
  a recent major version not adopted here to avoid unvetted breaking
  changes this early. These are build-tooling issues, not a runtime
  auth vulnerability — worth revisiting with `npm audit` before
  production deployment.
- **CORS/cookie settings assume `localhost` dev** — `sameSite: "lax"` and
  `secure: production-only` will need review once this is deployed
  somewhere with a real domain, especially if frontend and backend end up
  on different domains (you'd likely need `sameSite: "none"` + `secure: true`
  + proper CORS credentials config).
