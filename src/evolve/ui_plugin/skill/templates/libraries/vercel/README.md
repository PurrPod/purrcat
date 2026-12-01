# Vercel Design Reference

A compact reference for Vercel's dashboard language: dense, technical, and monochrome,
with blue reserved for charts and selected navigation. It is a reconstruction from a
token-only export.

## Source

- **Library source:** token-only design export
- **Pages:** unavailable in the source bundle
- **Brand owner:** Vercel
- **License:** no license file was included in the source export; brand names and
  upstream assets remain the property of their owners.

## Use

- Read this file and `SKILL.md`; open only the component/preview you need.
- Import `colors_and_type.css`; never hand-roll token values.
- Prefer semantic tokens (`--background`, `--foreground`, `--primary`, `--border`,
  `--radius`, `--spacing`) or the `--vercel-*` aliases.
- Monochrome by default: primary `#121212` in light mode and `#e5e5e5` in dark mode.
  Emphasis comes from inversion, not from color.
- Radius `0.5rem` (8px); spacing base `0.25rem` (4px); shadows are effectively zero,
  borders (`#e8e8e8` light / `#282828` dark) do the separation.
- Charts are the one place blue is allowed; dark-mode `--sidebar-primary` (`#1447e6`)
  may also use it for a selected state.
- Copy is precise and operational ("Deploy", "Preview", "Observability", "Usage",
  "Domains"); no marketing filler.

## Components

| Slug | Key insight |
|---|---|
| `button` | Monochrome actions with a single decisive emphasis tier. |
| `card` | Quiet surfaces with sharp information hierarchy and minimal ornament. |
| `table` | Dense, readable, operational tables; decoration stays subordinate to scanability. |
| `chart` | Blue tokens are reserved for insight moments inside a monochrome UI. |
| `navigation` | Editorial and compact, using contrast shifts instead of bright fills. |
| `sidebar` | A soft contextual frame, not a second accent canvas. |

## Files

- `colors_and_type.css` — the single token source (colors, type, radius, spacing,
  shadows, light/dark themes).
- `components/index.json` and `components/*.json` — variants plus a one-line
  `keyInsight` per component.
- `preview/component-*.html` — self-contained visual truth for each component.
- `SKILL.md` — quick map and design rules.
- `metadata.json`, `library-consumption.json` — machine-readable hints.

This trimmed copy intentionally omits `components.css`, `css.json`, `ui_kits/`, and
`assets/` to keep agent reading cost low. Build layouts from the tokens and previews;
use the host's own icon set instead of a bundled asset pack.
