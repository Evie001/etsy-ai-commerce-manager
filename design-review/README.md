# Shop Manager: visual design review

7 December 2026. A review only: no code was changed while it was carried out. The findings marked fixed in the
project's pull request were addressed afterwards; the screenshots show the state before those fixes.

## What was captured

- **Tool:** Playwright, using Chrome.
- **App:** a separate preview copy (web on port 3011, API on 8011, database `acm_preview`). It ran the current, uncommitted redesign with practice data:
  - three products: "Calm daily planner" with no picture, "Botanical weekly planner" with a listing photo, and "Botanical wall print" with artwork;
  - four sample ideas.
- **Total:** 166 screenshots. They are kept on the owner's computer only (about 64 MB, git-ignored); the compressed contact sheets in `contact-sheets/` are in the repository.

| Folder | Viewport | Pixel density | Files |
|---|---|---|---|
| `screenshots/desktop/` | 1440 × 900 | 2× (2880 × 1800) | 99 |
| `screenshots/tablet/` | 834 × 1112 | 2× | 29 |
| `screenshots/mobile/` | 390 × 844 | 3× | 38 |

- **File names:** `NN-screen-state-theme.png`. A `-full` ending means a full-page capture.
- **States covered:**
  - **Home:** loading, hover on the main action, hover on Up next, the light following the pointer, keyboard focus, reduced motion, and the money details opened.
  - **Panels and dialogs:** the status popover, search, notifications, the assistant, and the emergency-stop and "Make this product" dialogs.
  - **Ideas:** filters and row hover.
  - **Product workspace:** every tab, the publish checks and check hover, and an upload.
  - **Mockup bench:** every picture type × shown-as combination, desk colours, and the no-artwork state.
  - **Other pages:** each Results tab, Money, Settings, the Costs / Free Mode page, and the login error.
  - **Phone and tablet:** the menu drawer and the status popover.
- **Capture log:** `screenshots/capture-log.txt` lists four failures from the first run (two bench selectors and two phone taps). All four were captured again afterwards, so every screenshot listed above exists.
- **Contact sheets:** `contact-sheets/` holds side-by-side overviews used in this review. `ref.png` shows the earlier reference design (left) beside the current one (right).

## What it was compared against

- **There is no `DESIGN.md` in this project.** No design-system document exists, so the comparison uses these instead:
  1. `PRODUCT.md`: Brand Commitments (a premium 3D identity that conveys intelligence, precision and control), the WCAG 2.2 AA target, and accessible alternatives to 3D.
  2. The "Proof Room" direction recorded in `frontend/src/app/globals.css`:
     - paper proofs on a blotter-blue board in the light theme, and a darkroom / light table in the dark theme;
     - proof red only for publish blockers;
     - practice figures shown in non-photo blue;
     - the figure rule: recorded figures solid, estimates dashed, unknown figures shown as a dash.
  3. Earlier reference screenshots in `docs/screenshots/studio-redesign/` (e.g. `03-dark-home-returning.png`, `31-dark-listing-preview.png`) and `docs/screenshots/simple-mode/`.
- Writing a `DESIGN.md` (`/impeccable document`) would give future reviews a fixed standard to check against.

## Summary

- **Home and the Mockup bench** carry the new identity. On Home there's one clear action, a large confident headline, and a 3D stack of paper proofs that reacts to the pointer. The bench produces usable listing pictures.
- **Everywhere else** still uses the previous standard dark admin layout: card panels, tab strips, rows of tags and filled green buttons. The "premium, immersive 3D" promise stops after the first screen.
- **The Money and Settings screens still show the $100 starting budget.** `PRODUCT.md` has dropped it.
- **The 3D has no real lighting design.** Light and shadow are flat. The dark theme isn't yet the "darkroom / light table" that was agreed, just a dark blue-black background.

Severity: **High** = breaks a product rule or is clearly visible to the owner; **Medium** = weakens quality noticeably; **Low** = polish.

## Weaknesses by category

### Composition

