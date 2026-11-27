# Free Mode (zero-cost operation)

Free Mode is **on by default**. It is enforced on the server (`backend/app/services/costs.py`), not only in the interface:
nothing that can cost money runs without your explicit permission. The only charges left are the ones you approve one at a time:
Etsy's listing fee when you click **Publish to Etsy**, and a supplier's production cost when you send an order to production.

## How it is enforced

| Layer | What it does |
|---|---|
| `costs.OPS` | Every outside operation is classified: **free**, **quota** (free within a quota), **chargeable** (may cost money depending on account settings), **paid**, or **unknown** (treated as paid). |
| `costs.check` | Called by the AI router, the safety guard (all Etsy and supplier writes), market data sources and Etsy renewals. In Free Mode only free and quota operations run. Paid marketplace or supplier actions need the owner's confirmation of that one action. Anything else needs a standing exception typed in by the owner (`ALLOW COSTS`). |
| `costs.gate_http` | Called by the only outbound HTTP function (`services/http.py`) before anything is sent. Hosts not classified free are refused, so a new or forgotten integration cannot slip through. |
| Scheduled jobs | Run with an "automatic" flag (`costs.AUTOMATIC`). Paid operations never run from a schedule, exceptions included. |
| Budgets | `settings.free_limits`: AI daily and monthly limits 0, advertising budget 0, assumed advertising cost 0%, automatic supplier submission off, publish confirmation on. If the owner allows a paid AI provider, the owner's own AI limits apply to it. |
| Fallbacks | Free Mode never falls back to a paid provider. Local AI fails → the built-in rules write the text. A free source that answers *402 Payment Required* is switched off and you are told; the other sources continue. |

Switching Free Mode off needs the owner and the phrase `ALLOW COSTS`. Every refusal is written to the audit log and listed on
**Costs & Free Mode**.

## Audit of everything that could cost money

| Dependency | Before | Now | Decision |
|---|---|---|---|
| Anthropic, OpenAI APIs (text) | fallback chain after Ollama in every tier | blocked in Free Mode | 1. replaced by local Ollama; 3. optional |
| Gemini API | in the chain | blocked (free tier exists, but billing-enabled projects are charged) | 3. optional |
| OpenAI and Gemini image APIs | "Generate with AI" in Design Studio | blocked | replaced by ChatGPT by hand (prepared prompts); local generation documented as optional |
| DataForSEO | off by default | blocked | 3. optional, prepaid |
| Alura | free plan, 100 credits a month | allowed as **quota**; warning at 80%; switched off on 402 | 2. legitimate free tier |
| Pinterest Trends | free developer app | allowed as quota | 2. |
| eRank, EverBee, Semrush, Ahrefs, Etsy Plus | not integrated | not integrated | 4. not needed |
| Google Trends API | closed alpha | not available | Wikipedia, Pinterest and the Google Trending feed give free indirect signals |
| Google Keyword Planner | needs an Ads account and approved access | not available | as above |
| Etsy API | reads, drafts, publish, price, tracking | reads, drafts, price and tracking are free; **publish** and **renew** are paid and need your confirmation; automatic renewal is off | mandatory marketplace fee only |
| Etsy Ads, Offsite Ads, Etsy Plus | never used | listed as paid, never switched on | 4. |
| Printify, Printful, Gelato | catalogue, product creation, orders | catalogue and unpublished products free; orders are paid, confirmed one at a time, never automatic | standard free accounts only |
| Exchange rates | open feeds | free (ExchangeRate-API open access includes MAD; ECB) | 2. |
| S3 storage | optional | flagged as chargeable; a warning appears if configured | local disk by default |
| Celery and Redis | optional (Docker) | local | inline jobs by default |
| Hosting, database | local (`Start.cmd`) | local | no cloud needed |
| Fonts | bundled | Open Font License (OFL) files in `backend/app/assets/fonts` | free for commercial use |
| Python and npm libraries | open source | unchanged | no paid licences |

## What is free, what is limited, what cannot be automated for free

**Completely free:** local AI (Ollama), product discovery from open sources, holidays, Wikipedia interest, the Google Trending feed,
Printful and Printify catalogues, exchange rates, every calculation (fees, profit, break-even), listing writing, tags, prompts, upload checks,
PDF, spreadsheet, SVG, PNG and ZIP generation, background removal, resizing, watermarks, compliance checks, marketing text, orders,
finance, backups, local hosting.

