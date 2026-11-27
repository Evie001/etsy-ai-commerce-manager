# Business readiness

The live, evidence-based view is **Command Center > Launch readiness** (`/readiness`). This file explains how it works and what it
cannot know. Updated 2026-11-26.

## Three statuses that must not be confused

| Status | Meaning | Current |
|---|---|---|
| Development complete | Required software implemented and tested without spending money | **No** — phases C–H of DEVELOPMENT_ROADMAP.md are not done |
| Ready for controlled production verification | Ready for a limited, explicitly authorised real-world test with disclosed risks | **No** |
| Commercially validated | Real integrations, transactions and outcomes verified after activation | **No** — impossible before real sales |

## Modes

- **Development Mode** (default, current): no real publication, supplier order, paid API call or advertisement can happen through the
  application, whatever other settings say. Practice mode, free read-only data and local AI work. Every refusal is audited.
- **Commercial Mode**: only the owner can activate it, after the critical checks pass, a real capital deposit is recorded, every disclosed
  risk is acknowledged and fees are reviewed. It publishes and spends nothing by itself. Any operator can return to Development Mode at once.

## How each check is evaluated

From real state (database migration, backups, owner accounts, encryption key, stuck workflows, fee verification, exchange-rate age, stored
observations, Etsy credentials, recorded capital) or from recorded test results (`scripts\verify.ps1` writes JUnit files to
`verification/`). A check whose tests were not run is **Not tested**, never Passed.

## Production verifications that cannot be done for free (disclosed risks)

1. Real Etsy draft and publication: each publication costs a listing fee. Tested only with mocked Etsy responses.
2. Real Etsy statement reconciliation: the ledger type mapping is tested with fixtures only.
3. Real supplier order: costs money; tested with mocked APIs (only relevant for print on demand).
4. Fee rules marked third-party or unverified must be checked against Etsy's fee page or the first statement.

## Owner actions before activation

Record the real starting capital (only when you decide to start), back up and verify a restore, confirm the fee rules, refresh the
exchange rate, connect the Etsy shop with a free developer key, run `scripts\verify.ps1`.
