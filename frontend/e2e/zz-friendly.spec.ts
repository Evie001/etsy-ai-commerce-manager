import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

// Runs after mvp.spec.ts, which creates the owner account.
const SHOTS = process.env.E2E_SHOTS;
const PW = "correct horse battery";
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
  await page.getByLabel("Password").fill(PW);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible(); // signed in (the sign-in page has a heading too)
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  // These checks cover the advanced tools; the simplified workflow has its own file.
  await page.evaluate(() => fetch("/api/guide/experience", { method: "PUT", headers: { "Content-Type": "application/json", "X-CSRF-Token": document.cookie.match(/acm_csrf=([^;]+)/)?.[1] ?? "" }, body: JSON.stringify({ simple: false }) }));
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});
test.afterAll(() => expect(errors).toEqual([]));

test("a beginner makes a product from start to approval", async () => {
  await page.goto("/create");
  await expect(page.getByRole("heading", { name: "What would you like to sell?" })).toBeVisible();
  await page.getByRole("button", { name: "Mug (11oz)" }).click();
  await shot("30-create-type");
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("button", { name: "Continue" })).toBeDisabled();
  await expect(page.getByText("Give it a name")).toBeVisible();
  await page.getByLabel("Name").fill("Slow Sunday mug");
  await page.getByLabel("Describe it in a sentence or two").fill("A calm mug for people who love slow weekend mornings.");
  await page.getByLabel("What would a buyer type to find it?").fill("sunday mug, coffee lover gift");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Main text").fill("Slow Sundays");
  await page.getByRole("button", { name: "Stacked" }).click();
  await page.getByRole("button", { name: "Ocean" }).click();
  const img = page.getByAltText("Preview of your design on the product");
  await expect(img).toBeVisible();
  const first = await img.getAttribute("src");
  await page.getByRole("button", { name: "Script" }).click();
  await page.getByRole("button", { name: "Elegant" }).click();
  await expect.poll(async () => img.getAttribute("src")).not.toBe(first); // the preview follows changes
  await shot("31-create-design");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Printify" }).click();
  await page.getByLabel("Cost to make").fill("6");
  await page.getByLabel("Cost to ship").fill("5");
  await page.getByLabel("Your price in US dollars").fill("9");
  await expect(page.getByText("You would lose about")).toBeVisible();
  await page.getByRole("button", { name: /A healthy profit/ }).click();
  await expect(page.getByText("You keep about")).toBeVisible();
  await shot("32-create-price");
  // A half-finished product survives a reload.
  await page.reload();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByLabel("Name")).toHaveValue("Slow Sunday mug");
  for (let i = 0; i < 3; i++) await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("button", { name: "Create and prepare everything" })).toBeDisabled();
  await page.getByLabel("Your creative part").fill("I wrote the words, picked the stacked layout and the ocean colours myself.");
  await page.getByRole("button", { name: "Create and prepare everything" }).click();
  await expect(page.getByText("Pictures buyers will see")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("heading", { name: "Slow Sunday mug" })).toBeVisible();
  await shot("33-prepared");
  await page.getByRole("button", { name: "Approve 3 pictures" }).click(); // the next-step box does it directly
  await expect(page.getByText("Pictures approved").first()).toBeVisible();
  await expect(page.getByText("Pictures buyers will see")).toBeVisible(); // and stays on this page
  await page.getByRole("button", { name: /left before it is on Etsy/ }).click();
  await expect(page.getByText("You approved it")).toBeVisible();
  await page.getByRole("tab", { name: "Listing and approval" }).click();
  await expect(page.getByText("Version 2").first()).toBeVisible();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByRole("button", { name: /I have reviewed these/ }).click();
  await expect(page.getByText(/Approved by owner@example.com/).first()).toBeVisible();
  await expect(page.getByText("Create the Etsy draft, or download everything")).toBeVisible();
  await shot("34-listing");
});

test("a missing detail is explained with a way to fix it", async () => {
  await page.goto("/create");
  await page.getByRole("button", { name: "T-shirt", exact: true }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Name").fill("No partner tee");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Main text").fill("Hello");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: /Just create it/ }).click();
  await expect(page.getByRole("heading", { name: "No partner tee", exact: true })).toBeVisible();
  await expect(page.getByText("Create a design and approve the version you like")).toBeVisible();
  await page.getByRole("button", { name: /left before it is on Etsy/ }).click();
  await expect(page.getByRole("button", { name: /Price set/ })).toBeVisible();
  await page.getByRole("button", { name: /Price set/ }).click();
  await expect(page.getByText("Pricing guidance")).toBeVisible();
});

