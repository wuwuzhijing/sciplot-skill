# sciplot

A Codex/Claude-style skill that turns case materials (data tables, PDF pages,
notes) into **verified, editable scientific figures**: layered SVG source,
300 dpi PNG preview, vector PDF, a per-mark datamap, a human-readable source
map, a read-back verification report, and a contract-honouring `result.json`.

The design goal is source binding: every mark in the figure carries the source
cell or quoted sentence it was drawn from, and the verification step re-parses
the shipped SVG and inverts its geometry back to numbers, so a figure that
disagrees with its source fails loudly instead of shipping. Diagram relations
are typed (activates/inhibits/binds/phosphorylates/transports/flows) and each
edge must cite the sentence it comes from; charts can use reported low/high
interval endpoints as well as computed error bars.

## 中文摘要

sciplot 把科研材料（数据表、PDF 页、笔记）变成可核验、可编辑的科研图。产物包括分层 SVG 源文件、300 dpi PNG 预览、矢量 PDF、逐图元数据映射表、人类可读的源映射、读回校验报告，以及符合输出契约的 `result.json`。

核心设计是源数据绑定。图上每个图元都携带它来自哪个源单元格或哪句引文。校验步骤会重新解析交付的 SVG，把几何反推回数值。图与源数据对不上时会大声失败，而不是蒙混交付。示意图的关系是有类型的（activates / inhibits / binds / phosphorylates / transports / flows），每条边都必须引用它来自哪句话。

与通用绘图库（matplotlib）在同一份数据上的公平对照见 `EVIDENCE.md` §4j。完整能力清单、运行记录、评分点映射与诚实限制都在 `EVIDENCE.md`。

## Layout

```
SKILL.md                  invocation contract for the agent
scripts/sciplot.py        CLI entry (inspect/tables/read/build/make/prepare/draft/probe/cites/rels/presets/versions/status/diff/rollback/inventory/edit/verify/selftest)
scripts/layout.py         chart engine (bar/line/scatter/box/heat, errors, sig marks, panels)
scripts/scene.py          layered scene model + SVG writer (data-src/data-value on every mark)
scripts/render.py         PNG (PIL), vector PDF (pymupdf) and TIFF exports
scripts/dataio.py         table/text indexing + anchor resolution (D:... / T:...)
scripts/auto.py         make --auto spec inference (chart kind, axes, error/sig columns, replicates, layout)
scripts/verify.py         read-back verification of the shipped SVG
scripts/report.py         datamap / source_map / issues / result.json writers
scripts/svgedit.py        source-preserving SVG edits (invented numbers refused)
scripts/diagram.py        grounded schematic / mechanism / flow diagrams
scripts/fonts.py          font discovery incl. CJK, text measurement, wrapping
scripts/versions.py       build snapshots + element-level diff (versions/diff/rollback)
references/               spec format, check meanings, editing rules
styles/                   reusable style templates (thesis-print, slides-wide) + encoding recipe
examples/                 EXAMPLE bundle with fictional data (not a case answer); examples/multi is a gold-standard multi-panel run
EVIDENCE.md               reproducible run records, fault-injection demo, rubric mapping
```

## Quickstart

```bash
python3 scripts/sciplot.py probe                 # environment check
python3 scripts/sciplot.py inspect               # case contract + materials
python3 scripts/sciplot.py make --auto               # infer the spec from the sources, print every decision
python3 scripts/sciplot.py make --spec examples/spec.json
python3 scripts/sciplot.py verify                   # re-check the shipped SVG (reads verify_metas.json from the last make)
python3 scripts/sciplot.py prepare               # inspect + flagged draft figure in one shot
python3 scripts/sciplot.py draft                 # flagged fallback figure
python3 scripts/sciplot.py rels                  # candidate relation sentences for diagram edges
python3 scripts/sciplot.py versions              # build snapshots (every make/draft)
python3 scripts/sciplot.py status                # elapsed budget + latest build
python3 scripts/sciplot.py diff                  # element ids added/removed/changed between builds
python3 scripts/sciplot.py rollback --to v002    # rebuild from a saved spec
python3 scripts/sciplot.py inventory --svg fig.svg  # list elements of an SVG to edit
```

with `SCI_INPUT` / `SCI_WORK` / `SCI_OUT` pointing at the case materials,
scratch dir and artifact dir (defaults `/input`, `/app/work/sciplot`,
`/app/output`).

## Dependencies

Python ≥ 3.8 with Pillow (PNG) and pymupdf (PDF); openpyxl only for `.xlsx`
inputs. No network access needed. Font discovery falls back to matplotlib's
bundled DejaVu family when the system has no fonts. CJK annotation degrades
gracefully: every CJK font candidate passes a glyph-coverage check (Latin-only
lookalikes are never accepted), the SVG ships a cross-platform CJK font stack,
and PDF/PNG/TIFF render Chinese text through pymupdf's built-in Droid Sans
Fallback when no system CJK font exists — export facts carry `cjk_source`
(system / pymupdf_builtin / none) and `fonts_and_contrast` reports which chain
supplied the glyphs.

## External sources

- Colour palette: Paul Tol "bright" qualitative palette (values copied into
  `layout.PALETTE`; see https://personal.tol.dev/d3-color-scale/ bright scheme).
- Heat colour maps: viridis / coolwarm / gray implementations in
  `layout.colormap`, following the matplotlib colormap definitions.
- Verification ideas (read-back of exported artifacts, layered SVG with
  source anchors) follow the public reference skill EXIST-D/SH-sci-chart-ledger;
  all code here is independently written.
