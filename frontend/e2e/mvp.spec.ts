import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const SHOTS = process.env.E2E_SHOTS;
const PW = "correct horse battery";
const CONTRIB = "I chose the wording, the badge layout and the palette, and adjusted spacing by hand.";

async function shot(p: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await p.waitForTimeout(700);
  await p.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function csrfPost(p: Page, url: string, body: unknown, method = "POST") {
  const r = await p.evaluate(async ([u, b, m]) => {
    const t = document.cookie.match(/acm_csrf=([^;]+)/)?.[1] ?? "";
    const x = await fetch(u as string, { method: m as string, headers: { "Content-Type": "application/json", "X-CSRF-Token": t }, body: JSON.stringify(b) });
    return { status: x.status, body: await x.json() };
  }, [url, body, method] as const);
  expect(r.status, JSON.stringify(r.body)).toBe(200);
  return r.body;
}

/** A neutral PNG made in the browser, standing in for a supplier mockup file. */
async function mockupFile(p: Page) {
  const b64 = await p.evaluate(() => {
    const c = document.createElement("canvas");
    c.width = c.height = 2000;
    const g = c.getContext("2d")!;
    g.fillStyle = "#dfe4e8";
    g.fillRect(0, 0, 2000, 2000);
    g.fillStyle = "#fff";
    g.fillRect(500, 400, 1000, 1200);
    return c.toDataURL("image/png").split(",")[1];
  });
  return { name: "supplier-mockup.png", mimeType: "image/png", buffer: Buffer.from(b64, "base64") };
}

test.describe.configure({ mode: "serial" });
let page: Page;
const errors: string[] = [];

test.beforeAll(async ({ browser }) => {
  page = await browser.newPage();
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)/.test(m.text()) && errors.push(`console: ${m.text()}`));
});
test.afterAll(() => expect(errors).toEqual([]));

test("first run creates the owner account", async () => {
  await page.goto("/");
  await expect(page).toHaveURL(/login/);
  await expect(page.getByText("Create the owner account")).toBeVisible();
  await page.getByLabel("Your name").fill("Owner");
  await page.getByLabel("Email").fill("owner@example.com");
  await page.getByLabel("Password").fill(PW);
  await shot(page, "01-setup");
  await page.getByRole("button", { name: "Create account" }).click();
  // First sign-in opens the guided setup.
  await expect(page).toHaveURL(/welcome/);
  await expect(page.getByRole("heading", { name: /Welcome, Owner/ })).toBeVisible();
  await shot(page, "02a-welcome");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByText("Type it myself").click();
  await page.getByLabel("Dirhams for one dollar").fill("10");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("1 USD = 10.00 MAD")).toBeVisible();
  await expect(page.getByLabel("Planned starting capital")).toHaveCount(0); // no starting budget is asked for
  await shot(page, "02b-welcome-money");
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("button", { name: /No AI for now/ })).toBeVisible();
  await shot(page, "02c-welcome-ai");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: /Take me to the home page/ }).click();
  // Home is the landing page, with one way in for a new shop.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Start your first product"); // Home leads with the next action, not a greeting
  await expect(page.getByRole("button", { name: "Find an idea" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Practice ·/ })).toBeVisible();
  // The rest of this file exercises the advanced tools step by step.
  await csrfPost(page, "/api/guide/experience", { simple: false }, "PUT");
  await page.reload();
  await shot(page, "02-home-empty");
});

test("every page loads", async () => {
  for (const [href, h] of [["/research", "Market Intelligence"], ["/opportunities", "Ideas"], ["/opportunities/manage", "Opportunity table"], ["/performance", "Results"], ["/settings/status", "System status"], ["/studio", "Design Studio"], ["/mockups", "Mockup bench"], ["/pipeline", "Product Pipeline"], ["/listings", "Listings"], ["/suppliers", "Suppliers"], ["/orders", "Orders"], ["/customer-service", "Customer Service"], ["/marketing", "Marketing"], ["/finance", "Money"], ["/analyst", "AI Business Analyst"], ["/automations", "Automations"], ["/activity", "Activity Logs"], ["/settings", "Settings"]]) {
    await page.goto(href);
    await expect(page.getByRole("heading", { name: h, level: 1 })).toBeVisible();
    await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
  }
});

