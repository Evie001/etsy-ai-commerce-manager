# Business readiness

The live, evidence-based view is **Command Center > Launch readiness** (`/readiness`). This file explains how it works and what it
cannot know. Updated 2026-11-27.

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

## Five kinds of proof, never merged

Each check shows the kind of proof behind it, with its date and scope:

| Kind | Meaning |
|---|---|
| Development test | Automated tests on this computer; Etsy, suppliers and AI were simulated. Proves the code, not the integration |
| Practice run | The workflow ran in the practice workspace (for example a practice publication against the local stand-in, or a practice statement import). Stays labelled practice |
| Live read-only check | A real request to the real service succeeded (only from a real shop; a practice or mocked shop never records it) |
| Checked by you | Fee rules you confirmed, a backup you verified |
| Real financial reconciliation | Your real Etsy statement imported in the real workspace and reconciled |

For a digital-only shop (Settings › Preferences: digital only) the supplier checks are **Not applicable**.

## How each check is evaluated

From real state (database migration, backups, owner accounts, encryption key, stuck workflows, fee verification, exchange-rate age, stored
observations, Etsy credentials, recorded capital) or from recorded test results (`scripts\verify.ps1` writes JUnit files to
`verification/`). A check whose tests were not run is **Not tested**, never Passed.

## Production verifications that cannot be done for free (disclosed risks)

1. Real Etsy draft and publication: each publication costs a listing fee. Tested only with mocked Etsy responses.
2. Real Etsy statement reconciliation: the ledger type mapping is tested with fixtures and practice runs only; the manual path
   (My shop data) is ready for your first real statement.
3. Real supplier order: costs money; tested with mocked APIs (only relevant for print on demand).
4. Fee rules marked third-party or unverified must be checked against Etsy's fee page or the first statement.

## The smallest real verification (when you choose to launch)

Shown in the app under *Before launch*. Steps 1–7 cost nothing and send nothing to Etsy.

1. Back up and verify a restore (`scriptsackup.ps1`, then `scriptsackup.ps1 -VerifyOnly <file>`).
2. Confirm the fee rules (Money › Fees) against Etsy's fee page.
3. Switch to the real workspace and record your real deposit, only for money you really set aside.
4. My shop data: name your shop and add one listing that already exists on Etsy.
5. Enter one week of Shop Manager figures for it.
6. Import your latest real monthly statement; check the preview, resolve every row, import.
7. Compare the profit page with Etsy line by line: this is the first real financial reconciliation.
8. Optional, free: connect read-only Etsy access and click Check connection.
9. Only then, if you choose: Commercial Mode. Activation itself publishes and spends nothing.

## Owner actions before activation

Record the real starting capital (only when you decide to start), back up and verify a restore, confirm the fee rules, refresh the
exchange rate, connect the Etsy shop with a free developer key, run `scripts\verify.ps1`.
