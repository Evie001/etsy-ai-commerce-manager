# AGENTS.md

Guide for coding agents (Codex, Claude Code) working in this repository.

## What this is

A personal Etsy business system: FastAPI + PostgreSQL backend, Next.js frontend. Read `README.md`, `ARCHITECTURE.md`,
`PROJECT_STATUS.md` and `TASKS.md` first. Design notes live in `docs/` (`SIMPLE_WORKFLOW.md`, `FREE_MODE.md`, `MARKET_DATA.md`).

## Layout

- `backend/app/api/` - HTTP routes; `backend/app/services/` - business logic; `backend/app/models/` - SQLAlchemy entities
- `backend/alembic/versions/` - migrations (numbered `0001_...`, `0002_...`; add the next number for schema changes)
- `backend/tests/` - pytest suite against a real PostgreSQL database, external services mocked with respx
- `frontend/src/app/(app)/` - pages; `frontend/src/components/` - shared UI; `frontend/e2e/` - Playwright tests
- `scripts/` - PowerShell helpers for the owner's Windows machine (dev, e2e, verify, backup)

## Commands

Backend (Python 3.12, uv), from `backend/`:

```sh
uv sync
uv run ruff check app tests
uv run alembic upgrade head   # needs ACM_DATABASE_URL pointing at PostgreSQL
uv run alembic check          # schema and migrations must agree
uv run pytest                 # full suite takes about 3 minutes
```

Tests need `ACM_DATABASE_URL`, e.g. `postgresql+psycopg://acm:acm@localhost:5432/acm_test`. Do not run two pytest runs
against the same database at once: the second one hangs.

Frontend (Node 22+), from `frontend/`:

```sh
npm ci
npx next typegen
npm run typecheck
npm run lint
npm run build
```

Browser tests: start the API on port 8000 and `npm run start` on 3000, then `npx playwright test` (see `.github/workflows/ci.yml`).

## Rules

- Safety first: Development Mode must never publish, order or charge anything real. Keep the server-side guard
  (`backend/app/services/guard.py`) and Free Mode blocks intact; never weaken them to make a test pass.
- Never commit secrets. `.env` is git-ignored; use `.env.example` for new settings.
- Every schema change needs an Alembic migration; `alembic check` must pass.
- Keep UI text plain and non-technical: the owner is not a developer.
- Add or update tests with every behaviour change; CI runs ruff, pytest, typecheck, lint, build and Playwright.

## Agent skills

### Issue tracker

Track issues and specs in GitHub Issues. See `docs/agents/issue-tracker.md` when working with tickets.

### Triage labels

Apply the label for each triage role using `docs/agents/triage-labels.md`.

### Domain docs

This repo uses a single-context layout. Before exploring the domain, follow `docs/agents/domain.md`.
