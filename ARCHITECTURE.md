# Architecture

```
Browser ── Next.js 16 (UI, same-origin /api proxy) ── FastAPI ── PostgreSQL 18
                                                        │  └─ jobs: thread pool (native) or Celery + Redis (Docker)
                                                        ├─ AI router ── Anthropic · OpenAI · Gemini · Ollama
                                                        └─ guard ── Etsy API · Printify · Printful · Gelato
```

| Path | Responsibility |
|---|---|
| `backend/app/models` | Schema. Every business number carries `environment` and `nature` |
| `backend/app/services/finance.py` | FX, fees, profit, ledger, cash flow (Decimal, no AI) |
| `services/research.py`, `opportunities.py` | Evidence import, scoring, mandatory gates |
| `services/compliance.py` | Policy, IP and field rules; `state_hash` |
| `services/studio.py`, `imaging.py`, `digital.py`, `listings.py` | Product creation |
| `services/etsy`, `services/suppliers` | Integration adapters |
| `services/orders.py` | Intake, fulfilment, tracking, privacy purge |
| `services/ai` | Router, providers, prompts |
| `services/guard.py` | Authorisation, spend limits, idempotency |
| `services/tasks.py`, `jobs.py` | Background jobs and scheduler |
| `services/workflow.py` | Durable, resumable multi-step workflows (discover, prepare, publish) on top of jobs |
| `services/discovery.py`, `launch.py` | Generate Product Ideas; automatic preparation, readiness, preview, one-click publish |
| `services/creative.py`, `intake.py` | ChatGPT creative brief and prompts (versioned); drag-and-drop classification and checks |
| `api/simple.py` | Simple Mode API (`/api/simple/...`) |
| `services/costs.py`, `api/costs.py` | Free Mode: cost classification of every outside operation, enforcement, Costs page |
| `services/ai/local.py` | Hardware detection and local model choice for Ollama |
| `agents/registry.py` | The 14 agents and what each cannot do |
| `services/shopdata.py`, `api/shopdata.py` | My shop data: shop choice, manual listings, setup steps, traceable profit per listing (`/api/shopdata/...`) |
| `services/traffic.py` | Shop Manager figures per period: impressions, views, visits, favourites, orders, units kept apart; overlaps never added |
| `services/statements.py` | Etsy statement: tolerant reading, row-by-row preview, owner choices, idempotent commit, trace to the statement line |
| `services/inbox.py`, `services/ideas.py`, `api/inbox.py` | Research Inbox (paste, CSV/XLSX, mapping, correction, duplicates), evidence per idea, evidence-quality gate, comparison |
| `services/review.py` | Weekly review: one listing first, observation, hypotheses, one advisory next action |
| `frontend/src/app/(app)` | One folder per sidebar page; product workspace in `products/[id]`; `shop` (My shop data), `research/inbox`, `opportunities/compare` |

## Decisions

1. **Agents are responsibilities, not free-running bots.** They exchange database rows and Pydantic models. No model has
   tools that act on the outside world, so injected text has nothing to trigger.
2. **One choke point for side effects.** `guard.authorize` (emergency stop → live locks → mode → permission), spend limits
   under a database lock, then `guard.once`. The idempotency key is committed *before* the call. An ambiguous result
   (timeout after send) blocks repeats until a person states what happened.
3. **Approval is bound to content.** `state_hash` fingerprints listing, images, design and files. Any change voids the
   compliance verdict and the approval.
4. **Simulation and live never mix.** Column plus check constraint; every query filters on it. Simulated AI output works only in
   simulation and simulated art can never pass compliance.
5. **Missing evidence scores zero.** A price derived from the target margin earns no score and cannot open the profitability gate.
6. **Fees are dated, sourced rows.** Before the first recorded version the earliest one applies; never zero.
7. **No invented FX.** A missing rate is an error. MAD is manual because the ECB does not publish it.
8. **Competitor listings are not stored.** Only totals and a price median, with source and time.
9. **Inline job runner** besides Celery so the app runs natively without Redis. Same handlers; a job is claimed atomically, and an
   interrupted job is failed for review, never silently rerun.
