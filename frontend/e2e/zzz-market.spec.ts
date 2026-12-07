import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

// Uses the real key-free sources. Passes offline too: unreachable sources are reported, never replaced by invented data.
const SHOTS = process.env.E2E_SHOTS;
test.describe.configure({ mode: "serial" });
let page: Page;
const errors: string[] = [];

async function shot(name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(700);
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

test.beforeAll(async ({ browser }) => {
  page = await browser.newPage();
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)/.test(m.text()) && errors.push(`console: ${m.text()}`));
  await page.goto("/login");
  await page.getByLabel("Email").fill("owner@example.com");
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible(); // signed in (the sign-in page has a heading too)
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  // These checks cover the advanced tools; the simplified workflow has its own file.
  await page.evaluate(() => fetch("/api/guide/experience", { method: "PUT", headers: { "Content-Type": "application/json", "X-CSRF-Token": document.cookie.match(/acm_csrf=([^;]+)/)?.[1] ?? "" }, body: JSON.stringify({ simple: false }) }));
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});
test.afterAll(() => expect(errors).toEqual([]));

test("the schedule can be switched on, and AI off, from Automations", async () => {
  await page.goto("/automations");
  await page.getByLabel("Fetch market data automatically").check();
  await page.getByLabel("How often").selectOption("6");
  await page.getByLabel(/Use AI to suggest keywords/).uncheck();
  const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Automatic market research" }) });
  await shot("60-schedule");
  await panel.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved").first()).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Fetch market data automatically")).toBeChecked();
  await expect(page.getByLabel("How often")).toHaveValue("6");
});

test("data sources show the truth and can be managed", async () => {
  await page.goto("/settings?tab=sources");
  const card = (name: string) => page.locator("section").filter({ has: page.getByRole("heading", { name, exact: true }) }).last();
  await expect(card("eRank").getByText("Not available")).toBeVisible();
  await expect(card("Alura (Etsy data)").getByText("Not connected")).toBeVisible();
  await expect(card("Google volumes (DataForSEO)").getByText("Off", { exact: true })).toBeVisible();
  await card("Alura (Etsy data)").getByLabel("Daily limit (credits)").fill("25");
  await card("Alura (Etsy data)").getByRole("button", { name: "Save limits" }).click();
  await expect(card("Alura (Etsy data)").getByRole("button", { name: "Save limits" })).toBeHidden();
  await expect(card("Alura (Etsy data)").getByLabel("Daily limit (credits)")).toHaveValue(/^25/);
  await card("Wikipedia interest").getByLabel("Use this source").uncheck();
  await expect(card("Wikipedia interest").getByText("Off", { exact: true })).toBeVisible();
  await card("Wikipedia interest").getByLabel("Use this source").check();
  await expect(card("Wikipedia interest").getByText("Ready", { exact: true })).toBeVisible();
  await shot("61-sources");
});

test("one click researches the market and leads to ranked ideas", async () => {
  test.setTimeout(240_000);
  await page.goto("/research");
  await page.getByRole("radio", { name: "Custom period" }).click();
  await expect(page.getByLabel("From")).toBeVisible();
  await page.getByRole("radio", { name: "Last 7 days" }).click();
  await shot("62-before");
  await page.getByRole("button", { name: "Fetch Market Data" }).click();
  await expect(page.getByRole("heading", { name: "Researching now" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Stop", exact: true })).toBeVisible();
  await expect(page.getByRole("list", { name: "Progress" }).getByRole("listitem")).toHaveCount(8);
  await page.waitForTimeout(4000);
  await shot("63-running");
  await page.reload();
  await expect(page.getByRole("heading", { name: /Researching now|Research summary/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Research summary/ })).toBeVisible({ timeout: 200_000 });
  await expect(page.getByText("Keywords checked")).toBeVisible();
  await shot("64-summary");
  const all = page.getByRole("link", { name: /Review all/ });
  if (await all.count()) {
    await all.click();
    await expect(page.getByText("Showing the ideas from one market research run.")).toBeVisible();
    await expect(page.getByText("of 100").first()).toBeVisible();
    await shot("65-ideas");
    await page.getByRole("button", { name: "Show all" }).click();
    await expect(page.getByText("Showing the ideas from one market research run.")).toBeHidden();
  }
});

test("a collection can be stopped", async () => {
  test.setTimeout(240_000);
  await page.goto("/research");
  await page.getByRole("radio", { name: "Last 7 days" }).click();
  await page.getByRole("button", { name: "Fetch Market Data" }).click();
  await expect(page.getByRole("heading", { name: "Researching now" })).toBeVisible();
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await expect(page.getByRole("button", { name: "Fetch Market Data" })).toBeVisible({ timeout: 120_000 });
  const runs = await (await page.request.get("/api/market/runs")).json();
  expect(runs[0].status).toBe("cancelled");
});

test("the panel works on a phone", async () => {
  await page.setViewportSize({ width: 375, height: 800 });
  await page.goto("/research");
  await expect(page.getByRole("button", { name: "Fetch Market Data" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await shot("66-phone");
  await page.goto("/settings?tab=sources");
  await expect(page.getByRole("heading", { name: "eRank" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
