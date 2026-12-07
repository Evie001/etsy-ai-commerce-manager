# Shop Manager: Etsy business system

A personal system to run an Etsy business on evidence: find product ideas, make the products, check and publish the listings,
and learn from real results. Digital products come first; print on demand and other product types come later. Money figures
come only from what is recorded (sales, costs, deposits): the app assumes no starting budget and no spending limit, and every
limit is optional and set by the owner. Profit is a goal, not a promise.

![Home: the next step beside its proofs](docs/screenshots/proof-room/01-home-dark.png)

## What it does today

- **Home**: the one next step, shown beside a 3D stack of paper proofs, with the work that comes after it and the profit recorded so far.
- **Ideas** and the **Research Inbox**: compare phrases for one buyer, import research (CSV/XLSX or typed), and see what supports or
  speaks against each idea. Weak or practice evidence is labelled and never qualifies an idea silently.
- **Products**: approving an idea prepares the product (listing, price, ChatGPT picture prompts, files). The **Mockup bench**
  turns the artwork into listing pictures in 3D (paper, a stack, a tablet or a frame), saved as "3D render", never as a photo.
- **Listings**: every check shown beside the part of the listing it is about; publishing always waits for the owner.
- **My shop data**: choose the shop (no API key needed), add listings, enter Shop Manager figures, import the monthly statement
  and read profit per listing traced to each statement line.
- **Results**: a weekly review with one listing to look at, the possible causes and one next step, turned into an experiment.
- **Money**: profit, sales, costs, cash and payouts from recorded figures, plus optional limits (minimum reserve, listing fees,
  experiments, advertising, software) that the server enforces once the owner sets them.
- **Marketing**, **Settings**, **Costs & Free Mode**, **System status** and an activity log.

Planned, not built yet: several shops in one place, deeper AI research and competitor analysis, more product types and roles
for collaborators. See [PRODUCT.md](PRODUCT.md).

| | |
|---|---|
| ![Ideas](docs/screenshots/proof-room/10-ideas-light.png) | ![Mockup bench](docs/screenshots/proof-room/50-bench-dark.png) |
| ![Product workspace](docs/screenshots/proof-room/30-workspace-dark.png) | ![Money](docs/screenshots/proof-room/85-money-dark.png) |
| ![Sign in](docs/screenshots/proof-room/00-login-dark.png) | ![Phone](docs/screenshots/proof-room/01-home-phone.png) |

## Safety

- **Development Mode** is the default: nothing real can be published, ordered or charged through the app, whatever else is
  switched on. The owner switches to Commercial Mode after the launch readiness checks pass, the risks are acknowledged and the
  fees are reviewed. No deposit or budget is required, and every real charge still needs its own confirmation.
- **Free Mode** is on by default: paid APIs, paid data, image APIs, advertising and automatic supplier spending are blocked on the server.
- Nothing outside the app can change until both the server lock (`ACM_ALLOW_LIVE_ACTIONS=true`) and the Live switch in
  Automations are open. Publishing always needs a person: Etsy prohibits fully automated AI listings.
- You start in the **practice workspace**. Real data is kept apart and never mixed in.

## Technology

| Part | Stack |
|---|---|
| Web app | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, Base UI / shadcn components, TanStack Query |
| 3D and motion | three.js with React Three Fiber and drei (Home proofs, Mockup bench), Motion; still fallbacks without WebGL and with reduced motion |
| API | FastAPI, Python 3.12, SQLAlchemy 2, Alembic, Pydantic; managed with uv |
| Data | PostgreSQL 18; jobs in a thread pool (native) or Celery + Redis (Docker) |
| AI | Router over Ollama (local, free), Anthropic, OpenAI and Gemini, each optional |
| Tests | pytest against PostgreSQL with respx mocks; Playwright in Chrome |

Architecture: [ARCHITECTURE.md](ARCHITECTURE.md). The browser only talks to the Next.js app, which forwards `/api` to FastAPI on
the same origin. Business logic lives in `backend/app/services/`; `services/guard.py` and `services/costs.py` decide what may reach
the outside world.

```
frontend/src/app/(app)/   pages            backend/app/api/        HTTP routes
frontend/src/components/  shared UI, 3D    backend/app/services/   business logic
frontend/e2e/             Playwright       backend/alembic/        migrations
scripts/                  Windows helpers  backend/tests/          pytest suite
```

## Run it locally

### Windows, no Docker

