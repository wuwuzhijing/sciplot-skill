# Style templates (`styles/`)

Reusable style configurations for `sciplot`, so a journal/team look is
encoded once instead of re-typed per figure (challenge direction 2:
可复用的样式配置而非一次性手工调整).

## How they work

- A template is a JSON object mapping style keys to values:
  `styles/<name>.json` is selected with `"style": "<name>"` in the figure
  block of `spec.json` (e.g. `"style": "thesis-print"`).
- Resolution order: built-in presets (`default`, `compact`, `presentation`)
  < template file of the same name < `figure.style_overrides` in the spec.
- Keys are exactly the ones printed by `sciplot.py presets`:
  `tick_pt`, `axislab_pt`, `letter_pt`, `title_pt`, `legend_pt`, `sig_pt`,
  `valuelab_pt`, `cbar_pt`, `axis_lw`, `tick_lw`, `mark_lw`, `err_lw`,
  `grid`, `grid_lw`, `palette`, `cmap`, `cmap_center`, `min_font_pt`,
  `marker`, `bar_max_w`.
- Keys starting with `_` are comments and are ignored. Any other unknown
  key raises a `STYLE_UNKNOWN_KEY` warning and is ignored, so a typo can
  never pass silently.
- An unknown style name warns (`STYLE_UNKNOWN`) and falls back to the
  default style; nothing fails the build over styling.
- `palette` is a list of hex colours assigned to series in order;
  `cmap` selects the heat colormap (`viridis`, `coolwarm`, `gray`).

## Bundled templates

| name | look | use for |
|---|---|---|
| `thesis-print` | compact type, light grid, Okabe-Ito colour-blind-safe palette | thesis/report/journal-style print figures |
| `slides-wide` | large type, heavy strokes, no grid | slides and posters (pair with `size_preset: slide/poster`) |

The values are honest starting points, not official journal specifications.
No journal publishes its figure rules as a machine-readable file, and this
bundle does not imitate one.

## Encoding a journal or team template (recipe)

1. Collect the target's figure guidance: font sizes (pt), line weights,
   palette (hex or colour names), panel margins, legend placement, minimum
   readable font size.
2. Copy `thesis-print.json` to `styles/<journal-or-team>.json` and set the
   values. Keep `_comment` to record where each number came from (URL or
   page of the author guidelines) — provenance is part of the rubric.
3. Test on one real figure: `make --spec spec.json` with
   `"style": "<journal-or-team>"`, then check `fonts_and_contrast` and
   `layout_text_fit` in `verify.json`.
4. For print width use `figure.size_preset` (`single-column` 90 mm,
   `onehalf-column` 125 mm, `double-column` 180 mm, `slide` 240 mm,
   `poster` 320 mm) or an explicit `width_mm`; the template file itself
   never changes the canvas size.

Templates are plain text and version with the bundle, so a lab can ship its
look as part of its submission or reuse it across projects.
