# spec.json format

`make --spec spec.json` accepts one JSON object:

```json
{
  "figure":  { ...figure-level options... },
  "charts":  [ { ...chart block... }, ... ],
  "diagram": { ...only when no charts... },
  "output":  {"stem": "figure", "formats": ["svg", "png", "pdf"]}
}
```

## figure

| key | default | meaning |
|---|---|---|
| `title` | none | figure title centred above the grid |
| `width_mm` | natural size of the grid | print width; PNG/PDF are scaled to it |
| `size_preset` | none | named print width: `single-column` 90, `onehalf-column` 125, `double-column` 180, `slide` 240, `poster` 320 mm; `width_mm` wins when both are set; an unknown name warns `SIZE_PRESET_UNKNOWN` and keeps the pixel-derived width |
| `dpi` | 300 | PNG resolution |
| `columns` | 1 (single chart) / 2 (multi) | grid columns; rows follow |
| `last_row` | `left` | layout of a partially filled last row: `left` keeps the uniform grid (a leftover panel sits in the first column), `span` stretches a lone leftover panel to the full grid width, `centre` centres the leftover panels and keeps a lone panel at its natural width |
| `background` | `#ffffff` | `transparent` removes the white root rect and gives PNGs a true alpha channel (PDF pages then keep no white fill); export facts record `background` and `color_space` |
| `panel_size` | `[340, 270]` px @96/in | per-panel box, e.g. `"360x260"` |
| `style` | `default` | `default` / `compact` / `presentation` / any `styles/<name>.json` template (`thesis-print`, `slides-wide`, ...; see `styles/README.md`) |
| `style_overrides` | {} | any style key overrides the preset |
| `lang` | `en` | informational (CJK handling keys off the text itself) |

## chart block

| key | meaning |
|---|---|
| `id` | panel id; letter A, B, C… follows order |
| `type` | `bar`, `line`, `scatter`, `heat`, `box` |
| `data` | table anchor or name, e.g. `D:viability` or `viability` |
| `x` | x column (numeric → linear axis; otherwise categorical) |
| `y` | value column. Long format: one value column. Wide format: comma list, or use `wide_y` |
| `series` | long format: column whose values name the series |
| `wide_y` | wide format: comma-separated value columns (alias of `y` list) |
| `y_label` | heat: name for the y axis, which carries the series names (e.g. `Genotype`); without it the axis stays unlabelled instead of claiming a value name. The colour-bar title stays the value column (long format) or `value` plus its unit (wide format) |
| `error` | a column header holding precomputed errors (e.g. `SD`), or keyword `sd`/`sem`/`ci95`/`range` computed from replicates |
| `error_kind` | optional explicit kind; header keywords (`SD`, `SEM`, `mean±SD`) win only when no column matches |
| `low`/`high` | columns with reported lower/upper endpoints (e.g. 95% CI bounds), given together; the error bar spans them directly and overrides `error`, and the y-range covers the endpoints |
| `sample` | column grouping replicates into samples; with `agg: mean` the plotted value is the mean of sample means and the error combines across samples |
| `agg` | `mean` required when a category has duplicate rows |
| `n` | declared sample size (replicates per category); every drawn mark carries its sample size in the `datamap.csv` `n` column and `sample_size_consistency` verifies the declaration against them — a mismatch warns naming the chart |
| `sig` | column with significance text (`**`, `ns`, `A-B` for brackets between two categories) |
| `values` | `true` → value labels above marks (clear of error bars) |
| `order` | explicit category order (list) |
| `column_order` | heat: listed series move to the front of the row axis; other charts: same as `order` |
| `ack` | free text: records a deliberate deviation (e.g. skipped log axis) as an ACKNOWLEDGED warn in verify, so the choice is auditable |
| `log` | `true` → log y axis (not allowed with bars); rows with y ≤ 0 are skipped with a `LOG_DOMAIN` warn and a `drawn=false` datamap row; an explicit `ymin ≤ 0` rejects the panel |
| `ymin`/`ymax` | explicit limits; if they clip data, `AXIS_CLIPS_DATA` is raised |
| `unit` | must match the header unit or `UNIT_MISMATCH` |
| `missing_codes` | source-reported missing codes (e.g. `ND`, `n.m.`): cells equal to a code are "not measured" — the mark is not drawn and the reason names the code |
| `missing_source` | `T:` anchor of the sentence defining the code, e.g. `T:methods.txt#p1:"ND means not measured"`; cited in the `datamap.csv` reason |
| `title` | panel title above the plot; long titles wrap onto ≤3 lines and reserve their height |
| `cmap_center` (heat, via style_overrides) | diverging centre for the colour scale |

Missing tokens (`NA`, `n/a`, `NaN`, `None`, `ND`, …) in y cells produce an
undrawn mark that is still reported in `datamap.csv`. When the source defines
its own codes, declare them with `missing_codes` and cite the defining
sentence with `missing_source`; the reason then names the code instead of
calling it an empty cell. A line chart leaves a gap at each missing
observation; the remaining segments reconnect only to cells that actually
hold values, and the missing row stays in `datamap.csv` with `drawn=false`.

Crowded category labels wrap onto at most three lines; they rotate −40° only
when wrapping cannot fit them. Long legend names wrap in right and bottom
legends while the `data-series` attribute keeps the full name for matching.

## box charts

