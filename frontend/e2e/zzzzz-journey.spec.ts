import { expect, test, type Locator, type Page } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

// The owner's first real shop session, through the normal interface, in the practice workspace, without any API key:
// research -> decision -> product -> listing -> traffic -> statement -> profit -> weekly review -> experiment -> readiness.
// Hand calculation for backend/tests/fixtures/statement_first_sale.csv (digital, cost per sale 0):
//   sale 8.00 - listing fee 0.20 - transaction fee 0.52 - processing fee 0.86 - renewal listing fee 0.20 = 6.22 listing profit
//   regulatory operating fee 0.09 is shop-level -> net profit 6.13; the 6.13 deposit is a cash movement, not profit.
const SHOTS = process.env.E2E_SHOTS;
const FIX = path.join(__dirname, "..", "..", "backend", "tests", "fixtures");
test.describe.configure({ mode: "serial" });
let page: Page;
const errors: string[] = [];

async function shot(name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(600);
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function call(url: string, body?: unknown, method = "POST") {
  return page.evaluate(async ([u, b, m]) => {
    const t = document.cookie.match(/acm_csrf=([^;]+)/)?.[1] ?? "";
    const r = await fetch(u as string, { method: m as string, headers: { "Content-Type": "application/json", "X-CSRF-Token": t }, body: b === undefined ? undefined : JSON.stringify(b) });
    return { status: r.status, body: await r.json() };
  }, [url, body, method] as const);
}

const iso = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n); return d.toISOString().slice(0, 10); };
const etsy = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n); return d.toLocaleDateString("en-US", { month: "long", day: "2-digit", year: "numeric" }); };
const panel = (title: string | RegExp): Locator => page.locator("section").filter({ has: page.getByRole("heading", { name: title }) });
const tab = (name: RegExp) => page.getByRole("tab", { name });

async function addListing(f: { id: string; title?: string; price?: string; cost: string; since: string; product?: string }) {
  await page.goto("/shop?tab=listings");
  if (f.product) await page.getByLabel("It is one of my products (optional)").selectOption({ label: f.product });
  await page.getByLabel("Listing number or address").fill(f.id);
  if (f.title) await page.getByLabel("Title (the first words are enough)").fill(f.title);
  if (f.price) await page.getByLabel("Price", { exact: true }).fill(f.price);
  await page.getByLabel("Live on Etsy since (optional)").fill(f.since);
  await page.getByLabel("Your cost per sale").fill(f.cost);
  await page.getByRole("button", { name: "Save listing" }).click();
  await expect(page.getByText("Listing saved")).toBeVisible();
}

async function addTraffic(listing: string, from: string, to: string, figures: Record<string, string>) {
  await page.goto("/shop?tab=traffic");
  await page.getByLabel("Listing", { exact: true }).selectOption({ label: listing });
  await page.getByLabel("From", { exact: true }).fill(from);
  await page.getByLabel("To (inclusive)").fill(to);
  for (const [k, v] of Object.entries(figures)) await page.getByLabel(k, { exact: true }).fill(v);
  await page.getByRole("button", { name: "Save figures" }).click();
  await expect(page.getByText("Figures saved")).toBeVisible();
}

async function importStatement(file: string, expectRows: RegExp) {
  await page.goto("/shop?tab=statement");
  await page.getByLabel("Statement CSV").setInputFiles(file);
  await expect(page.getByText(/Preview:/)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(expectRows).first()).toBeVisible();
}

test.beforeAll(async ({ browser }) => {
  page = await browser.newPage();
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)/.test(m.text()) && errors.push(`console: ${m.text()}`));
  // The owner account normally exists from mvp.spec.ts; create it when this file runs on its own.
  await page.request.post("/api/auth/setup", { data: { email: "owner@example.com", password: "correct horse battery" } });
  await page.goto("/login");
  await page.getByLabel("Email").fill("owner@example.com");
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/login/);
  // a digital-only shop, as planned for the first $100 (supplier checks then do not apply)
  expect((await call("/api/settings/preferences", { business_models: ["digital"] }, "PUT")).status).toBe(200);
  expect((await call("/api/guide/experience", { simple: true, onboarded: true }, "PUT")).status).toBe(200);
  // Etsy's processing fee has a fixed part in dirhams: profit needs an exchange rate (Money > Exchange rates). A test value.
  expect((await call("/api/finance/fx", { base: "USD", quote: "MAD", rate: "10", as_of: iso(0), source: "test rate" })).status).toBe(200);
});
test.afterAll(() => expect(errors).toEqual([]));

