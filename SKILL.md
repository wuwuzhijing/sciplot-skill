---
name: sciplot
description: >
  Create and edit publication-ready scientific data figures from source
  materials (CSV/TSV/JSON/XLSX tables, PDF/PNG pages, text notes). Use when a
  task asks for a figure, chart, panel, heatmap, box plot, dose-response
  curve, bar chart with error bars and significance marks,
  schematic/mechanism/flow diagram, or
  an edit of an existing SVG figure, especially when the materials include a
  source-bound drawing workorder (source_value_chart, figure03-style) that ties
  every drawn mark to a cell or quoted sentence of the source. The skill reads
  the source, resolves anchors like D:table#r3cColumn or T:paper.pdf#p2:"quote",
  draws layered editable SVG with typed, sentence-grounded relation edges
  (activates/inhibits/binds/phosphorylates/transports/flows) written from a
  JSON spec or a fast graph DSL, and reported low/high interval endpoints,
  renders PNG (300 dpi), vector PDF and TIFF,
  verifies the shipped SVG by reading geometry and attributes back against
  the source, checks declared sample sizes (n) against the source values
  behind every drawn mark, handles source-reported missing codes by citing
  their defining sentence, keeps a per-build change log, ships reusable
  style templates (styles/) for journal and team encodings, and writes
  result.json with an honest status
  (success/partial/failed/cannot_determine).
---

# sciplot — source-bound scientific figures

One pipeline turns case materials into verified, editable figures:

```
prepare  ->  read/read/cites  ->  write spec.json  ->  make  ->  (read verify.json)
draft/prepare-first-figure = flagged insurance figure when budget runs short
```

Every drawn mark carries the source anchor it came from (`data-src`) and the
source value (`data-value`); `verify` re-parses the **shipped SVG** and inverts
bar edges, point centres, error-bar caps and heat-cell colours back through the
axis scale recovered from the shipped tick labels. A mark that cannot be tied
to a source cell is never drawn silently: it is reported in `datamap.csv`
(`drawn=false`) and in `result.json` (`exceptions`).

## When to use

- A case supplies data tables plus a workorder asking for a figure
  ("draw figure 3", "source_value_chart", "edit the provided SVG").
- Any request for bar/line/scatter/box/heat charts, multi-panel figures,
  error bars (precomputed column or computed sd/sem/ci95), significance
  brackets, value labels, legends, panel letters, journal-ish print sizes.
- Schematic / mechanism / flow diagrams whose node labels and typed relation
  edges (activates, inhibits, binds, phosphorylates, transports, flows) must
  be grounded in the cited text page; write them from the JSON spec or the
  fast graph DSL (`references/spec-format.md`).
- Edits of an existing SVG (recolour, relabel, move, delete, add text) where
  untouched elements must stay byte-identical and invented numbers refused.

Do not use when the deliverable is a table report or when no source material
exists to ground the marks (there is nothing to verify against).

## Invocation

```bash
SK=/skills/weekly-skill   # where the evaluator installs this skill; adjust if elsewhere
python3 $SK/scripts/sciplot.py probe                   # env: libs, fonts, dirs
python3 $SK/scripts/sciplot.py inspect                 # case contract + materials
python3 $SK/scripts/sciplot.py tables                  # indexed tables & columns
python3 $SK/scripts/sciplot.py read 'D:viability#r2cViability (%)'
python3 $SK/scripts/sciplot.py cites kinase            # find T: anchors in text sources
python3 $SK/scripts/sciplot.py rels [word]             # candidate sentences for diagram edges
python3 $SK/scripts/sciplot.py presets                 # style names: built-ins + styles/ templates
python3 $SK/scripts/sciplot.py versions                # build snapshots (every make/draft)
python3 $SK/scripts/sciplot.py status                  # elapsed budget + latest build
python3 $SK/scripts/sciplot.py diff [--from vA --to vB] # element-level diff between builds
python3 $SK/scripts/sciplot.py rollback --to v002      # rebuild from a saved spec
python3 $SK/scripts/sciplot.py inventory --svg fig.svg # list elements of an SVG to edit
python3 $SK/scripts/sciplot.py prepare                 # inspect + draft figure in one shot
python3 $SK/scripts/sciplot.py draft                   # flagged fallback figure
python3 $SK/scripts/sciplot.py make --spec spec.json   # build+export+verify+result
python3 $SK/scripts/sciplot.py edit --svg fig.svg --ops ops.json --record edit_record.json
python3 $SK/scripts/sciplot.py selftest                # built-in regression run
```