10. **Same-origin proxy** instead of CORS: SameSite=Strict HttpOnly session cookie plus a CSRF header.
11. **Etsy OAuth by pasted URL.** Etsy requires HTTPS redirects; pasting the address avoids a public callback for local use.
13. **Guidance is derived, not stored.** `services/guide.py` computes next steps and checklists from facts, so they cannot go stale.
12. **Automation may submit supplier orders, never publish.** See `guard.ALWAYS_HUMAN`.
14. **Workflows coordinate, services decide.** A workflow step only calls existing services. Steps store their own status, so a
    restart resumes at the first unfinished step; external steps stay behind `guard.once`, so an interrupted call is reconciled by a
    person rather than repeated. Optional steps cannot block publishing.
15. **Two content bindings at publish.** The preview fingerprint must match at confirmation, and `state_hash` must still match while
    publishing. The owner types the creative contribution; the app never writes or approves it.
16. **Free Mode is enforced at two choke points.** Named operations pass `costs.check` (router, guard, sources, Etsy renewals); every
    outbound HTTP request passes `costs.gate_http` before it is sent. Scheduled jobs carry an "automatic" flag and can never use a paid
    operation. Unknown hosts are treated as paid.

17. **Money rules are one rule in one place.** `capital.check_spend` decides whether a planned expense respects the limits the owner
    set (minimum reserve and per-kind limits). Opportunity gates, publishing and experiment budgets call it; the interface only explains
    it. No starting budget, reserve or limit is assumed: an empty limit means "no limit", and money figures come only from recorded
    entries. Real charges are still stopped by Development Mode, Free Mode and the owner's confirmation (`guard.py`).
18. **One lifecycle, computed.** `services/lifecycle.py` maps opportunity and product states onto a single business lifecycle instead of
    adding a second state machine. Decisions are stored with their reason and evidence (`decisions`).
19. **Features report their own status.** `intelligence.features` derives Fully functional / Connected to real data / Partially
    implemented / Awaiting configuration / In development / Practice data from the configuration, and every main page shows it.

20. **One importer, one ledger.** The statement preview and the quick import share `statements.read`; a booked row's identity
    (`stmt:<hash>`, numbered for identical rows) is the duplicate guarantee across re-imports and overlapping files. A sale
    without an order becomes an order once (`orders.process`), so revenue, the app's fee estimate (replaced by the statement for
    the days it covers) and the statement's real fees all land in the existing ledger. Profit per listing is read from there.
21. **Traffic is never inflated.** `traffic_periods` store what Shop Manager reported for a defined period; empty is unknown.
    Overlaps are not added, partial periods are not split, an all-time counter becomes a period only as a difference, and the
    Etsy API's `views` counter is stored as views (migration 0007 moved older rows), never as visits. Conversion is computed
    only when orders and visits describe the same listing and days.
22. **Weak evidence never qualifies silently.** `ideas.gate` adds an *Evidence quality* gate: fresh demand measured on Etsy
    passes; estimates, outside signals, practice data or old figures need an acknowledgement stored with the decision; expired
    figures fail. A figure the owner labels as outside Etsy never stands in for Etsy demand, competition or price.
23. **Proof kinds are never merged.** Readiness items carry `evidence_kind` (development test, practice run, live read-only,
    owner-reviewed, real reconciliation). Only a real request from a real (`live`) shop records a live verification.

## Security summary

Argon2 passwords; hashed session tokens; Fernet-encrypted credentials, OAuth tokens and buyer addresses (key rotation supported;
the public default key is refused for credentials); content-sniffed uploads, SVG upload refused, bomb limits; sandboxed asset
responses; CSP; rate limits; timeouts; log redaction; roles; audit log; buyer data erased after retention.

## Adding a supplier or AI provider

Implement `SupplierAdapter` and add it to `REGISTRY` plus `CREDENTIAL_FIELDS`. For AI, add a class to `PROVIDERS` and rows in AI models.
