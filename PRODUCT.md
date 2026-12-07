# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

The primary user is the owner of an Etsy business. They work through research, product creation, listing, and review themselves. The interface uses plain language so they can run the business without developer knowledge. The owner remains the only user for now; collaborators and roles are a future capability (see below).

## Product Purpose

Help the owner decide which products are worth making, bring them to Etsy, and learn from what shoppers do. Original digital products are the primary focus. Print on demand and other product categories are future expansions.

Money is managed from real figures: actual expenses, revenue, profit per listing, return on investment, and overall business performance. The app does not assume a starting budget or a spending limit. Success means products that earn a positive margin and decisions to keep, revise, or stop that are based on recorded results.

## Positioning

Shop Manager connects the reason for making a product to the results of selling it. The owner can compare ideas with their source evidence, prepare and review a listing, then trace recorded profit to Etsy statement lines and turn a weekly finding into an experiment. The workflow supports manual shop and listing setup, traffic entry, and statement import without an Etsy API key.

## Operating Context

- The app runs in a browser and supports local Windows use. The owner starts in the practice workspace. Real shop data lives in a separate workspace.
- The work follows Research → Product → Listing → Results → Decision. The owner can import or enter research, record why they approved an idea, prepare files and listing copy, and publish manually on Etsy or explicitly confirm publication through the app when live actions are enabled.
- **My shop data** links listings, Shop Manager traffic figures, and monthly statements. The owner previews statement rows and resolves ambiguous entries before import. Repeat imports avoid double booking.
- The weekly review leads with the listing that needs attention, the observation behind it, and one next action. The owner can turn that recommendation into an experiment and record a decision with its reason.

## Capabilities and Constraints

### Now (required today)

- **Development Mode** is the default and blocks live publishing, ordering, and charges. **Free Mode** is on by default and enforces cost restrictions on the server. Live publishing requires owner review and explicit confirmation of the current listing.
- The app manages one Etsy shop today.
- No predefined starting budget or spending limit. Financial figures come from recorded expenses, revenue, and Etsy statements. Keep expected profit, recorded profit, and cash movements distinct.
- Label research with its source, age, and evidence kind. Weak evidence requires acknowledgement before approval. Expired evidence blocks approval until refreshed. Missing traffic figures are unknown, and overlapping periods are counted once at most.
- Product preparation can draft copy, prompts, and files. The owner supplies their own creative contribution and reviews the listing before publication.
- The Mockup bench turns uploaded artwork into 3D listing pictures. Each one is saved as a "3D render", tied to the newest artwork version, and never treated as a photo of the real item.

### Future direction (not committed, not built unless listed under Now)

The app should evolve toward:

- Managing several Etsy shops from one place.
- AI-assisted market, niche, and product research.
- Competitor intelligence and keyword analysis.
- Automated product creation and listing optimisation.
- Deeper financial analytics and profitability tracking.
- Workflow automation that still asks the owner to approve consequential actions, such as publishing, spending, ordering, or changing a live listing.
- Integrations with external services and AI providers.
- Collaboration with role-based permissions.
- Print on demand and other product categories beyond digital products.

## Brand Commitments

- The app's browser title is **Shop Manager**.
- Use plain, specific wording for an owner running a shop. Explain the next action, what needs their attention, and why it matters in familiar shop terms.
- The owner requires a distinctive, premium 3D visual identity that conveys intelligence, precision, and control. It should feel immersive and visually sophisticated without compromising usability.

## Evidence on Hand

- [First shop session](docs/FIRST_SHOP_SESSION.md) documents the manual workflow and a worked statement example using browser-test data.
- [Project status](PROJECT_STATUS.md) records practice runs, mocked integration tests, and the local AI checks. [Business readiness](BUSINESS_READINESS.md) documents the proof needed for commercial use, including real financial reconciliation.

## Product Principles

1. **Show the next decision.** Lead with the action that matters now and the observation or requirement behind it.
2. **Make the evidence traceable.** Show where figures came from, how current they are, and what remains unknown. Distinguish practice results from real shop results.
3. **Keep the owner in control of money and actions.** Show what a choice would cost and what it returned, and require the owner's confirmation before publishing or any other consequential action, including automated ones.
4. **Learn from one change at a time.** Give each experiment a reason and a success criterion, then keep the outcome with the decision.

## Accessibility & Inclusion

Target **WCAG 2.2 AA**. In particular:

- Full keyboard navigation and screen reader support.
- Text that can be resized, and sufficient colour contrast.
- Layouts that work on phones, tablets, and small laptops.
- Respect reduced-motion preferences. Every interactive 3D element has an accessible non-3D alternative.
- Good performance on lower-powered devices.
- Charts and data visualisations are accessible, and feedback states are clear.