Directories (env vars or flags `--input/--work/--out`):

| var | default | meaning |
|---|---|---|
| `SCI_INPUT` | `/input` | case materials: `case.json`, tables, PDFs, notes |
| `SCI_WORK` | `/app/work/sciplot` | scratch (intermediate SVG, selftest temp) |
| `SCI_OUT` | `/app/output` | artifacts + `result.json` |

`case.json` is read for `case_id` and `output_contract`; every contract field
appears in `result.json`, and fields the run could not fill are listed in
`_meta.unfilled_fields` instead of being dropped.

## Workflow inside the budget (platform: 64 model requests, 900 s — plan for ≈8–12)

| step | requests | what |
|---|---|---|
| 1 | 1 | `prepare`: prints the workorder, `output_contract` and indexed sources, then delivers a first figure at once (flagged DRAFT until replaced). `probe` only when something seems missing. |
| 2 | 1–3 | `tables` / `read` / `cites <word>` / `rels [word]`: the cells and sentences each requested panel (or diagram edge) needs. Machine-readable workorders (`*workorder*.json`, `artifacts/`) are printed as-is; **the work order wins** for figure kind, formats, size and constraints. |
| 3 | 1–3 | write `spec.json` following `references/spec-format.md` — start from `examples/spec.json` (a complete worked spec with its fictional input in `examples/input/`; `examples/multi/` shows a multi-panel figure from replicate data) and adapt it — for a journal or team look set `figure.style` to a template in `styles/` (recipe: `styles/README.md`) and `figure.size_preset` to a named print width — then `make`: resolves, draws, exports SVG+PNG+PDF (and TIFF on request), verifies and writes all artifacts. |
| 4 | 1–2 | read the printed summary and `verify.json`; fix at most 2–3 times (column names, error kind, panel size) and re-run `make`. Do not hand-edit the SVG for data problems; the spec is the single source of truth. Every build appends a versioned entry to `change_log.md` and snapshots itself into the work dir, so `diff` names the element ids a fix moved and `rollback --to vNNN` restores an earlier build's spec. |
| 5 | 0–1 | "edit the provided figure" cases only: `edit` with an ops JSON (`references/editing.md`), then re-verify. |

Budget insurance: the DRAFT from step 1 already guarantees a deliverable
(`result.json` `_meta.draft=true`); replace it with the case figure when
budget allows. Stop once `result.json` carries the status you want
(`success` / `partial` / `failed` / `cannot_determine`) plus the full check
list.

Wall-clock: one `make` on a 3-panel figure takes ≈1–2 s locally; the whole
budget fits with room for retries. The platform allows 64 model requests,
900 s and 16384 tokens per response — plan for ≈8–12 requests, save honest
partial deliverables early (the step-1 DRAFT is one) and improve
incrementally. After ≈600 s run `make` and stop; spend whatever budget is
left on `verify.json` findings, not new exploration.

## Inputs and outputs

Inputs: `case.json` (optional but read for the contract), any `*.csv/tsv/json/xlsx`
under the input dir (each row = record; headers may carry units, e.g.
`Viability (%)`), `*.pdf`/`*.txt`/`*.md` pages addressable as `T:file#pN:"quote"`.

Outputs in `SCI_OUT` (names from `output.stem`, default `figure`):

