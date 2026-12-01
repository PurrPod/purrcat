---
name: minimal-dashboard-design
description: Trimmed monochrome dashboard reference for PurrCat UI plugins. Use the token CSS, component contracts, and previews when a user asks for a Minimal-style interface.
user-invocable: true
---
# Minimal Dashboard Design Skill

Read `README.md` first, then pull only the files you need. `colors_and_type.css` is the
single token source; `preview/component-*.html` is the visual truth.

## Quick map

- `colors_and_type.css` — tokens for colors, type, radius, spacing, shadows.
- `components/index.json` — component inventory and cross-component patterns.
- `components/{button,card,table,chart,navigation,sidebar}.json` — variants plus the
  design intent for each component.
- `preview/component-{slug}.html` — self-contained demo pages; inspect the anatomy here.
- `README.md` — usage rules and file map.

## Essentials

- Monochrome system: primary `#18181b`, border `#e4e4e7`, muted `#f5f5f5`; charts use
  the same grayscale brand ramp.
- Radius `0.75rem` (12px); spacing base `0.25rem` (4px); flat surfaces with no visible
  shadow — separate with borders and tonal steps.
- Type: `Geist` for UI, `DM Serif Display` for selective emphasis, `Geist Mono` for data.
- Solo-design prefix: `minimal` (`--minimal-background`, `--minimal-foreground`,
  `--minimal-primary`, …).
- Measurement chips (pass/fail/warn) are the exception where semantic green/orange/red
  may appear; everything else stays tonal.

## Components

| Slug | Key insight |
|---|---|
| button | Dense, calm actions with high-contrast fills and no decorative shadow. |
| card | Framed content blocks that rely on border contrast rather than depth. |
| table | Quietly structured data views with subtle dividers and restrained state color. |
| chart | The main chromatic release point, drawn from the same brand ramp. |
| navigation | Editorial and quiet, using spacing and weight shifts over bright fills. |
| sidebar | A first-class tonal pattern, not just a bordered container on the side. |