| Sev. | Finding | Evidence |
|---|---|---|
| High | The new look stops at Home. Ideas, Products, the product workspace, Results, Money, Settings and My shop data all use bordered panels with headings and tabs, the previous admin template. Nothing ties them to the paper proofs on Home. | `contact-sheets/pages.jpg`, `pages2.png`, `work.png` |
| High | The workspace header puts a box inside a box. The "Still needed" panel holds a second dark panel holding a "No picture yet" frame, which leaves a large dead square on the left. | `desktop/30-workspace-blank-dark.png` |
| Medium | Results shows "nothing yet" three times. A "Nothing is live yet" sentence comes first, then tabs, then a "No live listing yet" empty state with an icon. Below that are three ⓘ footnotes and two collapsed sections, all for an empty page. | `desktop/70-results-dark.png` |
| Medium | Settings leaves most of the screen empty. The form uses about 60% of the width in one column, with a large blank area on the right. Above it is a 12-tab strip. | `desktop/90-settings-dark.png` |
| Medium | **Tablet Home is unbalanced.** The proofs and headline stack on the left half, leaving the right half empty for the first screenful. | `tablet/01-home-light.png` |
| Medium | **The tablet top bar overflows.** The "Practice · nothing real is sold or spent" pill wraps onto two lines, "Ctrl K" breaks in two, and the breadcrumb is cut to "Products / Mock…". | `tablet/50-bench-dark.png` |
| Low | **My shop data repeats its steps.** A "Steps" tab strip duplicates the numbered list below it, and the right panel is mostly empty rows of "0 · nothing yet". | `desktop/60-shop-dark.png` |
| Low | **The Home proofs touch the screen edge on a phone.** The right-hand proof is clipped by the edge at 390 px. | `mobile/01-home-dark.png` |

### Typography

| Sev. | Finding | Evidence |
|---|---|---|
| High | **Money shows "$20 . 00".** The large figure has visible gaps around the decimal point, so it reads like a typing error. The same happens on the phone. | `desktop/85-money-dark.png`, `mobile/85-money-dark.png` |
| High | Idea evidence shows raw numbers: "2700.0000 per month", "38000.0000 listings", "8.0000 USD". | `desktop/13-idea-detail-dark.png` |
| Medium | The product name appears twice on Home. "Calm daily planner" is printed on the top proof and again as the large headline beside it, so the proof is a second copy of the heading, not a picture. | `desktop/01-home-dark.png` |
| Medium | Too much secondary text is around 12–13 px grey: sidebar sub-links, card notes, "Margin 78.7% · medium confidence", and the money panel notes. The big headlines are strong, but the reading text below them is small and low-contrast. | `desktop/10-ideas-dark.png`, `desktop/01-home-dark.png` (profit card) |
| Medium | Three label styles are mixed: outlined tags ("In development"), coloured filled tags ("Practice", "Action required", "Validated"), and tags inside tags ("Why look: Sample idea [Entered]"). There's no single tag style. | `desktop/10-ideas-dark.png`, `desktop/30-workspace-blank-dark.png` |
| Low | The "Shop Manager" name wraps onto two lines in the phone menu. | `mobile/97-menu-open-dark.png` |
| Low | The tablet workspace steps wrap to three or four lines each ("Listing / preview / Action required"). | `tablet/40-workspace-art-light.png` |

### Originality

| Sev. | Finding | Evidence |
|---|---|---|
| High | **The login screen has no identity.** It's a small default card in the middle of a dark screen: no proofs, no board, no 3D. It's the first thing the owner sees. | `desktop/00-login-dark.png` |
| Medium | These pieces look like a stock component kit: filter pill rows (Ideas has 8, Products 5), the dashed "Drop your pictures here" upload box with a round icon, the empty state with an inbox icon, plain browser dropdowns ("Context only", the currency fields), and blurred dialogs. They are the parts that most read as generated. | `desktop/33-pictures-files-dark.png`, `desktop/13-idea-detail-dark.png`, `desktop/14-idea-make-product-dialog-dark.png` |
| Medium | **Lost character compared with the reference.** The earlier Home (`docs/screenshots/studio-redesign/03-dark-home-returning.png`) had warm paper-and-ink colours, a serif greeting and a row of real product pictures. The new one is cooler and more focused, but with practice data it shows almost no real product art: the main proof is blank and the back proofs are plain beige rectangles. | `contact-sheets/ref.jpg` |
| Low | All three Ideas rows use the same grey square with a type icon instead of a picture. The list is all text and tags. | `desktop/10-ideas-dark.png` |

### 3D rendering