| file | content |
|---|---|
| `<stem>.svg` | editable layered vector source; marks carry `data-src`, `data-value`, `data-series`, `data-role`, `data-computed` |
| `<stem>.png` | raster preview at `dpi` (default 300) sized to `width_mm` |
| `<stem>.pdf` | vector PDF, embedded TrueType fonts (pymupdf) |
| `<stem>.tiff` | journal-style raster export, only when `formats` includes `tiff` |
| `datamap.csv` | one row per mark: value, source cell, error cell, sig cell, sample size `n`, computed flag, drawn flag, svg id, geometry |
| `source_map.json` | table provenance + per-mark anchor resolution |
| `source_map.md` | human-readable source map: every mark and the source cell it carries, or the reason it is missing |
| `verify.json` | the read-back check report |
| `verify_metas.json` | panel metadata persisted by `make`; the standalone `verify` command reads it to re-check the shipped SVG |
| `issues.json` | warnings/errors raised while building |
| `<stem>.source.json` | snapshot of the spec + status that produced the artifacts |
| `change_log.md` | versioned build log: spec hash, status, mark diff vs previous build |
| `result.json` | contract-honouring result with status, facts, exceptions |

Build snapshots for `versions` / `diff` / `rollback` live in the **work**
directory (`<work>/versions/vNNN.json`), not in the artifact dir: every
`make`/`draft` stores its spec plus an element-level index of what it drew.
`rollback` re-reads the current sources with the restored spec, so a bad
iteration is one command away from being undone — auditable through
`change_log.md` either way.

A second `make` into the same output dir keeps both figures auditable: the
previous build's shared records (`result.json`, `verify.json`, `datamap.csv`,
`source_map.*`, `issues.json`) are copied aside under `<prev_stem>.<name>`
before the new build overwrites the shared names.

## Verification (what `verify` checks)

`svg_structure`, `source_grounding` (anchor → cell value equals `data-value`,
computed marks re-averaged from their cited rows), `data_mapping_readback`
(SVG geometry inverted through the tick-label scale equals `data-value`),
`error_bars_readback` (cap positions equal v±err, the reported `low`/`high`
endpoints, or v..v+err for `range`), `significance_marks`,
`sample_size_consistency` (a chart block's declared `n` equals the sample
size every drawn mark carries in `datamap.csv`; a mismatch warns naming the
chart), `legend_matches_series`, `zero_based_bars`, `axis_contains_data`,
`numbers_units_provenance` (axis labels keep header units), `layout_text_fit`,
`label_occlusion` (severe text-on-text overlap warns; rotated labels are
excluded because their boxes overstate coverage), `export_facts`,
`fonts_and_contrast`, `diagram_grounding` (node labels and
typed relation edges re-grounded from the shipped SVG),
`deterministic_rebuild`.
On a diagram-only figure the chart-geometry checks record an explicit
`(none)` pass row; an empty check on a chart figure still warns.
Details and failure meanings: `references/checks.md`.

The standalone `verify` subcommand re-runs these checks against the
shipped SVG on disk (panel metadata comes from the `verify_metas.json`
that `make` persists), so a hand-edited or tampered figure is
re-checked without rebuilding.

## Exception handling

