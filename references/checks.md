# Verification checks

`verify.py` parses the shipped SVG from disk (never the in-memory scene) and
runs these checks. Each row is `pass | warn | fail`; the panel status is the
worst row; `result.json.status` is `failed` / `partial` / `success` — a
verification `fail` or an issue-level `error` drops it, while advisory
warnings (`label_occlusion` rows and issue-level warns) are recorded in
`verify.json` / `issues.json` without dropping the status on their own.

A chart-geometry check with nothing to look at (no chart panels on a
diagram-only figure, no error bars declared, no bar panels) records an
explicit `(none)` pass row instead of an empty warning; on a chart figure an
empty check still means something went wrong and keeps warning.

The standalone `verify` subcommand re-runs the same checks against the
shipped SVG on disk; the panel metadata it needs is the `verify_metas.json`
that `make` persists next to `verify.json`. Without that file the
chart-geometry checks have no panel list and record `(none)` rows, and the
command says so on stderr instead of failing silently.

| check | forward direction | backward direction |
|---|---|---|
| `svg_structure` | — | `<svg>` parses; viewBox + mm size present |
| `source_grounding` | `data-src` anchor resolves; cell value == `data-value`; computed marks re-averaged from cited rows; box marks re-derive q1/median/q3/whiskers from their cited rows | — |
| `data_mapping_readback` | — | bar edges / point centres / line vertices (runs break at missing observations) / heat fills / box quartile edges + median line inverted through the tick-label scale == `data-value` |
| `error_bars_readback` | — | cap y positions invert to v±err, to the reported `low`/`high` endpoints, or to v..v+err for `range` |
| `significance_marks` | sig texts in SVG == sig values in datamap | — |
| `sample_size_consistency` | a chart block's declared `n` equals the sample size every drawn mark carries (`datamap.csv` `n` column: box → replicates per group, aggregated marks → contributing source values, plain marks → 1); a mismatch warns naming the chart and the counts | — |
| `legend_matches_series` | legend labels == drawn series, compared whitespace-insensitively via `data-series` (heat: colour bar instead) | — |
| `zero_based_bars` | — | every bar base sits on the zero line |
| `axis_contains_data` | — | every drawn value inside the axis range |
| `numbers_units_provenance` | axis labels keep the header unit; tick text consistent with tick value | — |
| `layout_text_fit` | — | every text bbox inside the figure |
| `label_occlusion` | — | upright text bboxes pairwise: severe occlusion warns — at least 50% of the smaller bbox covered over a >=2x2 px intersection; rotated labels are excluded because their axis-aligned boxes overstate coverage |
| `export_facts` | SVG/PNG/PDF exist with size, dpi, page and font facts | — |
| `fonts_and_contrast` | CJK presence vs the actual render chain: system CJK font, pymupdf built-in (per-artifact export facts), or the cross-platform SVG stack (warn, never silent) | text contrast ≥ 3:1 on white |
| `diagram_grounding` | node labels occur in their cited page and edge `src` pages support the declared relation kind; wording gaps warn (elements are drawn and flagged at build, never removed) | arrowhead / T-bar / end-tick / P-badge / dash geometry matches the declared kind (the only failing row) |
| `deterministic_rebuild` | rebuild from the same spec is byte-identical to the shipped SVG | — |

## The scale fit

Tick labels are drawn at `yscale(v) + 0.35·font-size` px. `fit_yscale` removes
that constant offset, least-squares fits `y = a·v + b` (linear) or
`y = a·log10(v) + b` (log), and picks the fit with the smaller residual.
Heat panels carry categorical y tick labels (`data-series`, no `data-value`),
so no numeric fit is attempted for them.

## Interpreting failures

- `source_grounding` fail → the spec cites the wrong cell, or the value was
  altered between source and spec. Fix the spec; never edit `data-value`.
- `data_mapping_readback` fail → drawing geometry disagrees with the value
  (scale, rounding, or a mark drawn from the wrong row). Re-run `make`; if it
  persists, report it in `result.json._meta` instead of hiding it. A bar
  thinner than a pixel carries `data-clamped="1"` and passes with a row that
  says so — its 0.4px hairline geometry is deliberately not the data value.
- `label_occlusion` warn → two upright labels really do cover at least 50% of
  the smaller box; the row names both labels and the covered fraction. Fix the
  spec (shorter label, moved annotation, wider panel) and rebuild. The warn is
  an advisory note recorded in `verify.json` and the console: the figure is
  still drawn and fully re-verifiable, and on its own it does not drop
  `result.json.status`.
- `AXIS_CLIPS_DATA`, `CHART_BLOCK_REJECTED`, `TABLE_ERROR` appear in
  `issues.json`; the corresponding panel is absent from the figure and the
  status drops to `partial` (or `failed` when nothing is drawn).