| Sev. | Finding | Evidence |
|---|---|---|
| High | **The Home proofs are blank paper.** With no product picture, the top proof shows only the title, and the two proofs behind it are plain beige blocks. The 3D does its job only once pictures exist. | `desktop/01-home-dark.png`, `desktop/01-home-light.png` |
| Medium | **The bench frame looks like a plastic box.** It's a thick, flat black extrusion with hard edges, and the close-up shows a harsh black wedge. Real frames have a thinner profile, a mitred corner and some reflection. | `desktop/51-bench-main-picture-in-a-frame-dark.png`, `desktop/53-bench-close-up-in-a-frame-dark.png` |
| Medium | **The bench tablet looks like a toy.** The bezel is very thick and evenly rounded, the screen has no glass reflection, and nothing on the device looks like a real tablet. | `desktop/56-bench-lifestyle-on-a-tablet-dark.png`, `desktop/52-bench-lifestyle-on-a-tablet-light.png` |
| Medium | **The wood desk is a flat brown colour,** with no grain, no texture and no change across the surface. | `desktop/58-bench-dark-wood-desk-dark.png` |
| Low | **The stack of pages shows its bottom edges as thin outlines** instead of paper thickness. | `desktop/55-bench-lifestyle-stack-of-pages-dark.png` |
| Low | **The sample wall print uses planner artwork.** That's a fault in the practice data, not the design, but it makes the bench look less convincing in these screenshots. | `desktop/50-bench-dark.png` |

### Lighting

| Sev. | Finding | Evidence |
|---|---|---|
| High | **The dark theme isn't a darkroom yet.** The agreed direction was "prints glowing on a light table in a dim room". What ships is the standard blue-black background with a faint pool of light. The proofs don't glow, nothing on the page is lit by them, and the rest of the dark screens get no special lighting. | `desktop/01-home-dark.png`, `desktop/05-home-light-follows-pointer-dark.png` |
| Medium | **The bench lighting is flat and even.** In the main and lifestyle shots everything is equally bright, with no key light, highlight or falloff. The only depth comes from a soft contact shadow. | `contact-sheets/bench.jpg` |
| Medium | **The pointer-following light is hard to see.** The resting state and the pointer-follow state look almost the same at full size. | `desktop/05-home-light-follows-pointer-*.png` vs `01-home-*.png` |
| Low | **The light theme board is pale grey,** not the blotter blue the direction describes. | `desktop/01-home-light.png` |

### Animation and motion

Motion can't be shown fully in still pictures. These points come from comparing states.

| Sev. | Finding | Evidence |
|---|---|---|
| Medium | **The loading state doesn't match the page.** It shows three grey full-width bars, which are replaced by the proofs and headline, so the layout jumps instead of easing into place. | `desktop/02-home-loading-dark.png` → `01-home-dark.png` (`contact-sheets/motion.jpg`) |
| Medium | **There's no entrance motion and hover is very subtle.** Hovering the main action or Up next changes little. The proofs don't settle onto the desk when they appear. | `03-home-hover-main-action-*.png`, `04-home-hover-up-next-*.png` |
| Low | **Reduced motion works.** The reduced-motion capture is a correct still version of the same scene, with nothing missing. Noted as a strength. | `desktop/95-home-reduced-motion-dark.png` |

### Usability

| Sev. | Finding | Evidence |
|---|---|---|
| High | **The $100 budget is still on screen.** Money opens on "Can spend (practice) $20.00", "Simulated capital $100.00", "Kept in reserve $80.00", "Capital & budgets", "Record a capital deposit" and "Budgets". Settings has a "Capital policy" tab. This contradicts `PRODUCT.md`, which says the app must not assume a starting budget or spending limit. | `desktop/85-money-dark.png`, `desktop/90-settings-dark.png`, `mobile/85-money-dark.png` |
| High | **The workspace offers two main actions.** "Upload" (in the Still needed panel) and "Write the listing" (in Your listing) are both filled green buttons on the same screen. On the publish step, "Before you can publish" has its own filled "Upload" too. | `desktop/30-workspace-blank-dark.png`, `desktop/41-listing-preview-with-checks-dark.png` |
| Medium | **The bench is a dead end with a listing photo.** "Calm daily planner" and "Botanical weekly planner" show "no artwork yet", even though one has a listing photo, and there's no one-step way to use that photo. | `desktop/59-bench-no-artwork-dark.png` |
| Medium | **Idea decisions all look alike.** The idea page offers five decision buttons in a row (Make this product, Look into it more, Keep an eye on it, Not enough evidence yet, Reject), and four of them have the same weight. | `desktop/13-idea-detail-dark.png` |
| Medium | **Every Products card has a filled button.** "Check and publish" and "Add pictures" appear on every card, so no product stands out as the next one to work on. | `desktop/20-products-dark.png` |
| Medium | **Tab strips are cut off on a phone.** Results ("Decision h…"), Money ("Scenar…"), Settings ("Preferen…") and the bench product picker ("Botanical we…") are cut off with no sign that they scroll. | `mobile/70-results-dark.png`, `mobile/85-money-dark.png`, `mobile/90-settings-dark.png`, `mobile/50-bench-dark.png` |
| Low | **The Ideas filters take three rows on a phone** before the first idea appears. | `mobile/10-ideas-dark.png` |
| Low | **These work well (noted as strengths):** the status popover explains the three safety settings clearly, search groups its results, the emergency-stop dialog says exactly what happens, and keyboard focus on the main action is a clear, solid ring. | `contact-sheets/states.jpg`, `desktop/06-home-keyboard-focus-main-action-dark.png` |