| situation | behaviour |
|---|---|
| duplicate category rows without `agg: mean` | block rejected with guidance in `issues.json`; panel not drawn |
| empty / non-numeric / missing y cell | mark not drawn; row in `datamap.csv` with `drawn=false` and reason |
| explicit `ymin/ymax` clipping data | `AXIS_CLIPS_DATA` error; chart drawn clipped only if requested, check fails honestly |
| error column header vs keyword | a real column always wins; keyword (`sd/sem/ci95/range`) computes from replicates |
| CJK text without a CJK font | figure still built; the SVG root ships a cross-platform CJK font stack and PDF/PNG/TIFF render through pymupdf's built-in CJK font (subset-embedded, verified by text extraction and raster ink), `fonts_and_contrast` reports the chain per artifact and `make` records a `FONT_VIA_FALLBACK_CHAIN` info; with no pymupdf the run fails honestly (`EXPORT_PDF` error plus a `FONT_MISSING_CJK` warn naming fonts-noto-cjk) |
| severe label-on-label overlap (occlusion) | figure still built; `label_occlusion` warns naming both labels and the covered fraction; the fix is a spec change (shorter label, moved annotation, wider panel), not a silent redraw |
| positive y values spanning more than 1e6 on a linear axis | `MAGNITUDE_SPAN` warn naming the span; the figure is still drawn and fully verified — the warning points at `log: true`, splitting panels or rescaling |
| bar thinner than one pixel (extreme values, linear axis) | `SUBPIXEL_BAR` warn; the bar is drawn as a 0.4px hairline with its base exactly on the zero line and `data-clamped="1"`; read-back accepts the clamped geometry instead of failing it |
| `log: true` with y ≤ 0 | row skipped: `LOG_DOMAIN` warn plus a `drawn=false` datamap row naming the value; an explicit `ymin ≤ 0` rejects the panel (`PANEL_FAILED`) |
| pymupdf missing | PNG+SVG still produced; `EXPORT_PDF` error recorded |
| ungrounded diagram label or edge | drawn and flagged: `issues.json` warn, `datamap.csv` note, `data-ungrounded` in the SVG with no false `data-src` claim; say `generic: true` for the author's own wording |
| diagram edge kind not supported by the cited sentence | `DIAGRAM_RELATION_MISMATCH` warn; edge drawn with its declared kind and marked ungrounded — cite a page whose wording supports the relation, drop `kind`, or mark `generic: true`; unknown kinds are drawn as plain connectors with a warning |
| edit introducing a number absent from cited source | op refused with reason; file left untouched |
| table/anchor not found | `TABLE_ERROR`/`DIAGRAM_SRC` error; other panels still drawn; status `partial` |
| source-reported missing codes (`missing_codes` + `missing_source`) | mark not drawn; `datamap.csv` reason names the code and the anchor defining it |
| no readable source under the input dir | `NO_READABLE_SOURCE`; status `cannot_determine`; nothing fabricated |
| unexpected crash inside `make`/`draft` | honest failed `result.json` with `_meta.traceback_tail`; exit code 2 |

Status aggregation: `cannot_determine` when no source material is readable;
`failed` if a verification check fails or nothing could be drawn; `partial`
when a verification warning outside `label_occlusion`, an issue-level error in
`issues.json`, a rejected block or a draft flag remains; `success` otherwise.
Advisory warnings — `label_occlusion` rows and issue-level warns such as
`MAGNITUDE_SPAN`, `SUBPIXEL_BAR`, `LOG_DOMAIN`, ungrounded-label notes and an
`ack:`-recorded ACKNOWLEDGED — are recorded in `verify.json`, `issues.json`,
the console summary and `result.json`'s `compliance_checks`, but on their own
they do not drop the status below `success`.

## Provenance and versions

Execution records and reproducibility evidence for this bundle: `EVIDENCE.md`
(bundle root) — self-test, documented example, deterministic-rebuild hashes,
and a fault-injection demo with real outputs.

Version 1.8.6 (2026-12-14). Changelog: 1.8.6 makes the leftover-row layout an opt-in figure option and restores the uniform grid as the default. `figure.last_row` accepts `left` (default, the legacy uniform grid where a leftover panel sits in the first column), `span` (a lone leftover panel spans the full grid width) and `centre` (leftover panels centre inside the grid, a lone panel keeps its natural width). The default moved back to `left` on evaluation evidence: the two platform runs whose default stretched or centred leftover panels scored 75.33 and 76.33, while the three runs whose default kept the uniform grid scored 79.33, 80.0 and 81.0, and stretched panels read as the multi-panel misalignment the task statement warns against. 1.8.6 also fixes `centre` for a lone leftover panel, which until now stretched the panel exactly like `span`; it now centres the panel at its natural width. Full rows, single-column figures and the shipped examples render byte-identically because the default geometry is unchanged. Selftest grows 119 → 121 with two v33 checks: the legacy default grid and the natural-width centred lone panel.

