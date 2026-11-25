# Etsy AI Commerce Manager

Plan, create, launch and run an Etsy business from one interface: market evidence → scored ideas → designs → listings →
compliance → Etsy → orders → finance → recommendations. Print-on-demand and digital products first; craft supplies supported.

## Start (Windows, no Docker)

**Double-click `Start.cmd`.** Your browser opens by itself. The first start, and the first after an update, takes a minute or two.

Needs [uv](https://docs.astral.sh/uv/), Node 22+ and PostgreSQL 18 binaries.

For development with hot reload:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
```

Create the owner account when asked; a short guide then sets everything up. The script creates `.env` with unique keys, a private PostgreSQL
cluster on port 5433 (your existing PostgreSQL service is not touched), applies migrations and starts everything.
**Back up `.env`**: it holds the key that decrypts your stored credentials.

## Start (Docker)

```powershell
copy .env.example .env   # then set ACM_SECRET_KEY, ACM_ENCRYPTION_KEY and POSTGRES_PASSWORD
docker compose up -d --build
```

## First steps in the app

1. The welcome guide asks about practice or real shop, the exchange rate, your cash and AI, and can load sample data.
2. The home page always says what to do next. **Create a product** walks through five steps with a live preview.
3. Press **Ctrl+K** to find anything. The question marks explain words. **Simple view** folds away rarely used controls.

You start in **practice mode**. Real data is separate and never mixed in.

## Safety

Nothing outside the app can change until *both* the server lock (`ACM_ALLOW_LIVE_ACTIONS=true`) and the Live switch in
Automations are open. Publishing always needs a person, in every mode: Etsy prohibits fully automated AI listings.

## Tests

```powershell
cd backend;  uv run pytest                                       # needs scripts\dev-db.ps1 start
powershell -ExecutionPolicy Bypass -File scripts\e2e.ps1         # full stack in Chrome, disposable database
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1      # backup; -VerifyOnly <dump> proves it restores
```

Run `uv` with `UV_PROJECT_ENVIRONMENT=%LOCALAPPDATA%\etsy-acm\venv` (the scripts set it) so the environment stays out of OneDrive.

## Documents

[ARCHITECTURE](ARCHITECTURE.md) · [PROJECT_STATUS](PROJECT_STATUS.md) · [TASKS](TASKS.md) ·
[Research and sources](docs/RESEARCH.md) · [Deployment](docs/DEPLOYMENT.md)

The term "Etsy" is a trademark of Etsy, Inc. This application uses the Etsy API but is not endorsed or certified by Etsy, Inc.