Double-click **`Start.cmd`**. The browser opens by itself; the first start takes a minute or two. Needs
[uv](https://docs.astral.sh/uv/), Node 22+ and the PostgreSQL 18 binaries.

For development with hot reload:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
```

The script creates `.env` with unique keys, starts a private PostgreSQL cluster on port 5433 (an existing PostgreSQL service is
not touched), applies migrations and starts the API on port 8000 and the web app on port 3000. Create the owner account when asked;
a short guide then sets up the rest. **Back up `.env`**: it holds the key that decrypts stored credentials.

### Docker

```powershell
copy .env.example .env   # then set ACM_SECRET_KEY, ACM_ENCRYPTION_KEY and POSTGRES_PASSWORD
docker compose up -d --build
```

Then open http://localhost:3000.

### Environment variables

Copy [.env.example](.env.example) to `.env` and never commit `.env`. API keys for AI providers, Etsy and suppliers are not set
here: enter them in **Settings**, where they are stored encrypted.

| Variable | Purpose |
|---|---|
| `ACM_ENVIRONMENT` | `development` or `production` (production refuses default keys) |
| `ACM_SECRET_KEY` | Session signing key |
| `ACM_ENCRYPTION_KEY` | Fernet key(s) for stored credentials; comma-separated to rotate |
| `ACM_DATABASE_URL` | PostgreSQL connection string |
| `ACM_REDIS_URL`, `ACM_JOB_BACKEND` | Job backend: `inline` threads or `celery` |
| `ACM_ALLOW_LIVE_ACTIONS` | Server lock for any change at Etsy or a supplier; keep `false` |
| `ACM_COOKIE_SECURE`, `ACM_SESSION_HOURS`, `ACM_MAX_UPLOAD_MB` | Session and upload settings |
| `ACM_STORAGE_BACKEND`, `ACM_S3_*` | File storage: `local` or S3-compatible |
| `ACM_OLLAMA_BASE_URL` | Local AI (optional) |
| `POSTGRES_PASSWORD`, `PUBLIC_HOST` | Docker Compose only |

## Scripts and checks

Backend, from `backend/` (tests need `ACM_DATABASE_URL`, for example the dev cluster's `acm_test` database):

```sh
uv sync
uv run ruff check app tests
uv run alembic upgrade head && uv run alembic check
uv run pytest
```

Frontend, from `frontend/` (Node 22+):

```sh
npm ci
npm run typecheck
npm run lint
npm run build
npm run dev        # or: npm run start, after a build
```

| Script | What it does |
|---|---|
| `scripts\dev.ps1` | Database, API and web app with hot reload |
| `scripts\e2e.ps1` | Full stack in Chrome against a disposable database (ports 3010/8010) |
| `scripts\verify.ps1` | Records test evidence for the launch readiness checks |
| `scripts\backup.ps1` | Backup; `-VerifyOnly <dump>` proves it restores |
| `scripts\dev-db.ps1` | Starts or stops the private PostgreSQL cluster |
| `scripts\autostart.ps1` | Starts the app when you sign in to Windows |

Run `uv` with `UV_PROJECT_ENVIRONMENT=%LOCALAPPDATA%\etsy-acm\venv` (the scripts set it) so the environment stays out of OneDrive.
GitHub Actions ([ci.yml](.github/workflows/ci.yml)) runs ruff, migrations and `alembic check`, pytest, typecheck, lint, the
production build, `npm audit`, the Playwright suite and a Docker Compose health check on every pull request.

## Deployment

There is no hosted deployment: the app runs on the owner's computer, or on a Linux server with Docker Compose and Caddy as
described in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (`docker compose --profile production up -d --build`). CI checks the build
but deploys nothing.

## Documents

[PRODUCT](PRODUCT.md) · [DESIGN](DESIGN.md) · [ARCHITECTURE](ARCHITECTURE.md) · [PROJECT_STATUS](PROJECT_STATUS.md) · [TASKS](TASKS.md) ·
[First shop session](docs/FIRST_SHOP_SESSION.md) · [Free Mode](docs/FREE_MODE.md) · [Simplified workflow](docs/SIMPLE_WORKFLOW.md) ·
[Market data](docs/MARKET_DATA.md) · [Research and sources](docs/RESEARCH.md) · [Deployment](docs/DEPLOYMENT.md) · [Design review](design-review/README.md)

The term "Etsy" is a trademark of Etsy, Inc. This application uses the Etsy API but is not endorsed or certified by Etsy, Inc.
