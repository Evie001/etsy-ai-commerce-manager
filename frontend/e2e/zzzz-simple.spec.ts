import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

// The connected workflow in practice mode: Home -> Find an idea -> Approve for development -> prompts ->
// upload -> automatic checks -> preview -> confirm -> published (local Etsy stand-in) -> Products.
const SHOTS = process.env.E2E_SHOTS;
const CONTRIB = "I chose this idea, directed the style and colours in ChatGPT and picked the best of several versions.";
test.describe.configure({ mode: "serial" });
let page: Page;
const errors: string[] = [];

async function shot(name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.waitForTimeout(700);
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function call(url: string, body?: unknown, method = "POST") {
  return page.evaluate(async ([u, b, m]) => {
    const t = document.cookie.match(/acm_csrf=([^;]+)/)?.[1] ?? "";
    const r = await fetch(u as string, { method: m as string, headers: { "Content-Type": "application/json", "X-CSRF-Token": t }, body: b === undefined ? undefined : JSON.stringify(b) });
    return { status: r.status, body: await r.json() };
  }, [url, body, method] as const);
}

/** Pictures drawn in the browser, standing in for files downloaded from ChatGPT. */
async function picture(name: string, w: number, h: number, transparent: boolean) {
  const b64 = await page.evaluate(([w, h, t]) => {
    const c = document.createElement("canvas");
    c.width = w as number;
    c.height = h as number;
    const g = c.getContext("2d")!;
    if (!t) { g.fillStyle = "#e9e2d6"; g.fillRect(0, 0, c.width, c.height); }
    g.fillStyle = "#b5562b";
    g.beginPath();
    g.arc(c.width / 2, c.height / 2, Math.min(c.width, c.height) / 3, 0, Math.PI * 2);
    g.fill();
    return c.toDataURL("image/png").split(",")[1];
  }, [w, h, transparent] as const);
  return { name, mimeType: "image/png", buffer: Buffer.from(b64, "base64") };
}

test.beforeAll(async ({ browser }) => {
  page = await browser.newPage();
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && !/status of (4\d\d)/.test(m.text()) && errors.push(`console: ${m.text()}`));
  await page.goto("/login");
  await page.getByLabel("Email").fill("owner@example.com");
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/login/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect((await call("/api/guide/experience", { simple: true }, "PUT")).status).toBe(200);
  const sample = await call("/api/guide/sample"); // research fixtures and supplier offers, all marked as practice data
  expect([200, 400, 409]).toContain(sample.status);
});
test.afterAll(() => expect(errors).toEqual([]));