test("home says what to do next", async () => {
  await page.goto("/");
  // The next action is the page heading, set inside the "Do this next" sheet.
  const next = page.getByRole("region", { name: "Do this next" });
  await expect(next).toBeVisible();
  await expect(next.getByRole("heading", { level: 1 })).toBeVisible();
  await page.getByText("Money details and activity").click(); // money details start closed
  await expect(page.getByText("Waiting for payout")).toBeVisible();
  // No starting budget: Home shows recorded results, never an amount that "can be spent".
  await expect(page.getByText(/Can spend|Spending limits/)).toHaveCount(0);
  await shot("35-home");
});

test("every money figure says how sure it is", async () => {
  await page.goto("/");
  await page.getByText("Money details and activity").click();
  await expect(page.getByText("How sure a figure is:").first()).toBeVisible();
  // Practice money is drawn as a practice figure and says so to screen readers too; nothing is styled as recorded by accident.
  const spend = page.getByRole("link", { name: /Profit so far/ }).locator("[data-figure]");
  await expect(spend).toHaveAttribute("data-figure", "practice");
  await expect(spend).toContainText("(practice figure)");
});

test("search finds pages, tasks and products", async () => {
  await page.keyboard.press("Control+k");
  const box = page.getByRole("textbox", { name: "Search" });
  await box.fill("dirham");
  await expect(page.getByRole("button", { name: "Update the exchange rate" })).toBeVisible();
  await box.fill("slow sunday");
  await expect(page.getByRole("button", { name: /Slow Sunday mug/ })).toBeVisible();
  await shot("36-search");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/products\//);
});

test("words are explained, and errors offer a fix", async () => {
  await page.goto("/opportunities/manage");
  await page.getByRole("button", { name: "What is Score?" }).click();
  await expect(page.getByText("How promising an idea looks")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByText("How promising an idea looks")).toBeHidden();
  await page.goto("/customer-service");
  await page.getByRole("button", { name: "New case" }).click();
  await page.getByLabel("Customer’s message").fill("Hello, when will it ship?");
  await page.getByRole("button", { name: "Create case" }).click();
  await page.route("**/api/cases/*/draft", (r) => r.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ error: { code: "ai_not_configured", message: "x" } }) }));
  await page.getByRole("button", { name: "Draft with AI" }).click();
  await page.getByRole("button", { name: "Connect AI" }).click();
  await expect(page).toHaveURL(/settings\?tab=ai/);
  await page.unroute("**/api/cases/*/draft");
});

test("AI usage is visible", async () => {
  await page.goto("/activity?tab=ai");
  await expect(page.getByText("This month")).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
});

test("simple and advanced mode", async () => {
  await page.goto("/opportunities");
  const nav = page.getByRole("navigation", { name: "Main" });
  // The switch lives in the workspace menu; this file runs in Advanced Mode.
  await page.getByRole("button", { name: /^Practice ·/ }).click();
  const menu = page.getByRole("dialog", { name: "Workspace" });
  await menu.getByRole("button", { name: "Show essentials" }).click();
  await expect(menu.getByRole("button", { name: "Show every tool" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Activity log" })).toHaveCount(0); // Simple: only the current section's sub-pages
  await menu.getByRole("button", { name: "Show every tool" }).click();
  await expect(menu.getByRole("button", { name: "Show essentials" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Activity log" })).toBeVisible(); // Advanced: every sub-page
});

test("phone layout", async () => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const href of ["/", "/create", "/welcome", "/pipeline"]) {
    await page.goto(href);
    await page.waitForTimeout(900);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), href).toBeLessThanOrEqual(0);
  }
  await page.goto("/");
  await expect(page.getByRole("navigation", { name: "Quick" }).getByRole("link", { name: "Products" })).toBeVisible();
  const workflow = page.getByRole("navigation", { name: "Your workflow" });
  await expect(workflow.getByRole("link")).toHaveCount(5);
  await expect(workflow.locator('[aria-current="step"]')).toHaveCount(1);
  const research = workflow.getByRole("link", { name: /^Research/ });
  await expect(research).toBeVisible();
  await shot("37-phone-home");
  await research.click();
  await expect(page).toHaveURL(/\/research\/inbox$/);
  await page.goto("/create?manual=1");
  await expect(page.getByRole("heading", { name: "What would you like to sell?" })).toBeVisible();
  await shot("38-phone-create");
});
