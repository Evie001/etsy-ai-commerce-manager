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
| `agents/registry.py` | The 14 agents and what each cannot do |
| `frontend/src/app/(app)` | One folder per sidebar page; product workspace in `products/[id]` |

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

## Security summary

Argon2 passwords; hashed session tokens; Fernet-encrypted credentials, OAuth tokens and buyer addresses (key rotation supported;
the public default key is refused for credentials); content-sniffed uploads, SVG upload refused, bomb limits; sandboxed asset
responses; CSP; rate limits; timeouts; log redaction; roles; audit log; buyer data erased after retention.

## Adding a supplier or AI provider

Implement `SupplierAdapter` and add it to `REGISTRY` plus `CREDENTIAL_FIELDS`. For AI, add a class to `PROVIDERS` and rows in AI models.