test("start from an empty practice workspace", async () => {
  await page.goto("/settings");
  await page.getByRole("button", { name: "Clear practice data" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete practice data" }).click();
  await expect(page.getByText("Practice mode is empty")).toBeVisible();
  await page.goto("/");
  const entry = page.getByRole("region", { name: "My shop data" });
  await expect(entry.getByText("Practice workspace")).toBeVisible();
  await expect(entry.getByRole("heading", { name: "Choose your shop" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Your workflow" })).toBeVisible();
  await shot("60-home-empty");
  await entry.getByRole("link", { name: "Continue" }).click();
  await expect(page).toHaveURL(/\/shop\?tab=shop/);
  await page.getByLabel("Shop name").fill("QuietDeskPrints");
  await page.getByRole("button", { name: "Use the manual path for this shop" }).click();
  await expect(page.getByText("Shop saved")).toBeVisible();
});

test("research: paste three phrases, import evidence, correct a row, compare and decide", async () => {
  await page.goto("/research/inbox");
  await page.getByLabel("Who is the buyer?").fill("New primary school teachers");
  await page.getByLabel("Product type").selectOption("planner");
  await page.getByLabel("Their problem (optional)").fill("Planning a week of lessons takes a whole Sunday");
  await page.getByLabel("Phrases, one per line").fill("teacher lesson planner\nundated teacher planner\nsubstitute teacher binder");
  await page.getByRole("button", { name: "Create ideas" }).click();
  await expect(page.getByText("Ideas created")).toBeVisible();
  await expect(page.getByRole("checkbox")).toHaveCount(3);
  // a third-party file with a duplicate and a bad row
  const up = panel(/Import a file/);
  await up.getByLabel("Where is it from?").fill("eRank keyword tool");
  await up.getByLabel("Figures describe (date)").fill("2026-11-20");
  await up.getByLabel("Research file").setInputFiles(path.join(FIX, "research_erank.csv"));
  await expect(page.getByText(/Check before importing/)).toBeVisible();
  await expect(page.getByText("Fix this row", { exact: true })).toBeVisible();
  await expect(page.getByText("Duplicate: not stored", { exact: true })).toBeVisible();
  await shot("61-inbox-preview");
  await page.getByRole("button", { name: "Correct row 3" }).click();
  await page.getByLabel("Searches per month").fill("610");
  await page.getByRole("button", { name: "Save row" }).click();
  await expect(page.getByText("Row updated")).toBeVisible();
  await expect(page.getByText("Fix this row", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Import 4 checked row(s)" }).click();
  await expect(page.getByText("Imported", { exact: true }).first()).toBeVisible();
  // one figure measured on Etsy itself, and a buyer's words
  const man = panel(/Or type one observation/);
  await man.getByLabel("Phrase or idea").fill("teacher lesson planner");
  await man.getByLabel("What is it?").selectOption("etsy");
  await man.getByLabel("What does the figure measure?").selectOption("search_volume");
  await man.getByLabel(/^Value/).fill("980");
  await man.getByLabel("Date the figure describes").fill(iso(2));
  await man.getByLabel("Source").fill("Etsy Marketplace Insights");
  await man.getByRole("button", { name: "Save observation" }).click();
  await expect(page.getByText("Saved as evidence")).toBeVisible();
  await man.getByLabel("What is it?").selectOption("customer");
  await man.getByLabel("The buyer's words").fill("I wish it had undated pages so I could start mid-term");
  await man.getByLabel("Source").fill("Reviews of a similar planner");
  await man.getByRole("button", { name: "Save observation" }).click();
  await expect(page.getByText("Saved as evidence").first()).toBeVisible();
  // compare the first two ideas
  await page.getByRole("button", { name: "Compare selected" }).click();
  await expect(page).toHaveURL(/\/opportunities\/compare/);
  await expect(page.getByText("Strongest so far")).toBeVisible();
  await expect(page.getByText("Measured on Etsy").first()).toBeVisible();
  await expect(page.getByText("Weak evidence").first()).toBeVisible(); // the other idea rests on an estimate only
  await shot("62-compare");
  await page.getByLabel("Reason for Undated teacher planner").fill("Only a third-party estimate; wait for Etsy figures");
  const col = page.locator("section").filter({ has: page.getByLabel("Reason for Undated teacher planner") });
  await col.getByRole("button", { name: "Monitor" }).click();
  await expect(page.getByText("Decision saved with your reason")).toBeVisible();
  // reopen the strongest idea: the evidence behind it, then approve it
  await page.getByRole("link", { name: "All details and history" }).first().click();
  await expect(page.getByRole("heading", { name: "Evidence for this idea" })).toBeVisible();
  await expect(page.getByText("A buyer problem in their own words").first()).toBeVisible();
  await page.getByLabel(/Reason for your decision/).fill("Measured Etsy demand, buyers ask for undated pages, competition moderate");
  await expect(page.getByRole("button", { name: "Make this product" })).toBeEnabled();
  await page.getByRole("button", { name: "Make this product" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Make this product" }).click();
  await expect(page).toHaveURL(/\/products\//, { timeout: 30_000 });
});

test("associate the product with its Etsy listing, then record traffic and the statement", async () => {
  await addListing({ id: "https://www.etsy.com/listing/1601234567/teacher-lesson-planner", product: "Teacher lesson planner", cost: "0", since: "2026-11-01" });
  await addTraffic("Teacher lesson planner", "2026-11-15", "2026-11-21", { Views: "61", Visits: "40", Favorites: "3", Orders: "1" });
  await importStatement(path.join(FIX, "statement_first_sale.csv"), /7 will be booked/);
  await expect(page.getByText(/New order #3501234501 for Teacher lesson planner/)).toBeVisible();
  await shot("63-statement-preview");
  await page.getByRole("button", { name: "Import this statement" }).click();
  await expect(page.getByText("Statement imported")).toBeVisible();
  await expect(page.getByText(/7 row\(s\) booked/)).toBeVisible();
});

test("the profit matches the hand calculation and traces to the statement", async () => {
  await page.goto("/shop?tab=profit");
  await expect(page.getByText("Reconciled with your Etsy statement")).toBeVisible();
  const card = panel("Teacher lesson planner");
  const fig = (label: string) => card.locator("dt", { hasText: label }).locator("xpath=following-sibling::dd[1]");
  await expect(fig("Sales")).toHaveText("$8.00");
  await expect(fig("Etsy fees")).toHaveText("-$1.78");
  await expect(fig("Actual profit (recorded)")).toHaveText("$6.22");
  await expect(page.getByText("Net profit (recorded)").locator("..").getByText("$6.13")).toBeVisible();
  await expect(panel(/Cash movements/).getByText("$6.13")).toBeVisible();
  await card.getByText(/Where these figures come from/).click();
  await expect(card.getByText(/line 7/)).toBeVisible(); // the sale, traced to its statement line
  await shot("64-profit");
  // importing the same statement again changes nothing
  await importStatement(path.join(FIX, "statement_first_sale.csv"), /7 already imported/);
  await page.getByRole("button", { name: "Import this statement" }).click();
  await expect(page.getByText(/0 row\(s\) booked/)).toBeVisible();
  await page.goto("/shop?tab=profit");
  await expect(page.getByText("Net profit (recorded)").locator("..").getByText("$6.13")).toBeVisible();
  await page.goto("/shop");
  await expect(page.getByText("Reconcile: costs and unmatched rows")).toBeVisible();
  await expect(page.getByText("Next step")).toHaveCount(0); // every step done
});

test("three listings, three explanations in the weekly review", async () => {
  await addListing({ id: "1700000001", title: "Weekly meal planner", price: "6.00", cost: "0", since: iso(5) });
  await addTraffic("Weekly meal planner", iso(4), iso(1), { Visits: "6", Views: "9" });
  await addListing({ id: "1700000002", title: "Classroom job chart", price: "7.00", cost: "0", since: iso(40) });
  await addTraffic("Classroom job chart", iso(35), iso(1), { Visits: "160", Views: "240", Favorites: "11", Orders: "0" });
  await addListing({ id: "1700000003", title: "Classroom labels", price: "3.00", cost: "1.00", since: iso(45) });
  await addTraffic("Classroom labels", iso(40), iso(1), { Visits: "130" });
  const file = path.join(os.tmpdir(), `labels-${Date.now()}.csv`);
  fs.writeFileSync(file, ['Date,Type,Title,Info,Currency,Amount,"Fees & Taxes",Net,"Tax Details"',
    `"${etsy(6)}",Sale,"Payment for Order #3600000001",Order #3600000001,USD,$3.00,--,$3.00,--`,
    `"${etsy(6)}",Fee,"Transaction fee: Classroom labels",Listing #1700000003,USD,--,-$0.20,-$0.20,--`,
    `"${etsy(6)}",Fee,"Processing fee",Order #3600000001,USD,--,-$0.64,-$0.64,--`].join("\n") + "\n");
  await importStatement(file, /3 will be booked/);
  await page.getByRole("button", { name: "Import this statement" }).click();
  await expect(page.getByText("Statement imported")).toBeVisible();
  await page.goto("/performance");
  const lead = page.getByRole("region", { name: "Needs attention first" });
  await expect(lead.getByRole("heading", { name: /Classroom labels: Sales, but a thin margin/ })).toBeVisible();
  await expect(lead.getByText(/38.67%/)).toBeVisible();
  await expect(page.getByText("Visits, but no orders")).toBeVisible();
  await expect(page.getByText("Too early to judge").first()).toBeVisible();
  await expect(page.getByText(/Possible causes/).first()).toBeVisible();
  await shot("65-weekly-review");
  await page.goto("/");
  await expect(page.getByRole("region", { name: "This week" }).getByText(/Classroom labels/)).toBeVisible();
});

test("turn a recommendation into an experiment, then conclude it", async () => {
  await page.goto("/performance");
  const row = page.locator("article").filter({ hasText: "Classroom job chart" }).filter({ hasText: "Visits, but no orders" });
  await row.getByRole("button", { name: "Test one change" }).click();
  await expect(page.getByRole("heading", { name: /Experiment for Classroom job chart/ })).toBeVisible();
  await page.getByLabel("The one change you make").fill("Replace the first photo with the chart filled in for a real class");
  await page.getByRole("button", { name: "I made the change today: start" }).click();
  await expect(page.getByText(/Experiment started/)).toBeVisible();
  const exp = page.locator("article").filter({ hasText: "First photo test: Classroom job chart" });
  await expect(exp.getByText("running")).toBeVisible();
  await expect(exp.getByText(/Before \(\d+ days\)/)).toBeVisible();
  await expect(exp.getByText("Limitations")).toBeVisible();
  await exp.getByLabel("Decision").selectOption("inconclusive");
  await exp.getByLabel("Reason (required)").fill("Too few visits since the change to judge it");
  await exp.getByRole("button", { name: "Record decision" }).click();
  await expect(page.getByText("Decision recorded")).toBeVisible();
  await expect(exp.getByText("Inconclusive", { exact: true })).toBeVisible();
  await expect(exp.getByText(/History: planned .* started .* inconclusive/)).toBeVisible();
  await tab(/Decision history/).click();
  await expect(page.getByText("Too few visits since the change to judge it", { exact: true })).toBeVisible();
  await shot("66-experiment");
  // advice never changes the listing: its price is as entered
  const listing = (await call("/api/shopdata", undefined, "GET")).body.listings.find((l: { name: string }) => l.name === "Classroom job chart");
  expect(Number(listing.price)).toBe(7);
});

test("launch readiness: practice stays practice, owner steps are named", async () => {
  await page.goto("/readiness");
  await expect(page.getByText("Shop data without an API key (manual entry and statement import)")).toBeVisible();
  await expect(page.getByText(/Practice run/).first()).toBeVisible();
  await expect(page.getByText("Live read-only check (a real request to the real service)").first()).toBeVisible(); // listed as a kind of proof
  const etsyLive = page.locator("li").filter({ hasText: "Real Etsy draft and publication" });
  await expect(etsyLive.getByText("Deferred production verification")).toBeVisible();
  await expect(page.locator("li").filter({ hasText: "Real supplier product and order" }).getByText("Not applicable")).toBeVisible();
  await expect(page.getByRole("heading", { name: "The smallest real check, when you choose to launch" })).toBeVisible();
  await expect(page.locator("li").filter({ hasText: "Real starting capital recorded" }).getByText("Requires owner action")).toBeVisible();
  await shot("67-readiness");
  const r = (await call("/api/readiness", undefined, "GET")).body;
  const flat = r.categories.flatMap((c: { items: unknown[] }) => c.items) as { key: string; status: string; evidence_kind: { kind: string } }[];
  expect(flat.find((i) => i.key === "accounting")?.evidence_kind.kind).toBe("practice_run");
  expect(flat.find((i) => i.key === "etsy")?.status).not.toBe("passed"); // no real key, no live verification
  expect(r.summary.commercially_validated).toBe(false);
  const b = (await call("/api/business", undefined, "GET")).body;
  expect(b.mode).toBe("development");
});
