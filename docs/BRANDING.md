# Branding (Data Lager)

Everything about the name and logo lives in a few files under `apps/web`.

| What | Where |
|---|---|
| App name, tagline, which logo to show | `src/branding.ts` |
| The logo drawings and animation hooks | `src/components/Logo.tsx` |
| Logo animation and sign-in panel styles | the "brand and logo" part of `src/styles.css` |
| Browser tab title | `index.html` (first load) and `TitleManager` in `src/App.tsx` (per page, e.g. "AI Assistant · Data Lager") |
| Favicon and phone icon | `public/favicon.svg`, `public/favicon-32.png`, `public/apple-touch-icon.png` |
| Wordmark font | Roboto Slab Bold (`@fontsource/roboto-slab`, imported in `src/main.tsx`) |

## Colours, light mode and dark mode

Every colour is a variable at the top of `apps/web/src/styles.css`. Light and dark are the same design with two sets
of values. People choose Light, Dark or "Match my device" in Settings; see `docs/UI.md`.

The palette is five colours, each with one job:

| Colour | Variable | Used for | Not used for |
|---|---|---|---|
| Navy `#0C1E43` | `--brand-navy` | Sidebar, text, buttons (light mode) | |
| Blue `#399DC9` | `--brand-blue` | First chart colour, buttons in dark mode, the collaboration card. Links use a darker shade (`--link`) so they pass contrast on white | Small text on white (3.1:1) |
| Orange `#FC7E31` | `--brand-orange` / `--accent` | The one accent: the current page in the menu, the line under page titles, step numbers, second chart colour; the neck band in the logo (on navy) | Text on a light background (2.6:1), warnings or errors |
| Gold `#F4BD01` | `--brand-gold` | Notice borders, avatar initials, the dashed drop area | Text on a light background |
| Mist `#D5E0E3` | `--brand-mist` | Borders and dividing lines | |

Meaning colours stay separate from brand colours: red = error or breached, amber-brown = warning or at risk, green = fine.
Text on orange or gold is always navy. Measured contrast for text is at least 4.5:1 in both themes. Two chart
fills on white are below 3:1 (orange 2.6, gold 2.2); every chart also has labels, a legend and a "Show table" view,
so nothing depends on those fills alone.

## The logo's colours

The logo is drawn in the same palette as the screens (`LOGO_COLORS` at the top of `src/components/Logo.tsx`):
amber beer (`#F89E19`, also the colour of "Lager" in the name), the brand orange neck band (the accent colour),
a cream label, four navy chart bars, and mist-coloured bubbles. The amber is the mid-point between the brand gold
and the brand orange: bright enough to read as beer, not as dark as a deeper orange. It is the only logo colour
outside the five brand colours. It always sits on navy: the sidebar, the sign-in panel and the
favicon tile are navy in light and dark mode alike, so the logo looks the same in both.

The sidebar and the sign-in page draw it from that one file. The favicon cannot import it, so `public/favicon.svg`
repeats the colours, and `Logo.test.tsx` fails if the two drift apart. After editing `favicon.svg`, regenerate
`favicon-32.png` (32 px) and `apple-touch-icon.png` (180 px, square corners) from it. Browsers keep favicons for
a long time; a hard refresh or a new tab may be needed to see a new one.

## Change which logo is shown

In `src/branding.ts`, set `LOGO_VARIANT` to one of:

* `"bottle-bits"` bottle with a bar-chart label and a liquid of 1s and 0s (default)
* `"bottle"` bottle with a bar-chart label
* `"glass"` glass of beer with data pouring in

## The animation

Plain CSS on the SVG (no libraries). On the sign-in page the cap pops, fizz rises, the bars grow and the
bits drift upward; hovering over the logo replays it (at most every 3 seconds). The sidebar logo is still.
Anyone whose computer is set to "reduce motion" sees the still logo. The favicon cannot animate.

## Using the designer's final artwork

These drawings are a first version made to match the draft logos. To use final files: put the designer's
SVG into `src/components/Logo.tsx` (replace the contents of the `Bottle` or `Glass` function, keeping the
`logo-cap`, `logo-bar`, `logo-bit` and `fz` class names on the parts that should move), and update the
wordmark font in `src/main.tsx` and `.wordmark` in `styles.css`. Redraw `public/favicon.svg` the same way
and regenerate the two PNG icons from it.