**Free within quotas:** Alura (100 credits a month: about three full research runs), Pinterest Trends (rate limits), Etsy API (rate limits).

**Not available for free, so replaced by indirect signals:** exact Etsy search volumes and competitor sales (Alura's free plan gives
estimates within its quota), Google Trends history (closed API), Keyword Planner volumes. Ideas say which kind of evidence they rest on:
*Measured Etsy demand*, *Indirect signals only* or *No demand evidence*.

**Cannot be fully automated for free:** making pictures (you paste the prompts into ChatGPT yourself; the app never drives your ChatGPT
account), posting to social networks (text is ready to copy), Printful/Gelato product creation (one manual step in their dashboards),
anything while your computer is off.

## Local AI on this computer

Measured on 2026-11-26: 15.8 GB memory, Intel Core i5-8365U (4 cores, 8 threads), Intel UHD 620 integrated graphics (no CUDA), 11 GB free
disk, Ollama 0.40 with `qwen2.5:7b` installed.

The app reads memory, GPU and the installed models (`services/ai/local.py`) and picks per task: light (keywords, tags), standard (listings,
captions, replies, creative brief), complex (ideas, analysis). Only installed models that fit in memory are used; nothing is downloaded
automatically. On this computer a 3–4B model answers in seconds and the installed 7B model in one to four minutes, which is fine because the
work runs in the background. Suggested free download for faster short tasks: a current 4B instruction model (`ollama pull qwen3.5:4b`, or the
newest 4B in the Ollama library if that tag differs). Public CPU-only comparisons in November 2026 put Qwen3.5 4B, Gemma 4 E4B and
Phi-4-mini at the top for small models; check the Ollama library for current tags before downloading.

## Local image generation (optional, not recommended on this computer)

| Option | Licence (check before use) | On this computer |
|---|---|---|
| ComfyUI with SDXL | ComfyUI GPL-3.0; SDXL CreativeML Open RAIL++-M, which allows commercial use of outputs within its use restrictions | CPU only: several minutes per 1024 px picture; about 7 GB download |
| FLUX.1 [schnell] | Apache 2.0 | Needs about 12 GB or more of graphics memory to be practical; far too slow on CPU |
| Stable Diffusion 3.5 | Stability Community License: free under US$1M annual revenue | Same hardware limits |

ChatGPT by hand stays the recommended way. Print artwork must be generated at full size; the app never treats an upscaled picture as
print-ready.

## Free accounts you may add

None are required to start. Optional, all free: Ollama (local, no account), Etsy developer app (needed to publish), Alura free plan,
Pinterest developer app, Printify or Printful standard account (only for print on demand). Your existing ChatGPT account is used by hand.

## Installation

1. Install free: [uv](https://docs.astral.sh/uv/), Node 22+, PostgreSQL 18 binaries, and optionally [Ollama](https://ollama.com/download).
2. Double-click `Start.cmd`. It starts Ollama (if installed), the database, the API and the web app, applies database updates and opens
   the browser.
3. Optional: `powershell -ExecutionPolicy Bypass -File scripts\autostart.ps1` to start the app when you sign in to Windows.
4. Backups: `scripts\backup.ps1` (local file). Interrupted work resumes after a restart.

Background work (scheduled research, order checks) runs only while the computer is on and the app is running. There is no cloud copy.

## Money you will still spend

**Before any sale:** only Etsy's listing fee, US$0.20 per listing for four months, charged when you click **Publish to Etsy**, shown in the
preview and confirmed each time. A renewal charges it again; automatic renewal is off. Print on demand: optional samples, never ordered
automatically.

**After each order** (recorded in Finance, never hidden): Etsy transaction fee 6.5% of item and shipping; payment processing in Morocco
4.5% + 5 MAD; currency conversion 2.5% when the listing and payout currencies differ; deposit fee 20 MAD on payouts under 1,000 MAD;
Offsite Ads 15% only on orders Etsy attributes to its ads (you can opt out under US$10,000 a year in sales); refunds you choose to give;
for print on demand, the supplier's production and shipping, which you pay before Etsy pays you. Fees marked unverified in Finance
should be checked against your first Etsy statement.
