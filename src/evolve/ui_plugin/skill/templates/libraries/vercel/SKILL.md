---
name: vercel-design-library-design
description: Trimmed Vercel dashboard reference for PurrCat UI plugins. Use the token CSS, component contracts, and previews when a user asks for a Vercel-style interface.
user-invocable: true
---
# Vercel Design Skill

Read `README.md` first, then pull only the files you need. `colors_and_type.css` is the
single token source; `preview/component-*.html` is the visual truth.

## Quick map

- `colors_and_type.css` — tokens for colors, type, radius, spacing, shadows, light/dark.
- `components/index.json` — component inventory and shared dashboard patterns.
- `components/{button,card,table,chart,navigation,sidebar}.json` — variants plus the
  design intent for each component.
- `preview/component-{slug}.html` — self-contained demo pages; inspect the anatomy here.
- `README.md` — usage rules and file map.

## Essentials

- Monochrome system: primary `#121212` (light) / `#e5e5e5` (dark); border `#e8e8e8`
  (light) / `#282828` (dark). Emphasis comes from inversion.
- Radius `0.5rem` (8px); spacing base `0.25rem` (4px); shadows are effectively zero.
- Type: `Geist` for UI, `DM Serif Display` for selective contrast, `Geist Mono` for
  technical notation.
- Solo-design prefix: `vercel` (`--vercel-background`, `--vercel-foreground`,
  `--vercel-primary`, …).
- Blue is reserved for charts and the dark-mode selected sidebar state; keep the rest
  monochrome.

## Components

| Slug | Key insight |
|---|---|
| button | Monochrome actions with a single decisive emphasis tier. |
| card | Quiet surfaces with sharp information hierarchy and minimal ornament. |
| table | Dense, readable, operational tables; decoration stays subordinate to scanability. |
| chart | Blue tokens are reserved for insight moments inside a monochrome UI. |
| navigation | Editorial and compact, using contrast shifts instead of bright fills. |
| sidebar | A soft contextual frame, not a second accent canvas. |
