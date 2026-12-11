# Editing an existing SVG, and diagrams

## Listing what an edit can touch (`sciplot.py inventory`)

`sciplot.py inventory --svg fig.svg` — or with no `--svg`, the single SVG
under the input dir — lists every element that carries an `id`: tag, text,
fill and source anchor. The ops below can only name these ids; an element
without one cannot be addressed by `edit`. For figures this skill drew, the
build snapshots (`versions`, `diff`, `rollback --to vNNN`) instead show
which element ids a change added, removed or moved.

## Source-preserving edits (`sciplot.py edit`)

Ops JSON is a list; each op names an element `id` present in the file:

```json
[
  {"op": "recolor", "id": "fig-bar-1", "fill": "#CC3311"},
  {"op": "set_text", "id": "fig-vl-Trt1None", "text": "83.2",
   "src": "D:viability#r2cViability (%)"},
  {"op": "move", "id": "fig-legend-0", "dx": 6, "dy": -4},
  {"op": "delete", "id": "fig-watermark"},
  {"op": "add_text", "id": "fig-note", "x": 20, "y": 300, "text": "n = 3",
   "src": "D:viability"}
]
```

Rules enforced by `svgedit.py`:

- only the byte span of the touched element is rewritten; the record lists
  `untouched_elements_identical` and any `untouched_elements_changed`
  (the latter fails the run);
- a `set_text`/`add_text` that introduces a number not present in the element
  already, or not found in the cited `src` anchor, is **refused**;
- `add_text` without `src` is refused when its text contains numbers;
  when `src` is given it is written onto the added element as `data-src`,
  so added labels keep their provenance anchor;
- editable attributes: fill, stroke, stroke-width, opacity, font-size,
  geometry attributes; anything else is refused;
- edit runs are atomic: a run with any refused op writes nothing, so an
  earlier `.edited.svg` from a successful run stays byte-identical. The
  record then carries `output_written: false` plus the refusal reasons.

Output goes to `<stem>.edited.svg` in the work directory (the record's
`output` field names the exact path, `output_written` says whether this
run published it). The record (`--record edit_record.json`) contains
per-op before/after snippets.

## Diagrams

See `references/spec-format.md` for the diagram block. Grounding is
bidirectional in the sense that matters here: the label should occur in the
cited page, and a grounded node carries `data-src` so `verify` can
re-resolve it. An ungrounded label is still drawn, but flagged
(`DIAGRAM_LABEL_UNGROUNDED` warn), listed in `datamap.csv` with the reason,
and marked `data-ungrounded` in the SVG without a `data-src` claim.

## After editing

Re-run `sciplot.py verify --spec spec.json` (or `make` again when the figure
came from a spec) to re-check the edited file. A standalone `verify` prints
the fresh report: grounding and the geometry read-back run against the edited
SVG (panel metadata comes from the `verify_metas.json` that `make` persists;
the spec is recovered from `figure.source.json` when `--spec` is not given).
`export_facts` and `deterministic_rebuild` then record "not supplied" warns,
because re-exporting and re-building are `make`'s job and the make-time
`verify.json` stays the full report. `result.json` is rewritten by `edit`
and by `make`, not by a standalone `verify` run. Edits made directly to an
SVG outside the pipeline bypass `data-src` bookkeeping; the edit record is
then the only provenance, which is why invented numbers are refused at the
op level.