test("the eight sections of the business", async () => {
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Main" });
  for (const l of ["Home", "Ideas", "Products", "Listings", "Results", "Money", "Marketing", "Settings"])
    await expect(nav.getByRole("link", { name: l, exact: true })).toBeVisible();
  await nav.getByRole("link", { name: "Money", exact: true }).click();
  await expect(nav.getByRole("link", { name: "Costs & Free Mode" })).toBeVisible(); // sub-pages of the current section
  await expect(page.getByRole("tab", { name: "Money position" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByText("None recorded. No starting amount is assumed.")).toBeVisible();
  await expect(page.getByText(/Planned capital|Can spend \(practice\)/)).toHaveCount(0);
  await shot("40-finance-capital");
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await shot("39-command-center");
});

test("find my next business opportunity", async () => {
  await page.goto("/");
  await page.getByRole("button", { name: /^Find (an|a new) idea$/ }).first().click();
  await expect(page).toHaveURL(/\/opportunities/);
  await expect(page.getByRole("region", { name: "Conclusion" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("What could not be measured")).toBeVisible();
  await shot("41-opportunities");
  await page.locator("ul li button").filter({ hasText: "Suggested:" }).first().click();
  await expect(page.getByText("Arguments against")).toBeVisible();
  await expect(page.getByText("Customer complaints and unmet needs")).toBeVisible();
  await expect(page.getByText("Unknown").first()).toBeVisible(); // missing information is shown as unknown, never invented
  await expect(page.getByRole("button", { name: "Keep an eye on it" })).toBeVisible();
  await shot("41b-opportunity");
});

async function createFromIdea(model: "pod" | "digital") {
  const d = (await call("/api/simple/discover", undefined, "GET")).body;
  const c = d.ideas.find((x: { business_model: string; eligible: boolean }) => x.business_model === model && x.eligible);
  if (!c) {
    const all = (await call(`/api/opportunities?status=new&eligible=true&model=${model}`, undefined, "GET")).body;
    expect(all.length, `an eligible ${model} idea exists`).toBeGreaterThan(0);
    const r = await call(`/api/simple/ideas/${all[0].id}/create`, { acknowledge_weak: true }); // practice data is weak evidence
    expect(r.status).toBe(200);
    await page.goto(`/products/${r.body.product_id}`);
    return;
  }
  await page.goto(`/opportunities?open=${c.id}`);
  await page.getByRole("button", { name: "Make this product" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Make this product" }).click();
  // practice sample data is weak evidence: the app says so and asks for an explicit acknowledgement
  await expect(page.getByRole("dialog").getByText("The evidence for this idea is weak")).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "I understand. Go ahead anyway" }).click();
  await expect(page).toHaveURL(/\/products\//, { timeout: 30_000 });
}

test("create a print-on-demand product: everything is prepared automatically", async () => {
  await createFromIdea("pod");
  await expect(page.getByRole("tab", { name: /1. Details/ })).toBeVisible();
  await page.getByRole("tab", { name: /1. Details/ }).click();
  await expect(page.getByText("You earn per sale")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("Who makes and ships it")).toBeVisible();
  await shot("42-product-info");
  await page.getByRole("tab", { name: /2. Picture prompts/ }).click();
  await expect(page.getByRole("button", { name: "Copy the prompt" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("link", { name: /Open ChatGPT/ })).toHaveAttribute("href", /chatgpt\.com/);
  await page.getByText("See each prompt on its own").click();
  await expect(page.getByText(/Save this image as 01-artwork\.png/).first()).toBeVisible();
  await shot("43-image-prompts");
});

test("upload artwork and pictures: recognised and checked automatically", async () => {
  await page.getByRole("tab", { name: /3. Pictures & files/ }).click();
  await expect(page.getByText("Still needed:", { exact: true })).toBeVisible();
  await page.getByLabel("Choose files").setInputFiles([await picture("01-artwork.png", 3000, 3600, true), await picture("02-main.png", 2700, 2025, false),
    { name: "broken.png", mimeType: "image/png", buffer: Buffer.from("not an image") }]);
  await expect(page.getByText("Used as Production artwork")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("Used as Main listing image")).toBeVisible();
  await expect(page.getByText("Not accepted")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Production artwork" })).toBeVisible();
  await shot("44-upload");
});

test("the proof desk on Home is decorative, with the picture in plain HTML", async () => {
  const back = page.url();
  await page.goto("/");
  const desk = page.locator("[data-desk]");
  // The desk only appears when today's task has a picture; whatever it shows, the picture is real HTML with a name.
  if (await desk.count()) {
    await expect(desk.getByRole("img").first()).toHaveAttribute("alt", /.+/);
    const canvas = desk.locator("canvas");
    if (await canvas.count()) await expect(canvas.first()).toHaveAttribute("aria-hidden", "true");
  }
  await expect(page.getByRole("region", { name: "Do this next" }).getByRole("heading", { level: 1 })).toBeVisible();
  await page.goto(back);
});

test("make a listing picture on the 3D mockup bench", async () => {
  const back = page.url();
  await page.getByRole("link", { name: "Make pictures on the 3D bench" }).click();
  await expect(page.getByRole("heading", { name: "Mockup bench", level: 1 })).toBeVisible();
  await page.getByLabel("Lifestyle").check();
  await page.getByLabel("In a frame").check();
  const add = page.getByRole("button", { name: "Add to listing pictures" });
  await expect(add).toBeEnabled({ timeout: 30_000 }); // the artwork has loaded into the scene
  await shot("44b-mockup-bench");
  await add.click();
  await expect(page.getByText("Added to the listing pictures as a 3D render")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Already in the listing")).toBeVisible();
  await page.goto(back);
  await expect(page.getByText(/3D render: Lifestyle, in a frame/).first()).toBeAttached();
});

test("preview, confirm and publish", async () => {
  await page.getByRole("tab", { name: /4. Listing preview/ }).click();
  await expect(page.getByText("Ready to publish").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("How it will look on Etsy")).toBeVisible();
  // Proof sheet: each check sits in the margin beside the part of the listing it is about.
  const checks = page.getByRole("complementary", { name: "Checks" });
  await expect(checks.getByRole("region", { name: "Checks: Pictures" })).toBeVisible();
  await expect(checks.getByRole("region", { name: "Checks: Price and profit" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Publish (practice)" })).toBeDisabled(); // needs the owner's own words
  await page.getByLabel("What did you decide or change yourself?").fill(CONTRIB);
  const ack = page.getByLabel("I have read these points");
  if (await ack.count()) await ack.check();
  await shot("45-preview");
  await page.getByRole("button", { name: "Publish (practice)" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Publish" }).click();
  await expect(page.getByText("Practice mode: published on the local stand-in")).toBeVisible({ timeout: 60_000 });
  await shot("46-published");
});

test("the published product appears in Products", async () => {
  await page.goto("/products");
  await page.getByRole("tab", { name: "Published" }).click();
  await expect(page.getByText("Published").nth(1)).toBeVisible();
  await shot("47-products");
});

test("a digital product: the real download file is made, then published", async () => {
  await createFromIdea("digital");
  await page.getByRole("tab", { name: /3. Pictures & files/ }).click();
  await expect(page.getByText(/made by the app/).first()).toBeVisible({ timeout: 60_000 });
  await page.getByLabel("Choose files").setInputFiles([await picture("02-main.png", 2700, 2025, false)]);
  await expect(page.getByText("Used as Main listing image")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("tab", { name: /4. Listing preview/ }).click();
  await expect(page.getByText("Ready to publish").first()).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("What did you decide or change yourself?").fill(CONTRIB);
  const ack = page.getByLabel("I have read these points");
  if (await ack.count()) await ack.check();
  await page.getByRole("button", { name: "Publish (practice)" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Publish" }).click();
  await expect(page.getByText("Practice mode: published on the local stand-in")).toBeVisible({ timeout: 60_000 });
});

test("simple orders, setup wizard and phone layout", async () => {
  await page.goto("/orders");
  await expect(page.getByRole("tab", { name: /Action required/ })).toBeVisible();
  await shot("48-orders");
  await page.goto("/setup");
  for (let i = 0; i < 6; i++) await page.getByRole("button", { name: /^(Next|Save and continue)$/ }).click();
  await expect(page.getByLabel("Ideas per click")).toHaveValue("5");
  await shot("49-setup");
  await page.setViewportSize({ width: 390, height: 844 });
  for (const href of ["/", "/opportunities", "/create", "/products", "/orders", "/setup", "/finance", "/performance", "/listings", "/settings/status"]) {
    await page.goto(href);
    await page.waitForTimeout(900);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), href).toBeLessThanOrEqual(0);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
});

test("development mode and launch readiness", async () => {
  await page.goto("/");
  await page.getByRole("button", { name: /^Practice · nothing real is sold or spent/ }).click();
  await expect(page.getByRole("dialog", { name: "Workspace" }).getByText("Real publishing, supplier orders and paid services are locked.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("link", { name: /^Before launch/ })).toBeVisible();
  await page.goto("/readiness");
  await expect(page.getByText("Not commercially validated").first()).toBeVisible();
  await expect(page.getByText("Deferred production verification").first()).toBeVisible();
  await shot("51-readiness");
  await page.goto("/settings?tab=business");
  await expect(page.getByText("Development Mode (locked)")).toBeVisible();
  await expect(page.getByRole("button", { name: "Activate Commercial Mode" })).toBeDisabled();
  await shot("52-business-mode");
  const r = await call("/api/business/activate", { phrase: "ACTIVATE COMMERCIAL MODE", fees_reviewed: true, acknowledged: [] });
  expect(r.body.error.code).toBe("not_ready"); // locked on the server, not only in the interface
  await page.goto("/finance");
  await expect(page.getByText("Reserved", { exact: true })).toBeVisible();
});

test("costs and free mode: nothing costs money by default", async () => {
  await page.goto("/costs");
  await expect(page.getByText("Free Mode is on: no service charges this month")).toBeVisible();
  await page.getByRole("button", { name: /^Practice ·/ }).click(); // Free Mode is shown in the workspace menu
  await expect(page.getByRole("dialog", { name: "Workspace" }).getByText("Anything that could cost money is blocked unless you allow it.")).toBeVisible();
  await page.keyboard.press("Escape");
  const row = page.locator("li").filter({ hasText: "OpenAI API" });
  await expect(row.getByText("Known paid")).toBeVisible();
  await expect(page.getByText("Local AI on this computer")).toBeVisible();
  await expect(page.getByText("Etsy fees that cannot be switched off")).toBeVisible();
  await shot("50-costs");
  const r = await call("/api/costs/free-mode", { enabled: false }, "PUT");
  expect(r.body.error.code).toBe("phrase_required"); // cannot be switched off by accident
});
