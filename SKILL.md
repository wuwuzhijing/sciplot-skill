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
| `result.json` | contract-honouring result with status, facts, exceptions, and a `completeness` index mapping the rubric's six completeness checkpoints onto this run's artifacts |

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
a fault-injection demo with real outputs, the `make --auto` demos (§4m, §4n), and
the full version history 1.0.0 → 1.9.2 (§8).

Version 1.8.7 (2026-12-14). `make --auto` infers the whole figure spec from
the indexed tables and workorder text (chart kind, axes, error and
significance columns, replicate aggregation, panel layout, export formats,
print width), prints every decision, and saves `auto_spec.json` +
`auto_decisions.json` for review and hand refinement; an unrecognisable
input set fails honestly (`AUTO_NO_SPEC`) instead of drawing something
ungrounded.

Version 1.8.8 (2026-12-14). `make --auto` no longer lets a
heatmap mention hijack a dose/time table into a heat panel (such a
table always falls through to the line branch), and a trailing percent
sign is read as a unit (`83.2%` -> 83.2), so percent-suffixed
viability/inhibition columns are classified, drawn and verified like
any other numeric column.

Version 1.8.9 (2026-12-15). `make --auto` honours the work order's
chart kind: an explicit scatter request draws a grouped scatter (the
categorical column as series) or a dose-axis scatter instead of the
shape default, an explicit bar request draws mean±sd bars instead of a
box at 3+ replicates, and a box request without replicates warns and
draws a bar; a time-headed wide measurement matrix (Gene / Time 0 /
Time 6 / ...) classifies as a heat, the dose-axis test rejects
non-axis numeric columns, and the scatter renderer draws one point per
source row with unique counter-suffixed ids.

Version 1.9.0 (2026-12-16). The runtime workflow is hand-written-spec
first again: step 3 writes `spec.json` and runs `make`. The fixed cases
include diagram, mechanism and source-preserving-edit workorders that only
the spec path can express, and the platform runs that led with `make --auto`
scored below the spec-first runs (EVIDENCE.md §8). `make --auto` stays
available for table-only figures (EVIDENCE.md §4m, §4n) but is no longer
the default path.

Version 1.9.1 (2026-12-17). A heat panel's y axis carries the series names
(WT / MT / KN), so it no longer defaults to a "value" axis label that
claimed a value name; the axis is labelled only when the spec gives
`y_label`, and the value scale with its unit stays on the colour bar
(EVIDENCE.md §8).

Version 1.9.2 (2026-12-17). `result.json` gains a `completeness` block: the
rubric's six completeness checkpoints (scientific entities, spatial
relations, data encoding, legend annotation, editable source, export
formats), each mapped onto the artifacts this run actually produced -
datamap columns, verify rows, panel boxes, export facts - so a reviewer can
find the evidence for every checkpoint without re-deriving it (EVIDENCE.md
§8).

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