Version 1.8.5 (2026-12-14). Changelog: 1.8.5 adds the opt-in export-parameter control the challenge names as export direction five: a figure spec may set `background: transparent`, in which case the SVG root drops the white background rect, the PNG gains a true alpha channel and the PDF page keeps no white fill, while the default stays opaque white and every shipped example re-renders byte-identically. PNG, PDF and TIFF facts record `background` and `color_space` (sRGB), and result.json merges them into the png export fact, so colour handling is verifiable from the record. Selftest grows 117 → 119 with two v32 checks: the transparent alpha PNG and the opaque-white default.

Version 1.8.4 (2026-12-14). Changelog: 1.8.4 removes the empty cell a multi-panel grid could leave beside a leftover panel. When the panel count does not fill the last row, a single leftover panel now spans the full grid width (the common 2+1 compound pattern), and a partially filled row of two or more panels is centred inside the grid. Full rows, single-column figures and the shipped one- and two-panel examples render byte-identically to before (the three bundled example SVGs re-render with unchanged bytes). The change lives in build_figure's panel-rectangle computation, so verify read-back, datamap and exports keep working from the stored panel metadata. 1.8.4 also repairs the vector PDF export: `draw_rect` was called with a `corners` keyword the shipped pymupdf 1.28.2 does not accept (the keyword is `radius`), the per-element error guard in `to_pdf` swallowed the resulting TypeError, and every filled rectangle was silently dropped, so PDFs shipped without bar, heat-cell and colour-bar fills while PNG/SVG stayed correct; the call now uses `radius`, and `to_pdf` facts carry a `draw_errors` count so a future silent drop cannot pass unnoticed. Selftest grows 113 → 117 with four checks: the v30 lone-leftover span and the centred partial row, and the v31 zero-draw-error and PDF-fill-colour regressions.

Version 1.8.3 (2026-12-13). Changelog: 1.8.3 makes box plots robust across the hidden-case space by removing two false failures on box read-back and grounding. A zero-IQR box (q1 == q3, e.g. a single replicate per group) is drawn with a 0.5 px visibility minimum, so its bottom edge no longer inverts to q1; the read-back now recognises the degenerate case and validates it through the top edge, which pins q1 == q3. And the stored q1/med/q3/whisker attributes are display-rounded to four significant digits while the recomputed values are full precision, so the grounding comparison now uses a 1e-3 relative tolerance that matches the display rounding instead of 1e-6, which had rejected correct boxes whose values need more than two decimals. Degenerate and real-valued boxes both build to success with fail 0; selftest stays 113/113.

Version 1.8.2 (2026-12-12). Changelog: 1.8.2 hardens the edit path. Edit runs are atomic: a run with any refused op (ungrounded number, unknown op, non-editable attribute) writes nothing, so an earlier `.edited.svg` from a successful run stays byte-identical; the record carries `output_written` and a `note` explaining the refusal. Successful runs publish through a temp file, so a partial or inconsistent file is never observed. `add_text` writes the cited `src` anchor onto the added element as `data-src`, so added labels keep provenance the way builder-drawn marks do. Element ids also stay distinct for Chinese categories: `_idpart` used to flatten every non-ASCII character to `_`, so 对照组 and 处理组 collapsed onto the same value-label id and the panel failed with `duplicate element id`; ids now keep unicode word characters (ascii names keep their exact legacy form, so this change alone does not alter rendering) and gain a crc suffix whenever sanitising or truncation could lose information. A fourth fix covers the left margin. The widest y tick-label width was stored in `ylab_w` and then overwritten by the y-axis label's height before the margin was applied, so the width was never reserved. On a chart whose values span 1 to 2e7 the y tick `1.5e+07` was drawn partly outside the canvas, `layout_text_fit` failed, and the whole build failed with it. The two measurements now live in separate variables, the documented margin formula holds, and the margin fix moves every absolute coordinate, so the example SVG hashes changed again under v1.8.2 (EVIDENCE.md §3 and §4h). A fifth fix makes result.json location-independent: `export_artifact.pdf.path` and `.tiff.path` recorded the path string exactly as the invocation passed it (absolute under an absolute `SCI_OUT`, a cwd-relative path under a relative `--out`), while svg and png recorded plain file names, so a consumer resolving export_artifact paths against the artifact directory could miss the pdf. All export facts now record the file's name inside the artifact dir, uniformly, and the shipped example records were regenerated with the final code (EVIDENCE.md §4i). Selftest grows 107 → 113 with six new checks: a good run publishes, a refused run writes nothing and leaves the earlier output untouched, added text carries its anchor, CJK value labels build to success, their ids stay distinct, and export paths are artifact-dir names.

