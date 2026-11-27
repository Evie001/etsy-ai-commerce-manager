# Market data collection

**Market Intelligence → choose a period → Fetch Market Data.** One job discovers keywords, asks every connected source, refreshes
supplier costs, removes duplicates, verifies, analyses, creates ideas, applies the existing gates and ranks them.

## Sources (researched 2026-11-25)

| Source | Measures | Access | Cost | Verified |
|---|---|---|---|---|
| Holidays (Nager.Date) | dates | open | free | **live** |
| Google Trending Now feed | minimum searches, all topics, today | open | free | **live** |
| Wikimedia pageviews | a topic's share of phone reading, 24 months | open | free | **live** |
| Printful catalogue | production cost, stock | open | free | **live** |
| Printful shipping | shipping cost, delivery days | free token | free | mocked only |
| Alura | Etsy searches, competing listings, average price (its estimates) | API key | free plan: 100 credits a month | mocked; contract and terms read |
| Pinterest Trends | growth of Pinterest searches, today | developer app and token | free | mocked; OpenAPI read |
| DataForSEO | Google Ads volumes, 12 months | account | $0.09 per 1,000 keywords, $50 prepaid | mocked; documentation read |
| Printify | shipping and availability of saved offers | token | free | mocked |
| Etsy search totals | listings, price median | **Etsy's written permission** | free | mocked only; off |
| eRank | - | no public API found | - | unavailable; CSV import remains |
| Google Trends API | - | closed alpha, by application | - | unavailable; CSV import remains |
| Google Keyword Planner | - | brand verification, Basic access, approved use | - | unavailable; DataForSEO carries the same data |

Evidence: [Alura API terms](https://docs.alura.io/legal/api-terms) (own-business research allowed, 24-hour limit on storing raw data, no bulk copying),
[Alura API](https://www.alura.io/mcp.md), [Etsy API terms](https://www.etsy.com/legal/api/) (analytics and automated analysis need written
permission), [Pinterest trends](https://developers.pinterest.com/docs/api/v5/trending_keywords-list/),
[Google Ads access levels](https://developers.google.com/google-ads/api/docs/api-policy/access-levels),
[Google Trends API](https://developers.google.com/search/apis/trends), [DataForSEO pricing](https://dataforseo.com/pricing/keywords-data/google-ads).

## Rules the code enforces

- A figure is stored with source, detail, what it measures (`scope`), country, the date it describes (`observed_on`), when it was fetched,
  confidence and nature. Missing, negative, future or malformed values are rejected. A reported zero is kept.
- `search_volume` means Etsy only. Google volumes are `google_searches`. In scoring: Etsy volume, then Google Trends (cap 60), Google
  searches (70), Pinterest growth (45), Wikipedia (35). Each is named in the evidence.
- Suggested keywords, from AI or the built-in lists, live in `keyword_candidates`. One is *confirmed* only when a source returned a figure for that exact
  phrase. *Topic only* means general interest. Protected names and prohibited items are rejected before any lookup.
- Sources that know only today are skipped for a period that has ended.
- Wikipedia: phone views (desktop contains automated traffic), as a share of the whole site, against the same months last year; jumps
  above 2.5× are not interpreted.
- Costs are reserved under a database lock before a request. Limits are per source, per day and month. Paid sources are off by default and
  never run in practice mode. Nothing is ever purchased. AI calls stay inside the AI limits.
- One failing source never stops the others; records that arrived before a failure are kept. An emergency stop or Stop takes effect between steps.
- Alura figures expire after 24 hours: hidden at once, deleted within a minute while the app runs, or at the next start. Copies quoted on ideas go too, and
  such an idea needs fresh data before it can be approved. Backups made in between still contain them.
- A rejected or approved idea is never created again. A second fetch refreshes instead of duplicating.
- Scheduled runs need Semi-automatic or Autonomous mode and the app to be running. Publishing still needs a person.

## Setup

1. Works at once with the free open sources, giving weak, clearly labelled ideas.
2. **Alura** (recommended): create a free account, then Settings → API in Alura, paste the key in **Settings → Data sources → Alura → Connect**, Test. A default run uses
   at most 30 credits, so the free plan covers about three full runs a month.
3. **Printful** (needed for profit on printed products): create a private token and paste it in **Settings → Suppliers**.
4. Optional: Pinterest, DataForSEO, Printify.
5. Automations → **Automatic market research** for a schedule.

## Code

`services/market/store.py` (validation, duplicates, budgets, expiry), `sources.py` (registry and adapters), `collect.py` (the run),
`api/market.py`, migration `0002`, `components/market.tsx`, tests `test_market.py` and `zzz-market.spec.ts`. To add a source: a
`Source` entry, an adapter that calls `store.put`, its name in `RETRIEVE`, and a case in `test`.