`type: box` draws Tukey box-and-whisker plots from the group's raw values:
the box spans q1..q3 (linear-interpolation quartiles), the line inside is the
median, whiskers reach the most extreme value within 1.5xIQR of the box, and
values beyond that are drawn as open circles. Every box is a `computed` mark:
the `datamap.csv` note carries q1/median/q3/whiskers and the outlier count,
outliers get their own datamap rows anchored to their source cells, and
verification re-derives q1/median/q3/whiskers from the cited source rows and
inverts the box geometry through the axis scale. A box chart with a single
replicate per group is allowed (q1 = median = q3 = that value).

## diagram block

```json
{"diagram": {
  "title": "...", "width_mm": 160,
  "nodes": [{"id": "n1", "label": "kinase", "row": 0, "col": 0,
             "shape": "box|ellipse|diamond", "src": "T:note.txt#p1",
             "quote": "optional exact sentence"}],
  "edges": [{"from": "n1", "to": "n2", "kind": "phosphorylates",
             "label": "optional label", "arrow": true,
             "src": "T:note.txt#p1"}],
  "groups": [{"label": "cytoplasm", "members": ["n1", "n2"]}]
}}
```

Each node `src` should be a `T:` text anchor whose page contains the label
(whitespace/case-insensitive). A label that cannot be grounded is still
drawn, but flagged (`DIAGRAM_LABEL_UNGROUNDED` warn, `data-ungrounded` in
the SVG, no `data-src` claim). A node that is the author's own wording (not
a quote) should say `"generic": true` and is drawn with a warning.

Edges carry a `kind` from the relation vocabulary — `activates`, `inhibits`,
`binds`, `phosphorylates`, `transports`, `flows`, `indirect` — and should
cite the source they come from with `src` (or say `"generic": true`). The
kind's relation word should occur on the cited page; when it does not, the
edge is still drawn with its declared kind but flagged
(`DIAGRAM_RELATION_MISMATCH`) and marked ungrounded, and unknown kinds are
drawn as plain connectors with a warning. The glyph follows the kind:
arrowheads for `activates`/`phosphorylates`/`transports`/`flows`, a blunt
T-bar for `inhibits`, end ticks for `binds`, a dashed line for `indirect`;
a `P` badge marks `phosphorylates`. Edge labels should occur in the cited
page too; when one does not, it is drawn with a warning. Group labels accept
an optional `src` for the same grounding.

### graph fast DSL

For diagrams written quickly, `"graph": [ ...one statement per line... ]`
builds the same nodes/edges/groups, and can be combined with explicit
`nodes`/`edges`/`groups` (explicit entries win on duplicate ids):

```
node k | kinase | @T:note.txt#p1 | 0,0
node r | receptor | @T:note.txt#p1 | 0,1
k -P-> r @T:note.txt#p1
k -| r
group cytoplasm: k, r
```

Node line: `node NAME | LABEL [| @ANCHOR] [| ROW,COL]`. Relation line:
`NAME OP NAME [@ANCHOR]` with OP one of `->` activates, `-|` inhibits,
`--` binds, `-P->` phosphorylates, `~>` transports, `=>` flows, `..>`
indirect, `-[kind]->` any kind. Group line: `group LABEL : A, B`.

Nodes that appear only in relation lines are created automatically and laid
out three per row below any explicitly positioned nodes; an anchor on a
relation line becomes the `src` of both endpoints while a node's label is
still its bare id, so the cited sentence grounds label and kind at once.
Without an anchor the edge is drawn and flagged ungrounded (same rules as
the JSON spec). Unparsable lines raise `DIAGRAM_GRAPH_LINE` and are skipped;
the rest of the graph still builds. `sciplot.py rels [word]` lists candidate
relation sentences with the relation kinds each supports and their
ready-to-use `T:` anchors.

## output

`stem` names `<stem>.svg/.png/.pdf/.tiff`; `formats` selects a subset of
`svg`, `png`, `pdf`, `tiff` (verification still runs; missing exports are
reported in `export_facts`). Every `make` also writes `<stem>.source.json`
(the spec + status that produced the artifacts), appends to
`change_log.md` (spec hash, status, mark diff vs the previous build) and
snapshots spec + element index into the work directory, which `versions`,
`diff` and `rollback --to vNNN` read back.

## Print widths and journal-ish presets

`figure.width_mm` sets the physical width; PNG and PDF are scaled to it while
the SVG stays vector-editable. Common targets:

| target | width_mm | style |
|---|---|---|
| single-column journal figure | 85–95 | `default` |
| 1.5-column | 110–140 | `default` |
| double-column / full width | 170–190 | `presentation` |
| slide / poster | 240+ | `presentation` |

`compact` shrinks type for dense multi-panel grids; `presentation` enlarges
type and line weights for slides. Font floor is `min_font_pt = 6.0`: a label
that would need smaller type is a signal to split panels or shorten labels,
and the layout reports it rather than shrinking text below the floor.

The table's targets are also named presets: `figure.size_preset` accepts
`single-column` (90 mm), `onehalf-column` (125 mm), `double-column`
(180 mm), `slide` (240 mm) and `poster` (320 mm); `width_mm` wins when both
are given. Reusable style templates live in `styles/<name>.json` (bundled:
`thesis-print`, `slides-wide`); `styles/README.md` documents every key and
gives the recipe for encoding a journal's or a team's conventions, and
`sciplot.py presets` lists the available names.
