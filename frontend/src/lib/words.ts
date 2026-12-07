/** Plain-language explanations and error help, kept in one place so wording stays consistent. */

export const GLOSSARY: Record<string, [string, string]> = {
  contribution: ["Contribution profit", "What is left from a sale after Etsy fees, production, shipping and ads. It has to cover your fixed costs, such as software."],
  net: ["Net profit", "What is really left after everything, including software and AI costs."],
  margin: ["Margin", "The share of the price you keep. A 30% margin on a $20 item means you keep $6."],
  breakeven: ["Break-even price", "The lowest price at which you do not lose money on a sale."],
  capital: ["Available cash", "Cash from what you recorded that is not waiting or held. Etsy pays you days after a sale, but suppliers are paid first."],
  exposure: ["Open exposure", "Money already promised to suppliers while you wait for Etsy to pay you."],
  score: ["Score", "How promising an idea looks, from 0 to 100, using only data on record. Missing information counts as zero, so adding data can raise it."],
  coverage: ["Information available", "How much of the score is backed by data. Below 60% means you are mostly guessing."],
  gates: ["Must-pass checks", "Protected names, Etsy's rules and your minimum profit. Failing one blocks an idea however high it scores."],
  nature: ["Real, estimated or practice", "Real means it happened. Estimated means it was calculated. Practice means it is made up for testing."],
  taxonomy: ["Etsy category number", "Etsy files every listing under a numbered category. Search for yours and pick one; the number is filled in."],
  disclosure: ["AI disclosure", "Etsy requires you to tell buyers when AI helped create the product. The app adds this text for you."],
  partner: ["Production partner", "The company that prints and ships for you. Etsy requires you to name it."],
  contribution_note: ["Your creative part", "Etsy does not allow products made entirely by a machine. Write what you chose or changed: wording, colours, layout."],
  tags: ["Tags", "Up to 13 short phrases buyers might type. Each may have 20 characters."],
  taxfx: ["Exchange rate", "Etsy charges Moroccan sellers part of its fee in dirhams, so the app needs a rate to work out your profit."],
  practice: ["Practice mode", "A separate practice workspace. Orders, supplier steps and money are simulated and kept apart from real shop data; real publishing and payments stay locked."],
  livelock: ["Safety locks", "Two switches that must both be on before anything on Etsy or at a supplier can change."],
  roas: ["Return on ad spend", "Sales earned for each unit of money spent on ads. 3× means $3 of sales per $1."],
  resolution: ["Print quality", "Whether the picture has enough detail to look sharp at its printed size."],
  mockup: ["Mockup", "A picture showing your design on the product."],
};

type Fix = { label: string; href?: string; run?: "fx" };

/** Server error code → what it means and the one thing to do about it. */
export const ERRORS: Record<string, { text?: string; fix?: Fix }> = {
  fx_missing: { text: "An exchange rate is missing, so profit cannot be worked out yet.", fix: { label: "Get today's rate", run: "fx" } },
  ai_not_configured: { text: "This needs an AI connection. You can add one in a minute, or use the option without AI.", fix: { label: "Connect AI", href: "/settings?tab=ai" } },
  no_research: { text: "The app only suggests ideas from real data. Add some first.", fix: { label: "Fetch market data", href: "/research" } },
  etsy_permission: { fix: { label: "Open Data sources", href: "/settings?tab=sources" } },
  source_budget: { fix: { label: "Change the limit", href: "/settings?tab=sources" } },
  design_required: { fix: { label: "Open designs", href: "?tab=design" } },
  files_missing: { fix: { label: "Add files", href: "?tab=files" } },
  human_contribution: { text: "Write a sentence or two about your own creative part (at least 40 characters). Etsy requires it." },
  live_locked: { text: "Real actions are locked for safety, so nothing was sent.", fix: { label: "See safety locks", href: "/automations" } },
  live_disabled: { text: "Real actions are switched off, so nothing was sent.", fix: { label: "See safety locks", href: "/automations" } },
  emergency_stop: { text: "The emergency stop is on, so nothing can run.", fix: { label: "Open Automations", href: "/automations" } },
  ai_daily_limit: { fix: { label: "Change the limit", href: "/automations" } },
  ai_monthly_limit: { fix: { label: "Change the limit", href: "/automations" } },
  draft_limit: { fix: { label: "Change the limit", href: "/automations" } },
  design_limit: { fix: { label: "Change the limit", href: "/automations" } },
  max_order_cost: { fix: { label: "Change the limit", href: "/automations" } },
  daily_supplier_limit: { fix: { label: "Change the limit", href: "/automations" } },
  max_exposure: { fix: { label: "Change the limit", href: "/automations" } },
  insufficient_capital: { fix: { label: "Review money limits", href: "/settings?tab=capital" } },
  not_configured: { fix: { label: "Open settings", href: "/settings" } },
  no_shop: { text: "No Etsy shop is connected yet.", fix: { label: "Connect shop", href: "/settings?tab=etsy" } },
  etsy_reconnect: { fix: { label: "Reconnect", href: "/settings?tab=etsy" } },
  not_approved: { text: "Approve the listing first. Nothing goes to Etsy without your approval." },
  changed_since_approval: { text: "Something changed after you approved it. Please check it and approve again." },
  not_prepared: { text: "Prepare the order first, then send it." },
  insecure_key: { text: "Saved keys would not be protected yet. Close the app, delete the .env file and start it with the Start file." },
  no_products: { text: "Create a product with a price first.", fix: { label: "Create a product", href: "/create" } },
  offline: { text: "The app's server is not answering. If you closed its window, start it again." },
  internal: { text: "Something unexpected went wrong. Nothing was sent. Please try again." },
};

