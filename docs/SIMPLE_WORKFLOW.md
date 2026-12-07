# Simplified workflow (Simple Mode)

Simple Mode is the default. The owner's normal work is six steps:

1. **Generate Product Ideas** (Dashboard or Discover Products).
2. **Create this product** on the idea they like.
3. **Copy master prompt** into ChatGPT (Image Prompts tab, or the Open ChatGPT button).
4. **Drop the pictures** (and any files) into Upload Images & Files.
5. Read **Preview & Publish**, type one sentence about their own creative part.
6. **Publish to Etsy** and confirm.

Everything between those clicks runs in the background. Advanced Mode (button in the top bar) shows every original tool. Nothing
was removed: market research, finance, suppliers, AI settings, compliance terms, marketing, automations and logs stay available under
**More tools** in Simple Mode.

## Interface

| Section | Path | What it does |
|---|---|---|
| Dashboard | `/` | Generate Product Ideas, **Action required** (only what needs a person), counts, money, recent orders |
| Discover Products | `/discover` | One-click discovery, idea cards, saved ideas, what could not be measured |
| Create & Publish | `/create` | Products in progress grouped by what they need next (`/create?manual=1`: the old five-step creator) |
| Products | `/products` | Every product, its phase, View on Etsy |
| Orders | `/orders` | Six plain statuses: New, Processing, In production, Shipped, Completed, Action required (`?full=1`: full tools) |
| Settings | `/settings`, `/setup` | Guided setup in eight steps, plus all original settings |

Product workspace `/products/{id}` in Simple Mode: **A. Product information**, **B. Image prompts**, **C. Upload images & files**,
**D. Preview & publish**, and an optional **Marketing** tab. `?view=advanced` opens the original workspace.

## Background workflows (`services/workflow.py`)

A `workflows` row holds an ordered list of steps, each with its own status. The job `workflow.run` executes unfinished steps in order and
saves after each one. Properties:

- **Resumable**: Continue restarts at the first unfinished step; finished steps are never repeated.
- **Idempotent**: internal steps check what exists before creating anything; external steps use `guard.once`.
- **Restart-safe**: at start-up, `workflow.recover` continues flows whose job died. An Etsy or supplier call interrupted mid-way leaves
  its idempotency key `pending`/`unknown`, so the resumed step stops and asks a person (Activity → operations) instead of repeating it.
- **Optional steps** (Etsy category lookup, marketing) may fail; the flow ends `partial` and publishing is not delayed.
- **Emergency stop and Stop** take effect between steps. A second click joins the running flow.

| Flow | Steps |
|---|---|
| `discover` | review freshness → refresh stale data (the existing market collection, within source budgets) → ideas → score, gates, rank |
| `prepare` | identity and specs → choose supplier (explained) → price and profit → download files (digital) → Etsy category → listing → image prompts → marketing → checks |
| `publish` | verify content still matches the confirmation → supplier product → Etsy draft with pictures/files (resumes an existing draft) → publish → verify it is active → save URL |

## Rules kept

- Ideas come only from evidence. With no figure available, discovery stops with `no_research` and lists the limitations.
- Data younger than `market.stale_after_hours` (default 24) is reused; older data is refreshed first.
- Ideas per click: `automation.opportunities_per_run` (default 5; Setup → Research). Rejected or approved ideas are never suggested again.
- Prices, fees, profit and break-even: `finance.py` (Decimal). The price is the idea's market price; without one, the target-margin price is
  used and labelled as such (it still cannot pass the opportunity profit gate).
- Supplier: the best saved offer by `compare_suppliers`, with the reason and alternatives; the owner can switch.
- Materials are written only when the supplier confirms them. Sizes, delivery dates and costs are never invented.
- The creative contribution is typed by the owner (40+ characters). The app never writes it and never approves its own work.
- Approval is bound to content twice: the preview fingerprint (`launch.preview_hash`) must match at confirmation, and the existing
  `state_hash` must still match in the publish flow. Any change stops it.
- Simulation and live never mix; live publishing still needs both live locks; publishing is never automatic.

## Image prompts (`services/creative.py`)

