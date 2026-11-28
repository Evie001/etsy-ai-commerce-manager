# Your first shop session (no API key needed)

The app answers four questions: which product is worth testing and why, what happened after real shoppers saw the listing,
how much you earned after costs (and how sure that figure is), and what the single most useful next step is.
Everything below works in the practice workspace and in your real shop. It never publishes, buys or changes anything on Etsy.

## Where to click

Home shows your workflow as five steps: **Research → Product → Listing → Results → Decision**. The highlighted one is next.
Under it, **My shop data** shows the next incomplete step with a **Continue** button, and **This week** shows the listing that
needs attention first.

### 1. Research: which product is worth testing

**Ideas › Research Inbox** (`/research/inbox`)

1. *Ideas for one buyer*: say who the buyer is, their problem, the product type, and paste the phrases to compare, one per
   line. Each phrase becomes an idea. A phrase alone is not evidence.
2. *Import a file* (CSV or Excel from eRank, Alura, EverBee, Marketplace Insights or your notes): say where it is from and what
   kind of evidence it is. Every row is shown before anything is stored. Duplicates are marked, bad rows say what is wrong, and
   you can correct or skip a row. Change the column mapping if a column was not recognised. Several asking prices for one phrase
   are stored as their median, never as individual competitor listings.
3. *Type one observation*: a figure (only the fields it needs are shown), a hypothesis of yours, or a buyer's words.
4. Tick two ideas and **Compare selected**. Each idea shows what supports it, what speaks against it and what is missing.
   Write your reason and choose **Investigate**, **Monitor**, **Approve** or **Reject**. The evidence you saw is stored with the
   decision and shown again under *Decision history* on the idea.

Evidence kinds are never mixed up: *Measured on Etsy*, *Third-party estimate*, *Indirect signal* (outside Etsy), *Your
hypothesis*, *Buyer words*. A search count is not a sale, an asking price is not a paid price, a trend is not proof of
purchases. An idea whose demand rests only on estimates, outside signals, practice data or old figures is labelled
**Weak evidence**: approving it asks for your explicit acknowledgement, which is kept with the decision. Figures past their
source's retention limit (Alura: 24 hours) are **Expired** and block approval until refreshed.

### 2–4. Your shop, listing, traffic and statement

**Home › My shop data** (`/shop`): the page header and the first panel say which shop and which workspace you are in, what
data exists, where it came from (Etsy, a file, typed in) and when it was last updated.

1. **Shop**: type your shop name and choose the manual path, or connect read-only access in Settings › Integrations.
2. **Listings**: paste the listing's Etsy address (the number after `/listing/`), its title and price, the date it went
   live, and your **cost per sale** (0 if a digital file costs you nothing per sale). A product made in the app can be tied
   to its Etsy listing here.
3. **Traffic**: Shop Manager › Stats, choose the dates and the listing, and copy *Views*, *Visits*, *Favorites*, *Orders*
   (and *Search impressions* or *Items sold* if Etsy shows them). Leave a box empty when Etsy does not show it: empty means
   unknown, never zero. After saving, the same dates stay filled in and the next listing is selected, so a week of figures
   for several listings takes a minute. Entering the same period again replaces it. Overlapping periods are never added
   together, and a period that sticks out of the dates you look at is not split up. If you only have the all-time views on
   the listing, enter that number on two days: the difference becomes the period's views.
4. **Statement**: Shop Manager › Finances › Monthly statements › Download CSV, then upload it. The preview shows every row:
   *Will be booked*, *Already known from Etsy*, *Already imported*, *Needs your choice* (for example, a sale whose listing
   cannot be told from the file) and *Cannot be read* (with what to fix). Choose for the yellow rows, then import. A sale
   without an order in the app becomes an order for the listing it belongs to; fees follow their order or listing; fees that
   name no listing are shop-level; deposits are cash movements. Importing the same or an overlapping statement again books
   nothing twice.

### 5. Profit: how much you earned, and how sure it is

**My shop data › Profit**: per listing, sales, Etsy fees (from your statement, or the app's estimate until a statement covers
those days), refunds, your costs, **actual recorded profit** and the app's **expected profit** at the time of sale. Shop-level
costs and cash movements are shown apart. *Where these figures come from* lists every line with its statement line number.
The banner says **Reconciled** only when every sale has its cost, no statement row is waiting, and Etsy's statement covers
every sale; otherwise it lists what is missing.

### Results and decision: the weekly review

**Results › Weekly review** (`/performance`) leads with the listing that needs attention, the observation behind it and one
next action, with this week next to the week before and the gaps in coverage. Typical cases:

| Situation | What the review says | Next step |
|---|---|---|
| New listing, little data | Too early to judge, with the date your evidence rule will be met | Keep it live, enter visits weekly |
| No figures | No traffic figures yet | Enter last week's figures (where to find them is shown) |
| Few visits, impressions unknown | Cannot tell whether few shoppers see it or many see it and do not click | Record impressions |
| Visits but no orders | Possible causes as hypotheses (price, first photo, description) | Test one change |
| Sales, thin margin | Margin against your minimum, with the fee breakdown | Test a higher price |
| A confirmed loss on a sale, or books that do not reconcile | Shown at once, whatever the amount of data | See the fee lines |

**Test one change** opens an experiment already filled in with the listing, metric, hypothesis and success criterion; write
the one change you make and start it. The figures before the change come from what you already recorded. At review time the
experiment shows before and during, with the number of days, visits per day, orders, fees, profit, the money held and hours
spent, and its limitations. Record **Keep**, **Revise**, **Stop** or **Inconclusive** with a reason; every step is kept in the
decision history. Recommendations are advice only: nothing changes a listing, buys advertising or spends money.

## Worked example (the browser test's sample statement)

One digital listing, *Teacher lesson planner*, sold once for $8.00; cost per sale 0. From the statement:

| Line | Row | Amount | Where it goes |
|---|---|---|---|
| 7 | Sale, order #3501234501 | +8.00 | Order for the listing |
| 8 | Listing fee | −0.20 | Listing |
| 6 | Transaction fee | −0.52 | Listing |
| 5 | Processing fee, order #3501234501 | −0.86 | Listing (through the order) |
| 4 | Listing fee (renewal after the sale) | −0.20 | Listing |
| | **Listing profit** | **6.22** | |
| 3 | Regulatory operating fee | −0.09 | Shop-level (names no listing) |
| | **Net profit** | **6.13** | |
| 2 | Deposit to your bank | 6.13 | Cash movement, not profit |

Importing the same file again books 0 rows and the totals stay 6.22 / 6.13.

## Launch readiness

**Home › Before launch** (`/readiness`) separates five kinds of proof, never merged: development tests (simulated outside
services), practice runs, live read-only checks (a real request to your real shop), checks done by you, and the real financial
reconciliation (your real statement imported and reconciled in the real workspace). A practice run stays labelled as practice.
For a digital-only shop the supplier checks are *Not applicable*. Every open item has a direct link, a command or an
instruction. The panel *The smallest real check, when you choose to launch* lists the cheapest real verification, step by step.