test("configure finance and AI", async () => {
  await page.goto("/finance?tab=fx");
  await expect(page.getByText("1 USD = 10 MAD")).toBeVisible(); // saved by the guided setup
  await page.goto("/settings?tab=ai");
  await page.getByLabel(/Use simulated AI/).check();
  await page.getByRole("button", { name: "Save routing" }).click();
  await expect(page.getByText("Saved").first()).toBeVisible();
  await shot(page, "03-settings-ai");
  // Keep the run independent of whether this machine runs Ollama.
  const s = await page.evaluate(() => fetch("/api/settings").then((r) => r.json()));
  const tiers = Object.fromEntries(Object.entries(s.ai.tiers as Record<string, string[]>).map(([k, v]) => [k, v.filter((m) => !m.startsWith("ollama/"))]));
  await csrfPost(page, "/api/settings/ai", { tiers }, "PUT");
  const cap = await page.evaluate(() => fetch("/api/capital").then((r) => r.json()));
  expect(cap.planned_capital).toBeUndefined(); // no starting budget is assumed
  expect(cap.capital_status).toBe("none");
  expect(cap.spendable).toBeNull(); // no limit until the owner sets one
});

test("import research and view it", async () => {
  await page.goto("/research?tab=import");
  await page.locator('input[type="file"]').first().setInputFiles({ name: "erank.csv", mimeType: "text/csv", buffer: Buffer.from('Keyword,Average Searches,Etsy Competition\nteacher shirt,"4,400",52000\nplant mom tote,900,3200\n') });
  await expect(page.getByText("Imported")).toBeVisible();
  let t = "Category: All categories\n\nMonth,teacher shirt: (United States)\n";
  for (let i = 0; i < 24; i++) t += `${2025 + Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, "0")},${50 + Math.round(25 * Math.sin(i / 2))}\n`;
  await page.getByLabel("Source", { exact: true }).selectOption("google_trends");
  await page.locator('input[type="file"]').first().setInputFiles({ name: "trends.csv", mimeType: "text/csv", buffer: Buffer.from(t) });
  await expect(page.getByText("trends.csv")).toBeVisible();
  await page.getByRole("tab", { name: "Keywords" }).click();
  await expect(page.getByText("4,400")).toBeVisible();
  await shot(page, "04-research");
  await page.getByText("teacher shirt").click();
  await expect(page.getByText("not search volume").first()).toBeVisible();
  await shot(page, "05-keyword");
  await page.keyboard.press("Escape");
});

test("add a supplier offer", async () => {
  await page.goto("/suppliers");
  await page.getByRole("button", { name: "Add offer" }).first().click();
  const d = page.getByRole("dialog");
  await d.getByLabel("Product", { exact: true }).fill("Unisex tee");
  await d.getByLabel("Production cost").fill("8.5");
  await d.getByLabel("Shipping cost").fill("4.5");
  await d.getByLabel("In stock").selectOption("true");
  await d.getByLabel("Delivery to (days)").fill("8");
  await d.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Unisex tee").first()).toBeVisible();
});