The brief (concept, audience, art direction, composition, palette, typography, mood, positioning, identity, technical requirements, what
to avoid) is built from product facts; an AI model may refine the creative wording only when a cloud provider is connected. The master
prompt asks ChatGPT for separate images, one per reply, in a fixed order with file names (`01-artwork.png`, `02-main.png`…) that the
upload step recognises. Production artwork is distinguished from listing and marketing pictures. Every version is kept (`prompt_sets`).

Image list by type: print-on-demand → artwork (print size from the supplier print area or the type default, transparency where the
product needs it), main, front mockup, lifestyle, close-up, personalization/variation when relevant, social. Digital → artwork for wall
art, invitations and templates; the planner PDF is made by the app; main, lifestyle, close-up, contents, social.

## Uploads (`services/intake.py`)

Originals are stored unchanged. Roles are suggested from the file name, then from size and transparency. Certain suggestions are applied
immediately; uncertain ones wait for the owner. Checks: format (content-sniffed), duplicates (SHA-256), print resolution and aspect
(`imaging.validate_print`), transparency, Etsy's 2000 px recommendation, 20 MB download limit. Low-resolution artwork is reported as not
print-ready and is never enlarged automatically. WebP listing pictures are converted to JPEG for Etsy; the original stays stored. Social
pictures are never sent to Etsy. AI-made pictures add the AI disclosure automatically.

## Mockup bench (`/mockups`)

Once a product has artwork, the bench shows it in 3D in the browser: as a printed sheet, a stack of pages, on a tablet or in a frame,
on a choice of desk colours, from three camera positions that match Etsy's picture slots (main, lifestyle, close-up). **Add to listing
pictures** saves the exact frame at 2667 × 2000 px as an image of kind `render`, labelled "3D render: …", approved straight away. A render
is tied to the product's newest artwork version, inherits its AI and practice flags, and is never treated as a photo of the real item
(the print-on-demand "no real photo or supplier mockup" review still applies). Everything runs locally: three.js is loaded only on this
page, the lighting is generated in the browser (no downloaded lighting files) and the scene only redraws while something changes.

## Look and feel

The interface is a **proof room**: paper sheets on a blotter-blue board, ink for text, approval green for the way forward and proof red
only for what blocks publishing. One typeface (Schibsted Grotesk). The listing preview is a proof sheet: each check is pinned to the part
of the listing it is about (pictures, price, text, files, publishing), with a numbered mark on the listing and its fix in the margin.
**Figure rule:** a recorded amount is solid ink, an estimate has a dashed outline, a practice figure is non-photo blue, an unknown one is a
dash (`Figure` in `components/kit.tsx`).

## Readiness (`launch.readiness`)

Recomputed on every view, writing nothing: emergency stop, live locks, shop, artwork, download files, listing pictures, supplier
configuration (including suppliers whose API cannot receive artwork), price and profit against your minimums, estimated costs, every
compliance rule (`compliance.collect`). Result: **Ready to publish**, **Action required** or **Blocked** (protected terms, prohibited items,
practice placeholders in the real shop), each item with a direct fix (go to a tab, raise the price to the minimum, remove the background,
make files from the artwork, enter a supplier id, get the exchange rate).

## API (`/api/simple/...`)

`GET home` · `POST/GET discover` · `POST ideas/{id}/create|save|reject|restore` · `GET products` · `GET/PATCH products/{id}` ·
`POST products/{id}/prepare` · `POST products/{id}/prompts` · `POST products/{id}/prompts/{key}/regenerate` · `GET products/{id}/prompts/history` ·
`POST products/{id}/upload` (multipart, many files) · `POST products/{id}/assign` · `POST images/{id}/role` · `POST products/{id}/fix` ·
`GET products/{id}/preview` · `POST products/{id}/publish` · `POST workflows/{id}/resume|cancel` · `GET orders` · `GET/PUT setup`

## Database

Migration `0003`: `workflows` (environment, kind, entity, status, steps, params, result, message, job_id, started_by, finished_at) and
`prompt_sets` (product, version, direction, brief, master, prompts, checklist, origin, active, author). New setting `market.stale_after_hours`.

## Screenshots

Practice-mode screenshots from the browser test run are in `docs/screenshots/simple-mode/` (40 dashboard … 49 setup).