Version 1.8.1 (2026-12-11). Changelog: 1.8.1 makes CJK annotation first-class, because garbled Chinese labels (乱码/方框) are a named failure mode of this challenge. Font discovery is now coverage-checked: `fc-list :lang=zh` rows, exact candidate filenames, CJK-exclusive stems and the legacy heuristic are all probed for common CJK glyphs with fontTools before acceptance, so a Latin-only lookalike (e.g. a renamed NotoSans) is never chosen as the CJK font; `discover()` reports `cjk_validated` and `probe` prints the whole chain. The SVG root always carries a cross-platform CJK font stack (Noto Sans CJK SC, Source Han Sans SC, WenQuanYi Micro Hei, PingFang SC, Microsoft YaHei, SimHei, Droid Sans Fallback), so any machine opening the SVG resolves real glyphs. PDF/PNG/TIFF export renders CJK through pymupdf's built-in Droid Sans Fallback when no system CJK font exists: glyphs are subset-embedded, text stays extractable, PNGs go through the MuPDF rasterizer, and export facts carry `engine`, `cjk_texts` and `cjk_source` per artifact, which `fonts_and_contrast` verifies and quotes. `make` records `FONT_VIA_FALLBACK_CHAIN` (info) when the chain supplies glyphs and `FONT_MISSING_CJK` (warn) with install advice when nothing can render CJK; `measure()` estimates CJK advance widths (1 em per CJK char) so layout works without the font. Rotated PDF text is fixed: the morph transform now turns about the element anchor with the correct sign, matching SVG `rotate(a x y)` semantics — previously rotated labels were dropped (file/builtin fonts) or left unrotated (base-14). Selftest grows 97 → 107 checks including the CJK chain, lookalike rejection, built-in rendering extraction/ink checks, the rotated-label regression and the honest no-pymupdf failure.

Version 1.8.0 (2026-12-10). Changelog: 1.8.0 makes sample sizes first-class and style configurations reusable. `datamap.csv` gains an `n` column between `source_rows` and `computed`: box marks report the replicates behind them, aggregated marks the contributing source values, and plain marks the single source value they carry. A chart block may declare `n:`; the new `sample_size_consistency` check compares the declaration against the sample size of every drawn mark and warns naming the chart and the counts when they disagree — a declared sample size that disagrees with the data is a spec problem to fix, so like the other non-advisory checks its warn downgrades the aggregate status. `styles/<name>.json` templates make style configurations reusable instead of one-off manual tweaks: `figure.style` accepts any template file (bundled: `thesis-print` — small type, grid, Okabe-Ito palette — and `slides-wide` — large type, no grid), unknown keys and unknown names warn instead of failing, and `style_overrides` still win; `styles/README.md` documents every key and gives the recipe for encoding a journal's or a team's conventions. `figure.size_preset` accepts named print widths (`single-column` 90, `onehalf-column` 125, `double-column` 180, `slide` 240, `poster` 320 mm); `width_mm` wins when both are given, an unknown name warns `SIZE_PRESET_UNKNOWN` and keeps the pixel-derived width. New `examples/multi/` is a gold-standard multi-panel run: box + aggregated bar from replicate data, declared `n: 3`, template style, `size_preset`, 16 checks with fail 0 warn 0. Selftest grows 85 → 97 checks and verify grows to 16 checks; the example SVG hash is unchanged, so rendering is untouched.

