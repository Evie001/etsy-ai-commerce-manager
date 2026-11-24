# Project status (2026-11-24)

The MVP acceptance criteria are met and exercised by an automated browser test. All seven phases have working code, with the
limits below.

## Evidence

| Check | Result |
|---|---|
| Backend tests (real PostgreSQL 18; external HTTP mocked) | 182 |
| Browser tests (full stack, Chrome) | 12 |
| Type check, lint, production build, migration drift | clean |
| Real local AI (Ollama qwen2.5:7b): ideas, listing, reply, assistant | worked; 1-4 minutes each on this PC |
| Backup and restore | verified by restoring into a scratch database |

## Integration truth table

| Integration | Built | Verified how | Run with real credentials |
|---|---|---|---|
| Ollama | yes | real calls | **yes** |
| Anthropic, OpenAI, Gemini | yes | SDK signatures checked; router tested with fakes | **no** |
| Etsy OAuth, drafts, publish, orders, ledger, tracking | yes | Etsy's OpenAPI document; mocked HTTP | **no** |
| Printify | yes | vendor OpenAPI; mocked HTTP | **no** |
| Printful | yes (product creation is manual) | vendor OpenAPI; payload tests | **no** |
| Gelato | orders only, experimental | docs index; payload test | **no** |
| ECB exchange rates | yes | format known | not run |
| Docker Compose, CI | written | YAML valid, image tags exist | **not run: Docker is not installed here** |
| S3 storage, Celery | written | imports only | **no** |

## Known limits

- eRank, Google Trends and Pinterest are CSV imports: no suitable public API.
- Etsy messaging has no API: replies are drafted and sent by hand. Visits have no API: typed in from Shop Manager.
- No social network is connected; marketing content is copied and posted by hand.
- `createReceiptShipment` may need separate approval from Etsy for your app.
- Etsy variations: one custom property per listing. EU GPSR fields are not sent.
- Background removal suits flat backgrounds. Illustrations are drawings, not photographs. Upscaling adds no detail.
- The protected-terms list is a small starter; it is not a trademark search.
- AI batch APIs are not used yet. The Etsy ledger type mapping needs checking against a real statement.
- Etsy limits (140-character title, 13 tags of 20) come from the listing form; the API document does not state them.

## Assumptions to confirm before going live

1. Fee rows marked third-party or unverified (Finance > Fees): transaction fee, Offsite Ads, regulatory fee, tax on fees.
2. Payout delay, reserve and whether Moroccan VAT applies to Etsy fees.
3. Etsy's API terms allow your intended use; the page refused automated reading.
