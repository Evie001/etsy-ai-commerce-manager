# Roadmap and tasks

- [x] **Phase 1 Foundation**: schema, auth and roles, settings, AI configuration, dashboard, Docker and native setup
- [x] **Phase 2 Research**: imports with provenance, scoring, gates, profitability, approval
- [x] **Phase 3 Creation**: design studio, typography, print checks, mockups, digital files, listings, compliance, export
- [x] **Phase 4 Integrations**: Etsy OAuth, drafts, publishing; supplier adapters, comparison (not run with credentials)
- [x] **Phase 5 Orders and finance**: sync, validation, fulfilment, tracking, ledger, cash flow
- [x] **Phase 6 Marketing and analytics**: campaigns, calendar, recommendations, assistant
- [x] **Phase 7 Automation and hardening**: scheduler, modes, limits, emergency stop, end-to-end tests, deployment docs
- [x] **Phase 8 Market data collection**: one-click and scheduled collection from key-free and connected sources
- [x] **Phase 11 V2 foundation**: capital policy enforced on the server, Command Center, Opportunity Intelligence with labelled evidence and decisions, unified lifecycle, Performance & Learning (experiments, decision history), scenarios, feature status, eight-section navigation
- [x] **Phase 10 Free Mode**: zero-cost default, server-side cost authorisation, local AI selection, Costs page, autostart
- [x] **Phase 9 Simple Mode**: Generate Product Ideas, automatic preparation, ChatGPT prompts, smart upload, readiness, one-click publish, durable workflows
- [x] **V3.0 first shop session**: My shop data (manual path without an API key, traffic periods, statement preview and idempotent import, profit per listing traced to the statement), Research Inbox and idea comparison with an evidence-quality gate, weekly review with prefilled experiments, readiness proof kinds and the smallest real check

## Needs you

- [ ] Your first real check (free): in the real workspace, My shop data → add one live listing, enter a week of Shop Manager figures, import your latest monthly statement and compare the profit page with Etsy line by line (see docs/FIRST_SHOP_SESSION.md)
- [ ] Optional: record money you put into the business (Money → Money position) and set any money limits you want (Settings → Money limits)

- [ ] Install Docker Desktop (if wanted) and run `docker compose up -d --build`
- [ ] Add an AI key; generate one real image and compare its logged cost with the provider's bill
- [ ] Register an Etsy developer app; connect; create one real draft and inspect it on Etsy
- [ ] Connect Printify; create one unpublished product; check the variant map
- [ ] Confirm the unverified fees and your payout schedule
- [ ] Order one sample before publishing a product

## Next engineering work

- [ ] Unify `general.working_capital` with the capital policy; apply the reserve to supplier order submission
- [ ] Permitted review source (own shop reviews) for customer complaints
- [ ] Check the statement row mapping against a real downloaded statement and adjust `statements.TITLE_MAP` if needed
- [ ] Research planning (C3) and adversarial evaluation (D); OCR for research screenshots only with a free local engine
- [ ] Typed client pages from the API schema

- [ ] Multi-property variations and GPSR fields for EU sales
- [ ] Supplier and Etsy webhooks instead of polling
- [ ] Printful mockup generator; Gelato catalogue once documentation is verified
- [ ] Batch APIs for bulk AI work
- [ ] Larger protected-term sources; trademark database lookup
- [ ] Nonce-based CSP; two-factor sign-in
- [ ] Split very long one-line JSX in the larger page files