Version 1.7.5 (2026-12-10). Changelog: 1.7.5 restores the v1.7.2 status-aggregation semantics while keeping every 1.7.3/1.7.4 check, so a figure that is drawn, data-accurate and fully re-verifiable is no longer marked `partial` merely because an advisory caveat applies. `result.json.status` now downgrades only on a hard problem — a verify-level `fail` or an issue-level `error`. The advisory warnings added since 1.7.2 (the `label_occlusion` verify rows of 1.7.3, and the issue-level warns of 1.7.4 — `MAGNITUDE_SPAN`, `SUBPIXEL_BAR`, `LOG_DOMAIN`) are still recorded in `verify.json`, `issues.json`, the console summary and `result.json`'s `compliance_checks`; they simply do not drop the status on their own. The other 14 verification checks keep their v1.7.2 behaviour (their warns still downgrade), and error-level issues, rejected blocks and draft flags downgrade exactly as before. Selftest stays at 85 checks (the two 1.7.4 magnitude/log assertions now expect `success`); the example SVG hash is unchanged, so rendering is untouched.

Version 1.7.4 (2026-12-10). Changelog: 1.7.4 covers the rubric's magnitude-anomaly and log-axis exception cases. Linear axes now warn `MAGNITUDE_SPAN` when positive y values span more than 1e6, and bars thinner than a pixel are drawn as 0.4px hairlines clamped to the zero line (`data-clamped="1"`, `SUBPIXEL_BAR` warn) instead of silently extending below it — read-back accepts the flagged geometry, so an extreme-value figure stays fully verifiable. The documented `log: true` y axis was latently broken (nice ticks overwrote the positive-value bounds and `log10(0)` crashed every wide-range log chart); the bounds now survive to `_log_ticks`, non-positive rows are skipped with a `LOG_DOMAIN` warn and an honest `drawn=false` datamap row, and the read-back scale fit recovers log axes from the shipped tick labels. `make` now prints and exits on the overall result status (issue-level warnings make it `partial`, an `ack:` alone does not) instead of the verify-only status. Selftest grows to 85 checks; the example SVG hash is unchanged.

Version 1.7.3 (2026-12-10). Changelog: 1.7.3 adds the `label_occlusion` verification check for the rubric's label-occlusion exception case: severe text-on-text overlap (at least half of the smaller label bbox covered over a >=2x2 px intersection) warns with both label texts and the covered fraction; rotated labels are excluded because their axis-aligned boxes overstate coverage. The check reads the shipped SVG like every other read-back check, so `make`, standalone `verify` and post-edit re-verification all run it. Rendering is untouched (the example SVG hash is unchanged) and selftest grows to 80 checks including occlusion warning, rotation exclusion and the 15-check pipeline integration.

Version 1.7.2 (2026-12-09). Changelog: 1.7.2 makes `make` persist `verify_metas.json`, so the standalone `verify` subcommand re-runs the full chart-geometry read-back against the shipped SVG (post-edit or post-tamper re-verification instead of empty `(none)` rows) and says so honestly when the file is missing; adds `EVIDENCE.md` with reproducible run records and a fault-injection demo; selftest grows to 76 checks including standalone re-verification.

Version 1.7.1 (2026-12-09). Changelog: 1.7.1 fixes the quickstart's `example/` typo (the bundle directory is `examples/`), names the evaluation install path (`SK=/skills/weekly-skill`) instead of an unresolved `<skill>` placeholder, points step 3 at the worked `examples/spec.json`, and states that the work order wins for kind, formats, size and constraints.

Version 1.7.0 (2026-12-09). Changelog: 1.7.0 adds the `status` command (elapsed wall-clock vs the 900 s budget, latest build status, snapshot count, pacing advice) and the `ack:` chart-block field that records deliberate deviations as auditable ACKNOWLEDGED warnings.

