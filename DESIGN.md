# Design: the Proof Room

How Shop Manager looks and behaves, taken from the shipped code (`frontend/src/app/globals.css`, `components/kit.tsx`,
`components/home/`, `components/bench/`). Product goals and users are in [PRODUCT.md](PRODUCT.md). If this file and the code
disagree, the code is the truth and this file should be corrected.

## Idea

The work is a set of proofs on a board. Every product, listing and figure is a sheet that gets checked before it goes out.
Depth comes from paper overlapping on a surface, not from boxes inside boxes. The interface should feel precise and in
control: plain words, one clear next step, and nothing that suggests more certainty than the data has.

- **Light theme:** paper sheets on a blotter blue-grey board (`--background: #d6dfe5`).
- **Dark theme:** a darkroom; the board is near black-blue (`#161b21`) and the 3D proofs rest on a warm pool of light, like prints on a light table.

## Colour roles

| Token | Light | Dark | Use |
|---|---|---|---|
| `--background` | `#d6dfe5` | `#161b21` | The board |
| `--card` | `#fbfbf8` | `#20262d` | A sheet (the `sheet` utility) |
| `--foreground` | `#1c2430` | `#e9edf0` | Ink |
| `--muted-foreground` | `#4f5b66` | `#a3aeb8` | Secondary text |
| `--primary` | `#2f6b4f` | `#74c49a` | Approval green: the way forward, one filled button per view |
| `--proof` / `--destructive` | `#c8322b` | `#f06a5f` | Proof red: only for what blocks publishing, and destructive confirmations |
| `--input` | `#6f7a82` | `#6f7b86` | Field and outline edges, 3:1 against the board |

Amber marks things worth a look (warnings, "speaks against"). Green and red money colours only appear on recorded figures.

## Figure rule

Every money figure says how sure it is (`Figure` and `figureClass` in `components/kit.tsx`):

| Kind | Look |
|---|---|
| Recorded | Solid ink; signed amounts in green or red |
| Estimate | Amber, inside a dashed outline |
| Practice | Non-photo blue (`#33677a` light, `#9cc6d4` dark) |
| Unknown | A dash in muted grey |

`FigureKey` shows the key wherever several kinds meet. Large display figures use `normal-nums`; tables and running counts use
tabular figures.

## Type

- One family: **Schibsted Grotesk** (variable, `next/font`), used for headings, display figures and body text.
- `h1` is weight 800 with -0.022em tracking; display figures use 800 with -0.02em.
- Sentence case everywhere. No eyebrow labels in capitals and no monospace labels (`folio-label` is a quiet 13px semibold).

## Surfaces and components

- `sheet`: rounded-lg card with a low shadow; the one surface style. No nested cards, no side-stripe borders, no gradient text.
- Buttons: one filled primary per view; other actions are outline or ghost. Buttons settle 1px when pressed.
- `ink-link`: text link whose underline draws in from the left on hover and stays on keyboard focus.
- Tabs wrap onto several lines on phones instead of scrolling out of sight.
- Icons come from lucide-react only.
- Keyboard focus is a solid 2px ring with a 2px offset in both themes.

## 3D

- **Home desk** (`components/home/desk.tsx`, `proof-desk.tsx`): up to three paper proofs in React Three Fiber, with a slight
  curl, clear-coat sheen, a strip light, contact shadows and a light that follows the pointer. The canvas loads after the page is
  idle, and an HTML fallback shows the same proofs as flat images while it loads, without WebGL, or with reduced motion.
- **Mockup bench** (`components/bench/scene.tsx`): the product's artwork on paper, a stack, a tablet or in a frame, on five desk
  colours, from three camera shots. Renders are saved as "3D render", never as a photograph of the real item.
- Before a product has a picture, its proof is a blank sheet with crop marks and the product name (`BlankProof` in `artwork.tsx`).

## Motion

- Short and purposeful: hover lifts on proofs, the ink-link underline, the 1px button press, a 600ms staggered fade on the
  sign-in proofs, and one celebration (a stamp pressed onto the sheet when a listing is published).
- Loading states take the shape of the page they become (Home shows the proofs and headline as placeholders).
- `prefers-reduced-motion: reduce` cuts every CSS animation and transition to near zero, and the 3D scenes stay still.

## Accessibility

Target: WCAG 2.2 AA (see PRODUCT.md). Text and field edges meet contrast in both themes; every 3D scene is decorative or has an
equivalent HTML control; status, dialogs and tabs use the Base UI primitives' roles and keyboard support.
