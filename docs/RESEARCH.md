# Verified facts and sources (checked 2026-11-24)

Confidence: **A** primary source read directly · **B** primary source seen through search excerpts · **C** press or third party.

## Etsy policy

| Fact | Effect here | Conf. | Source |
|---|---|---|---|
| Fully automated AI listings without human creative input are prohibited | Recorded contribution and human approval in every mode | C | [valueaddedresource](https://www.valueaddedresource.net/etsy-bans-ai-patterns/) |
| AI-generated patterns, recipes and instructions are banned (22 Oct 2026) | Blocked in compliance | C | [valueaddedresource](https://www.valueaddedresource.net/etsy-bans-ai-patterns/), [Digital Commerce 360](https://www.digitalcommerce360.com/2026/10/26/etsy-ai-policy/amp/) |
| AI use in creating the product must be disclosed; prompt bundles prohibited | Disclosure enforced; bundles blocked | C | [TechCrunch](https://techcrunch.com/2024/07/09/etsy-new-seller-policy-2024-generative-ai), as above |
| One unedited photo for most listings; POD on standard products may use authorised mockups (revised 7 Nov 2026) | Photo rules per business model | C | [valueaddedresource](https://www.valueaddedresource.net/etsy-bans-ai-patterns/), [Printful](https://www.printful.com/blog/etsy-ai-policy) |
| POD partners must be disclosed | Required in compliance | C | [Printful](https://help.printful.com/hc/en-us/articles/360014067639) |

`etsy.com/legal/*` returns 403 to automated readers. **Read [Creativity Standards](https://www.etsy.com/legal/creativity),
[fees](https://www.etsy.com/legal/fees) and [API terms](https://www.etsy.com/legal/api) yourself before going live.**

## Etsy API (A: [OpenAPI document](https://www.etsy.com/openapi/generated/oas/3.0.0.json))

- `x-api-key: keystring:shared_secret`; OAuth 2 with PKCE; HTTPS redirect; 1 h access and 90 day refresh tokens
  ([authentication](https://developer.etsy.com/documentation/essentials/authentication/)).
- Draft needs quantity, title, description, price, who_made, when_made, taxonomy_id. Up to 20 images; alt text 500.
- Title: %, :, & and + once each. Tags: letters, numbers, spaces, hyphen, apostrophe, ™ © ®.
- Personalization is its own endpoint; legacy fields error ([migration](https://developer.etsy.com/documentation/tutorials/personalization-migration/)).
- Physical items need shipping and readiness profiles ([listings](https://developer.etsy.com/documentation/tutorials/listings/)).
- Tracking endpoint may return 403 for unapproved apps ([fulfillment](https://developer.etsy.com/documentation/tutorials/fulfillment/)).

## Fees for a Moroccan seller

| Fee | Value | Conf. | Source |
|---|---|---|---|
| Payment processing | 4.5% + 5 MAD on the order total | B | [Etsy Help](https://help.etsy.com/hc/en-us/articles/115015628847) |
| Deposit | 20 MAD under 1,000 MAD; minimum 20 MAD | B | [Etsy Help](https://help.etsy.com/hc/en-us/articles/360046998234) |
| Conversion | 2.5% when listing and payout currencies differ | B | [Etsy Help](https://help.etsy.com/hc/en-us/articles/115014483627) |
| Listing | $0.20 | B | [Etsy](https://www.etsy.com/legal/fees) |
| Transaction | 6.5% of item and shipping | C | [Printful](https://www.printful.com/uk/blog/how-much-does-etsy-take-per-sale) |
| Offsite Ads, regulatory, tax on fees | not confirmed | none | off by default |

## Suppliers and AI

- Printify (A, [docs](https://developers.printify.com/)): 600 requests/min, catalogue 100/min, User-Agent required; catalogue has no production prices.
- Printful (A, [docs](https://developers.printful.com/docs/)): 120/min; orders are drafts until confirmed; only confirmed orders are charged.
- Gelato (B, [docs](https://developers.gelato.com/docs/)): draft orders, PATCH to confirm. Bodies not verified.
- AI prices (A): [OpenAI](https://developers.openai.com/api/docs/pricing), [Gemini](https://ai.google.dev/gemini-api/docs/pricing), Anthropic documentation.
  Gemini 3.8 Flash's introductory price ends 2026-12-31; the later price is stored.
- Google Trends API: closed alpha ([Google](https://developers.google.com/search/apis/trends)). Pinterest Trends: limited, restricted
  ([Pinterest](https://developers.pinterest.com/docs/analytics-and-reports/trends/)). eRank: no public API found.