test("generate, inspect and approve an opportunity", async () => {
  await page.goto("/opportunities/manage");
  await page.getByRole("button", { name: "Find ideas" }).first().click();
  await page.getByRole("dialog").getByRole("button", { name: "Find ideas" }).click();
  await expect(page.getByText("[Simulated]").first()).toBeVisible({ timeout: 30_000 });
  await shot(page, "06-opportunities");
  await page.getByRole("button", { name: /T-shirt/ }).click();
  await expect(page.getByRole("dialog").getByText("Needs a price.")).toBeVisible();
  await expect(page.getByRole("dialog").getByRole("button", { name: "Make this product" })).toBeDisabled(); // no justified price yet
  await page.getByLabel("What would you charge?").fill("29");
  await page.getByRole("dialog").getByRole("button", { name: "Check", exact: true }).click();
  await expect(page.getByRole("dialog").getByText("You keep").first()).toBeVisible();
  await shot(page, "07-opportunity");
  await page.getByRole("dialog").getByRole("button", { name: "Make this product" }).click();
  await page.getByRole("button", { name: "I understand. Go ahead anyway" }).click(); // simulated evidence is never approved silently
  await expect(page).toHaveURL(/\/products\//);
});

test("design, approve and mock up", async () => {
  await page.getByLabel("Design name").fill("Teacher badge");
  await page.getByLabel("Your creative direction").fill("Warm retro badge with generous spacing");
  await page.getByRole("button", { name: "Create design" }).click();
  await page.getByRole("button", { name: "Typography" }).click();
  const d = page.getByRole("dialog");
  await d.getByLabel("Text", { exact: true }).fill("Best Teacher Ever");
  await d.getByLabel("Second line").fill("since always");
  await d.getByLabel("Layout").selectOption("badge");
  await d.getByLabel("Main font").selectOption("pacifico");
  await d.getByRole("button", { name: "Create version" }).click();
  await expect(page.getByText("Print check: Pass").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("button", { name: "Approve v1" })).toBeDisabled();
  await page.getByLabel("What was your creative part?").fill(CONTRIB);
  await page.getByRole("button", { name: "Approve v1" }).click();
  await expect(page.getByText("Version 1 approved")).toBeVisible();
  await shot(page, "08-design");

  await page.getByRole("tab", { name: "Pictures" }).click();
  await page.getByRole("button", { name: "Draw a picture" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("listitem").getByText("Drawn illustration")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Upload photo or mockup" }).click();
  await page.getByLabel(/I own this image/).check();
  await page.getByRole("dialog").locator('input[type="file"]').setInputFiles(await mockupFile(page));
  await expect(page.getByRole("listitem").getByText("Supplier mockup")).toBeVisible({ timeout: 30_000 });
  for (let i = 0; i < 2; i++) {
    await page.getByRole("button", { name: "Approve", exact: true }).first().click();
    await expect(page.getByRole("button", { name: "Approved", exact: true })).toHaveCount(i + 1);
  }
  await shot(page, "09-images");
});

test("write, check, approve and export the listing", async () => {
  await page.getByRole("tab", { name: "Listing and approval" }).click();
  await page.getByRole("button", { name: "Write from my details" }).click();
  await expect(page.getByText("Version 2").first()).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: /Check Etsy/ }).click();
  await expect(page.getByText(/A few things to check|No problems found/).first()).toBeVisible();
  await shot(page, "10-listing");
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByRole("button", { name: /I have reviewed these/ }).click();
  await expect(page.getByText(/Approved by owner@example.com/).first()).toBeVisible();
  const dl = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download everything" }).click();
  expect((await dl).suggestedFilename()).toMatch(/^ACM-.*\.zip$/);
  await page.getByRole("button", { name: "Create practice Etsy draft" }).click();
  await page.getByRole("button", { name: "Publish", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Publish", exact: true }).click();
  await expect(page.getByText(/Etsy listing SIM-/).first()).toBeVisible();
  await shot(page, "11-published");
  await page.reload();
  await expect(page.getByText(/Etsy listing SIM-/).first()).toBeVisible(); // persisted
});

test("simulate orders and fulfil one", async () => {
  await page.goto("/orders");
  for (let i = 0; i < 2; i++) {
    await page.getByRole("button", { name: "Add 10 practice orders" }).click();
    await expect(page.getByText("Practice orders added").last()).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(500);
  }
  await page.getByRole("row").nth(1).click();
  const d = page.getByRole("dialog");
  await d.getByRole("button", { name: "Check this order" }).click();
  await d.getByRole("button", { name: "Send to supplier" }).click();
  await page.getByRole("button", { name: "Order production" }).click();
  await expect(d.getByText("Being made").first()).toBeVisible();
  await shot(page, "12-order");
  await page.keyboard.press("Escape");
});

test("analytics, automations and emergency stop", async () => {
  await page.goto("/");
  await expect(page.getByText("Practice").first()).toBeVisible();
  await shot(page, "13-overview");
  await page.goto("/finance");
  await shot(page, "14-finance");
  await page.goto("/finance?tab=pnl");
  await page.goto("/finance?tab=cash");
  await shot(page, "15-cash");
  await page.goto("/pipeline");
  await shot(page, "16-pipeline");
  await page.goto("/analyst");
  await page.getByRole("button", { name: "Analyse", exact: true }).click();
  await expect(page.getByText("Analysis finished")).toBeVisible({ timeout: 30_000 });
  await shot(page, "17-analyst");
  await page.goto("/automations");
  await shot(page, "18-automations");
  await page.getByRole("button", { name: "Stop now" }).click();
  await expect(page.getByText("Emergency stop is active").first()).toBeVisible();
  await page.getByRole("button", { name: "Resume" }).first().click();
  await page.getByRole("dialog").getByRole("button", { name: "Resume" }).click();
  await expect(page.getByRole("button", { name: "Stop now" })).toBeVisible();
  await page.goto("/activity");
  await expect(page.getByText("Emergency stop").first()).toBeVisible();
  await shot(page, "19-activity");
});

test("the dark theme is the default and both themes fit on small screens", async () => {
  await page.goto("/");
  const theme = page.getByRole("button", { name: "Toggle colour theme" });
  const root = page.locator("html");
  await expect(root).toHaveClass(/\bdark\b/);
  await shot(page, "20-dark");
  await theme.click();
  await expect(root).toHaveClass(/\blight\b/);
  await page.setViewportSize({ width: 390, height: 844 });
  for (const href of ["/", "/research", "/opportunities", "/pipeline", "/orders", "/finance", "/automations", "/settings", "/listings", "/suppliers"]) {
    await page.goto(href);
    await page.waitForTimeout(900);
    const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(over, href).toBeLessThanOrEqual(0);
  }
  await page.goto("/");
  await shot(page, "21-mobile");
  await page.getByRole("button", { name: "Open menu" }).click();
  await theme.click();
  await expect(root).toHaveClass(/\bdark\b/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Settings", exact: true })).toBeVisible();
});

test("sign out ends the session", async () => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.getByRole("button", { name: /Sign out/ }).click();
  await expect(page).toHaveURL(/login/);
  await page.goto("/orders");
  await expect(page).toHaveURL(/login/);
});
