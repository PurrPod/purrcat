# Minimalist Design Reference

A compact, monochrome dashboard reference for UI plugins. It is a reconstruction of
**Minimal Dashboard** from a token-only export: framing, cadence, and restraint matter
more than brand decoration.

### Source: Figma library name not provided, page count not provided, brand owner not provided.
### No license file was included in the source export; brand names and upstream assets remain the property of their owners.

## Use

- Read this file and `SKILL.md`; open only the component/preview you need.
- Import `colors_and_type.css` and consume its tokens; do not hand-roll colors,
  radii, or spacing.
- Prefer semantic tokens (`--background`, `--foreground`, `--primary`, `--border`,
  `--muted`, `--radius`, `--spacing`) or the `--minimal-*` aliases.
- Flat by design: shadows are effectively zero. Separate surfaces with borders and
  small tonal steps, not elevation.
- Core facts: `--primary: #18181b`, radius `0.75rem` (12px), spacing `0.25rem` (4px),
  fonts `Geist` / `DM Serif Display` / `Geist Mono`, border `#e4e4e7` in light mode.
- The palette is grayscale; charts reuse the same brand ramp. Keep state colors
  (success/error) restrained and only where feedback needs them.
- Copy is short and operational ("Overview", "Revenue", "Active Users", "Settings");
  avoid sentence-length microcopy.

## Components

| Slug | Key insight |
|---|---|
| `button` | Dense, calm actions with high-contrast fills and no decorative shadow. |
| `card` | Framed content blocks that rely on border contrast rather than depth. |
| `table` | Quietly structured data views with subtle dividers and restrained state color. |
| `chart` | The main chromatic release point, drawn from the same brand ramp. |
| `navigation` | Editorial and quiet, using spacing and weight shifts over bright fills. |
| `sidebar` | A first-class tonal pattern, not just a bordered container on the side. |

## Files

- `colors_and_type.css` — the single token source (primitives, semantic roles,
  aliases, type, radius, spacing, shadows).
- `components/index.json` and `components/*.json` — variants plus a one-line
  `keyInsight` per component.
- `preview/component-*.html` — self-contained visual truth for each component;
  open in a browser to inspect the exact anatomy.
- `SKILL.md` — quick map and design rules.
- `metadata.json`, `library-consumption.json` — machine-readable hints.

This trimmed copy intentionally omits `components.css`, `css.json`, `ui_kits/`, and
`assets/` to keep agent reading cost low. Build layouts from the tokens and previews;
use the host's own icon set instead of a bundled asset pack.