### Consistency

| Sev. | Finding | Evidence |
|---|---|---|
| High | **Red is used where nothing is blocked.** The direction keeps proof red for publish blockers. It also appears on "Speaks against (0)" on the idea page and on the Emergency stop icon. The amber "Action required" tag on every product header adds alarm to normal work in progress. | `desktop/13-idea-detail-dark.png`, `desktop/30-workspace-blank-dark.png` |
| Medium | **Money doesn't follow the figure rule.** Its figures use green for simulated money, while Home shows practice money in non-photo blue ("$0.00"). | `desktop/85-money-dark.png` vs `desktop/01-home-dark.png` |
| Medium | **Several "no picture" styles.** Home uses a 3D blank proof with the title. The workspace uses a crop-mark frame with "No picture yet". The Ideas and Up next lists use a grey square with an icon. | `desktop/01-home-dark.png`, `desktop/30-workspace-blank-dark.png`, `desktop/10-ideas-dark.png` |
| Medium | **Panels and lists look different from page to page.** Home's Up next is a ruled list, the workspace uses bordered panels with header rules, Ideas uses one long bordered panel of rows, and Results uses a plain ruled line. | `contact-sheets/pages.jpg`, `work.png` |
| Low | **Button labels and styles vary.** Page-header buttons mix ghost, outlined and filled for similar actions, such as "System status" and "Complete setup (optional)" on Settings, or "Start from my own idea" and "Find an idea" on Products. | `desktop/90-settings-dark.png`, `desktop/20-products-dark.png` |

## Compared with the earlier reference

- **Better than before:**
  - Home has one clear next step instead of four.
  - The headline type is far stronger.
  - The money summary no longer shows the budget on Home.
  - Accessibility checks pass on every page (0 WCAG 2.2 AA violations in the final automated run).
  - The phone layout no longer jumps while loading.
  - The bench gives real 3D listing pictures, clearly labelled as renders.
- **Worse or lost:**
  - the warmth of the earlier paper-and-ink colours;
  - the row of the owner's own products with real pictures on Home;
  - the listing preview showing a finished Etsy-like listing with its price (`31-dark-listing-preview.png`). With practice data, the new workspace mostly shows placeholders.
- **Against the Proof Room direction:**
  - The paper proofs and crop marks are in place.
  - The blotter-blue board and the darkroom / light table are not.
  - The proof-red rule and the figure rule are only partly followed (see Consistency).

## Suggested order of fixes

1. **Remove the budget from Money and Settings, with its backend rules.** Already approved. Fix the "$20 . 00" spacing and the raw "2700.0000" numbers at the same time.
2. **Workspace: one filled action per screen.** Remove the box-in-a-box header.
3. **Dark theme as a real darkroom.** Proofs give off light, and the bench gets a key light. Then carry the paper-proof style into Login, Products and the workspace header.
4. **Use one "no picture" style everywhere.** Give the Home proofs real content: when the product has no picture, show its type template rather than a second copy of the title.
5. **Tablet and phone:** make tab strips scroll visibly, shorten the status pill on tablet, and rebalance tablet Home.
6. **Bench realism:** a thinner frame with a mitred corner, a realistic tablet, real wood texture, and paper thickness for the stack.
7. **Motion:** a loading state shaped like the final page, and a short settle when the proofs appear.
