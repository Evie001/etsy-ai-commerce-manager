# Development roadmap (V3 master plan)

Status values: **Done** (implemented and covered by passing tests), **Partial**, **Not started**, **Blocked** (needs credentials, money or
an owner decision). The additional development budget is **$0**. Since 2026-12-07 the app assumes no starting budget: money figures come from recorded entries and every money limit is optional (migration 0008).
Updated 2026-11-27.

| Phase | Version | Status |
|---|---|---|
| A. Financial integrity and development lock | V2.1 | **Done** |
| B. Integration readiness | V2.2 | Implemented; full verification run pending (live verification needs the owner's free Etsy key and shop consent) |
| B+. First real shop data workflow (manual path, traffic periods, statement preview, traceable profit) | V3.0 | **Done** (practice and fixtures; a real statement is the owner's step) |
| C. Market intelligence (Research Inbox, source reliability, research planning) | V3.0 | **Partial**: Research Inbox, evidence kinds, idea comparison and the evidence-quality gate are done; research planning and OCR are not started |
| D. Opportunity intelligence (adversarial evaluation, versioned scoring, feasibility) | V3.1 | Not started |
| E. Digital product production (specifications, spreadsheet engine, QA, package export) | V3.2 | Not started |
| F. Execution readiness (manual export fallback, simulated order lifecycle) | V3.3 | Not started |
| G. Marketing and learning (diagnosis, experiment statistics, historical intelligence) | V4.0 | **Partial**: weekly review with diagnosis, prefilled experiments, before/during comparison with limitations and keep/revise/stop/inconclusive are done; statistics and historical intelligence are not started |
| H. Commercial readiness verification | V4.1 | Not started |

## Phase A — V2.1 Financial integrity and development lock (Done)

| # | Task | Priority | Depends on | Status | Implementation | Tests | Acceptance criteria |
|---|---|---|---|---|---|---|---|
| A1 | Repository audit | P0 | — | Done | Found two capital authorities (`general.working_capital` used by cash flow and supplier orders, `services/capital.py` used by the Command Center and publishing); supplier orders ignored the reserve; listing fees had no reservation; Free Mode exceptions or Free Mode off could re-enable paid calls; viewers could spend AI capacity | — | Findings recorded here and in PROJECT_CONTEXT Part 0b |
| A2 | Single capital authority | P0 | A1 | Done | `services/capital.py` defines planned capital, deposits, withdrawals, revenue, expenses, contribution, realized profit, pending payouts, committed, reserved, total capital, available cash, spendable, reinvested and reinvestable profit. `general.working_capital` removed; `finance.available_capital`, `finance.cash_flow`, `guard.check_supplier_budget`, setup and the welcome guide all use the authority | `test_v3::test_one_authority_for_available_cash`, `test_pending_payouts_are_never_spendable`, `test_supplier_order_respects_the_reserve`, `test_operations::test_insufficient_capital` | One definition of available cash; deposits, withdrawals and payouts are never profit; pending revenue is never spendable |
| A3 | Development Mode (global, default) | P0 | — | Done | `services/business.py`; enforced in `guard.authorize` (every live action, before the live latch), `costs.allowed` (every paid, chargeable or unknown operation, outranking Free Mode exceptions and Free Mode off), `costs.gate_http` (non-GET to marketplace and supplier hosts, except quotes and OAuth) | `test_development_mode_outranks_every_switch`, `test_http_layer_refuses_marketplace_writes_in_development`, `test_free_operations_and_practice_keep_working`, `test_practice_lifecycle_runs_in_development_mode` | Live writes and paid calls impossible through the app; practice workspace and free reads keep working; every refusal is audited |
| A4 | Commercial Mode activation and lock | P0 | A3, B1 | Done | Owner only; needs passing critical readiness checks, acknowledgement of every disclosed risk, fee review and the phrase `ACTIVATE COMMERCIAL MODE`. Activation opens nothing. Any operator can lock back instantly | `test_commercial_mode_stays_locked_until_every_condition`, `test_activation_needs_risks_and_capital_then_lock_is_immediate` | Cannot be activated by accident or by an operator; returning to the locked state is one click |
| A5 | Transaction-safe reservations | P0 | A2 | Done | `commitments` table (migration 0005): reserved → committed → settled, or released / unknown, one row per key; all spending decisions serialised by a per-workspace advisory lock. Used by publishing (listing fee), experiment budgets; supplier orders use the same lock and the fulfilment states | `test_reservation_is_idempotent_and_counts_against_the_budget`, `test_concurrent_reservations_cannot_share_the_same_money`, `test_unknown_charge_keeps_holding_money_until_resolved`, `test_ambiguous_publication_never_retries_the_charge`, `test_experiment_budget_is_held_then_released`, `test_reserve_is_never_spent` | No double hold, no concurrent overspend, no automatic retry of an ambiguous charge |
| A6 | Unknown fees are never zero | P0 | A5 | Done | Publishing refuses when the listing fee rule is missing (`fee_unknown`) | `test_unknown_listing_fee_is_never_zero` | — |
| A7 | Withdrawals | P1 | A2 | Done | `POST /api/capital/withdrawal`; refused below the reserve | `test_withdrawal_cannot_break_the_reserve` | — |
| A8 | Viewer cannot spend AI | P1 | — | Done | `/api/assistant` requires an operator | `test_viewer_cannot_spend_ai_capacity` | — |
| A9 | Listing renewal through the capital authority | P2 | A5 | Not started | Renewal is not offered by the app (auto-renew off, `etsy.renew` blocked in Development Mode) | — | Reserve before any renewal the app may offer later |

## Phase B — V2.2 Integration readiness (Partial)

| # | Task | Priority | Status | Notes / blockers |
|---|---|---|---|---|
| B1 | Launch Readiness framework | P0 | Done | `services/readiness.py`, `/readiness`, Command Center summary. Statuses: Passed, Failed, Not tested, Awaiting credentials, Requires owner action, Deferred production verification, Not applicable. Evidence from system state and JUnit files written by `scripts/verify.ps1`. Never 100% with a blocking item. Tested by `test_readiness_is_never_complete_without_evidence` |
| B2 | Verification runner | P0 | Done | `scripts/verify.ps1` runs the backend suite and the browser suite and stores JUnit evidence in `verification/` |
| B3 | Etsy read-only sync (listing import, status sync, views/favourites differences, scope report, shop selector) | P1 | Implemented | `services/etsy/sync.py`, `services/integrations.py`; tests `test_phase_b.py`. Live verification: needs the owner's shop consent |
| B4 | Statement CSV import and reconciliation | P1 | Implemented with a realistic fixture | `services/statements.py`; not yet checked against a real downloaded statement |
| B5 | Guided configuration, diagnostics and manual fallbacks | P2 | Implemented | Settings > Integrations: implementation vs live verification, setup steps, fallbacks, first-test needs |
| B6 | Startup restarts an app older than the code | P1 | Implemented | `scripts/dev.ps1` compares `/api/health` `started_at` with source files |

## V3.0 first shop session (2026-11-27)

| # | Task | Status | Implementation | Tests |
|---|---|---|---|---|
| S1 | One entry point and setup steps | Done | Home: workflow strip and My shop data card; `/shop`; `services/shopdata.py` derives the steps | `test_shopdata::test_empty_workspace_shows_the_first_step`, browser `zzzzz-journey` |
| S2 | Manual path without an API key | Done | Manual shop, listing by Etsy address, cost per sale, live-since date, link an app product to its listing | `test_first_session_without_an_api_key_reaches_a_traced_profit` |
| S3 | Traffic periods | Done | `traffic_periods` (migration 0007), views kept apart from visits, overlaps not added, counters as differences, compatible conversion only | `test_traffic_periods_never_inflate_totals`, `test_conversion_only_when_figures_are_compatible`, `test_counters_and_bad_figures` |
| S4 | Statement preview, choices, idempotent commit | Done | `statements.preview/commit`, statement-derived orders, fees attributed to order or listing, shop-level rows, trace to line | `test_ambiguous_rows_wait_for_the_owner_and_errors_say_what_to_fix`, `test_overlapping_statement_books_only_new_rows` |
| S5 | Expected vs actual profit, certainty | Done | `shopdata.profit`: per listing, shop-level, cash movements, reconciliation status with reasons | `test_missing_cost_is_reported_before_the_result_is_called_reconciled` |
| C1 | Research Inbox | Done | `services/inbox.py`: paste, CSV/XLSX, mapping, correction, duplicates, retention, median of asking prices | `test_research_inbox.py` |
| C2 | Ideas for a buyer, comparison, evidence gate | Done | `services/ideas.py`, `/opportunities/compare`, decision snapshot | `test_measured_etsy_evidence_qualifies_and_the_decision_can_be_reopened`, `test_expired_evidence_blocks_approval` |
| G1 | Weekly review | Done | `services/review.py`, Results › Weekly review, Home › This week | `test_weekly_review.py` |
| G2 | Experiments from a recommendation | Done | prefilled form, start-now baseline, limitations, verdicts with reason, history | `test_experiment_from_a_recommendation_to_a_decision` |
| H1 | Readiness evidence kinds | Done | `evidence_kind` per item, digital-only N/A, practice runs, smallest real check | `test_launch_readiness.py` |

## Phases C–H (remaining)

Planned tasks are listed in the V3 master plan sections 9–33 and 45–47. Dependencies: C before D (evidence before evaluation), E needs
D's approved opportunities and specifications, F needs E's packages, G needs F's simulated lifecycle, H needs all.
Next: the owner's first real statement in the real workspace (see BUSINESS_READINESS.md), then C3 research planning and D
(adversarial evaluation). Deferred on purpose: new AI providers, paid acquisition, new integrations and broad redesigns.