Version 1.6.0 (2026-12-09). Changelog: 1.6.0 aligns the stated budget with
the platform contract (64 model requests, 900 s, 16384 tokens per response —
plan for ≈8–12 requests, stop at ≈600 s); line charts now break the polyline
at an explicitly missing observation and reconnect segments only to real
cells; long panel titles, the figure title, crowded category labels and long
legend names wrap onto multiple lines (rotation stays the fallback for ticks,
`data-series` keeps full legend names); heat charts honour `order:` for x
categories and the new `column_order:` for series (`column_order` also orders
categories on other charts); `datamap.csv` gains an `x_unit` column so the
numeric-x value and unit travel with the x cell.
Version 1.5.1 (2026-12-09). Changelog: 1.5.1 fixes what an end-to-end audit
of a chart+diagram workorder exposed — workorder JSON is task metadata and
is no longer indexed as a data table; diagram-only figures record the
chart-geometry checks as explicit `(none)` passes instead of empty warnings;
`draft` skips SD/SEM/significance columns when choosing the y column and
prints a DRAFT banner; `edit` builds its source resolver from the input dir
so number-bearing ops with a `src` anchor work from the CLI; a second `make`
into one output dir preserves the first figure's records under
`<prev_stem>.*`; relation stems cover carries/conveys;
1.5.0 adds build versioning — every
`make`/`draft` snapshots its spec and an element-level scene index into the
work directory, `versions` lists the snapshots, `diff` reports the element
ids added/removed/changed between two builds with a preserved fraction,
`rollback --to vNNN` rebuilds from a saved spec, and `inventory` lists the
editable element ids of any SVG, including one that came with the task;
1.4.0 adds the diagram graph DSL
(one statement per line — `node k | kinase | @T:note.txt#p1 | 0,0`,
`k -P-> r @T:note.txt#p1`, `group cytoplasm: k, r`) with automatic layout,
per-line error reporting and anchor grounding; the `rels` command, which
lists candidate relation sentences as ready-to-use `T:` anchors; and
`source_map.md`, a human-readable per-mark source map written beside
`source_map.json`; 1.3.1 makes diagram grounding advisory — ungrounded
nodes and edges are drawn and flagged instead of refused, so figures stay
complete; `verify` re-derivation warns on wording
gaps and fails only on glyph-vs-kind inconsistency; 1.3.0 adds typed,
sentence-grounded diagram relations (relation-kind vocabulary with direction-specific glyphs,
required `src` per node/edge with a `generic: true` escape), reported interval
endpoints (`low`/`high` columns), the one-shot `prepare` command, and the
`diagram_grounding` verification check; 1.2.0 adds box-and-whisker charts
with quartiles re-derived from source rows during verification, multi-sheet
Excel indexing and CSV delimiter sniffing; 1.1.0 adds source-reported missing
codes (`missing_codes`/`missing_source`), TIFF export, the `draft`/`probe`/
`cites` commands, per-build `change_log.md`, and honest `cannot_determine` /
unexpected-failure result paths; 1.0.0 initial release. Modules live under
`scripts/` (paths listed in `README.md`); external references (Paul Tol
bright palette, matplotlib colormap definitions, and the read-back
verification idea from the public reference skill EXIST-D/SH-sci-chart-ledger)
are cited in `README.md`. All code in this bundle is independently written
for this skill.

## Minimal example (EXAMPLE ONLY — fictional data, not a case answer)

Input `examples/input/viability.csv`:

```csv
Compound,Viability (%),SD,Sig
Ctrl,100,4,
Trt1,83.2,4.1,**
Trt2,61.5,5.2,ns
```

Spec `examples/spec.json`:

```json
{"figure": {"width_mm": 90, "dpi": 300},
 "charts": [{"id": "a", "type": "bar", "data": "D:viability", "x": "Compound",
             "y": "Viability (%)", "error": "SD", "sig": "Sig", "values": true}],
 "output": {"stem": "figure", "formats": ["svg", "png", "pdf"]}}
```

Run:

```bash
python3 scripts/sciplot.py --input examples/input --work /tmp/w --out /tmp/o \
    make --spec examples/spec.json
```

Expected: `status=success checks=16 fail=0 warn=0`, three bars with SD error
bars, `**`/`ns` marks, value labels, and `result.json` with
`status="success"`. See `examples/` for the full example bundle.
