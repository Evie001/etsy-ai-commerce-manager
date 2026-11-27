# AI Commerce Intelligence & Execution System

A personal system to build a sustainable, profitable Etsy business from $100 of starting capital. Priorities: preserve capital,
find opportunities backed by evidence, keep positive unit economics, make original products, run controlled experiments and learn from
real results. Digital products first; print on demand is secondary until capital and demand exist. Profit is a goal, not a promise.

## Start (Windows, no Docker)

**Double-click `Start.cmd`.** Your browser opens by itself. If an older copy of the app is still running, it is restarted with the current code. The first start, and the first after an update, takes a minute or two.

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

## Free Mode (default)

The app costs nothing to run: local AI (Ollama), open data, local database and files. Paid APIs, paid data, image APIs, advertising and
automatic supplier spending are blocked on the server. The only money spent is what you confirm yourself: Etsy's listing fee when you
publish, and a supplier's bill when you send an order to production. See **Costs & Free Mode** in the app and [Free Mode](docs/FREE_MODE.md).
Optional: `scripts\autostart.ps1` starts the app when you sign in to Windows.

## Normal use

The app has eight sections, in the order of the business: **Command Center**, **Opportunity Intelligence**, **Product Studio**,
**Listings & Launch**, **Finance & Risk**, **Growth & Marketing**, **Performance & Learning**, **Settings & Integrations**.

1. On the Command Center, click **Find My Next Business Opportunity**. It reviews your results and capital, collects permitted market data,
   challenges every idea against your capital policy and recommends only what passes. It may say that nothing is worth doing yet.
2. Open an opportunity: every line says whether it is observed, calculated, an estimate, an AI hypothesis or unknown, with the arguments
   against. Decide: Approve for development, Investigate further, Monitor, Insufficient evidence or Reject. Your reason is kept.
3. Approving prepares the product (listing, price, ChatGPT image prompts, files). Paste the prompts into ChatGPT and upload the pictures.
4. In **Preview & publish**, check fees, margin and the publishing cost, write your own creative contribution and confirm. Publishing is
   refused if it would break your listing budget or reserve.
5. In **Performance & Learning**, enter visits, run one experiment at a time and follow the recommendations once there is enough evidence.

The $100 is a **planned** allocation until you record the deposit in **Finance & Risk → Capital & budgets**. Change the limits in
**Settings → Capital policy**. **Settings → System status** shows what really works today. Press **Ctrl+K** to find anything.

You start in **practice mode**. Real data is separate and never mixed in.

## Safety

**Development Mode** is the default: nothing real can be published, ordered or charged through the app, whatever else is switched on.
Commercial Mode is activated by the owner only, after the checks in **Command Center > Launch readiness** pass and a real deposit is recorded.
Run `powershell -ExecutionPolicy Bypass -File scripts\verify.ps1` to record test evidence for those checks.
Plan and status: [DEVELOPMENT_ROADMAP](DEVELOPMENT_ROADMAP.md) · [BUSINESS_READINESS](BUSINESS_READINESS.md).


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
[Free Mode](docs/FREE_MODE.md) · [Simplified workflow](docs/SIMPLE_WORKFLOW.md) · [Market data](docs/MARKET_DATA.md) · [Research and sources](docs/RESEARCH.md) · [Deployment](docs/DEPLOYMENT.md)

The term "Etsy" is a trademark of Etsy, Inc. This application uses the Etsy API but is not endorsed or certified by Etsy, Inc.