export const STAGE: Record<string, { label: string; next: string; help: string; tab: string }> = {
  design: { label: "Design", next: "Create a design and approve the version you like", help: "Type your text for an instant design, use AI, or upload your own picture.", tab: "design" },
  mockups: { label: "Pictures", next: "Approve at least one picture for buyers", help: "The app can draw pictures for you. A supplier mockup or photo sells better.", tab: "images" },
  listing: { label: "Listing", next: "Write the title, description and tags", help: "Let the app write it, then change whatever you like.", tab: "listing" },
  compliance: { label: "Rules check", next: "Check it against Etsy's rules", help: "Anything that must be fixed is shown in red.", tab: "listing" },
  approval: { label: "Your approval", next: "Read it one last time and approve it", help: "Nothing reaches Etsy without this.", tab: "listing" },
  ready: { label: "Ready", next: "Create the Etsy draft, or download everything", help: "A draft is private. Buyers cannot see it yet.", tab: "listing" },
  etsy_draft: { label: "Etsy draft", next: "Publish when you are happy with the draft", help: "Publishing makes it public and charges Etsy's listing fee.", tab: "listing" },
  published: { label: "Published", next: "Your product is live", help: "Watch its orders and profit, or create another one.", tab: "listing" },
};
export const STAGES = Object.keys(STAGE);

export function verdict(o: { eligible: boolean; score: number; scoring: { coverage_percent?: number }; filters: { name: string; status: string; message: string }[]; inputs: { price_circular?: boolean }; data_expired?: boolean }): { tone: "good" | "warn" | "bad" | "info"; label: string; tip: string } {
  const fail = o.filters.find((f) => f.status === "fail");
  if (fail?.name === "Intellectual property") return { tone: "bad", label: "Avoid", tip: "It may use a protected name. Change the idea." };
  if (fail?.name === "Etsy policy") return { tone: "bad", label: "Not allowed", tip: fail.message };
  if (o.data_expired) return { tone: "info", label: "Needs fresh data", tip: "The licensed figures behind it were deleted. Fetch market data again." };
  if (fail && o.inputs.price_circular) return { tone: "info", label: "Needs a price", tip: "Enter the price you would charge to see if it is worth it." };
  if (fail && /cannot be calculated/.test(fail.message)) return { tone: "info", label: "Needs costs", tip: "Add what it costs to make and ship." };
  if (fail) return { tone: "warn", label: "Not profitable enough", tip: fail.message };
  if ((o.scoring.coverage_percent ?? 0) < 50) return { tone: "info", label: "Possible, little data", tip: "It passes the checks, but there is not much data behind it." };
  if (Number(o.score) >= 60) return { tone: "good", label: "Strong idea", tip: "Good demand and profit for the competition." };
  if (Number(o.score) >= 40) return { tone: "good", label: "Worth a try", tip: "Passes every check with a fair score." };
  return { tone: "warn", label: "Weak", tip: "Passes the checks but the numbers are modest." };
}
