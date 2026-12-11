# EVIDENCE — execution records and reproducibility

This file records real runs of the shipped skill so that the claims in
`SKILL.md` and `README.md` can be checked by re-running the commands below —
no private materials needed. Everything here was executed on 2026-12-10
(Asia/Shanghai) in a Linux container with Python 3.10.12, Pillow 12.3.0,
pymupdf 1.28.2, openpyxl 3.1.5. Every number is copied from the real output
of the command shown. The bundle mirrors the public repository
https://github.com/wuwuzhijing/sciplot-skill.

## 1. Self-test — 97/97

```bash
cd <submission root>
python3 scripts/sciplot.py selftest
```

Real tail of the output:

```
  [ok] v18: make persists verify_metas.json for standalone re-verification
  [ok] v18: standalone verify passes on the shipped figure
  [ok] v18: standalone verify fails loudly on tampered bar geometry
  [ok] v18: re-make restores a fully re-verifiable figure
  [ok] v19: label_occlusion warns on severe text-on-text overlap
  [ok] v19: rotated labels are excluded from occlusion pairing
  [ok] v19: make reports 16 checks, clean on a normal chart
  [ok] v19: standalone verify reports label_occlusion pass
  [ok] v20: extreme linear bars warn and stay fully re-verifiable
  [ok] v20: a normal chart carries no magnitude warnings
  [ok] v20: log axis skips non-positive rows with an honest reason
  [ok] v20: wide-range log line builds and re-verifies (regression)
  [ok] v20: narrow-range log axis gets sub-decade ticks and re-verifies
  [ok] v27: box marks report n = replicates behind them
  [ok] v27: aggregated bars report n = contributing values
  [ok] v27: declared n=3 matches every drawn mark (pass)
  [ok] v27: declared n=5 against actual n=3 warns and names the chart
  [ok] v27: no declared n records an informative pass row
  [ok] v27: size_preset double-column sets the 180 mm print width
  [ok] v27: unknown size_preset warns and keeps the px-derived width
  [ok] v27: explicit width_mm wins over size_preset
  [ok] v27: styles/thesis-print.json template overrides defaults
  [ok] v27: unknown style name warns and falls back to the default
  [ok] v27: style_overrides still win over a template
  [ok] v27: make ships the n column and passes the full check list
selftest: 97/97 passed
```

Runtime ≈ 20–36 s across two recorded runs (the machine was under
load during part of it). The 97 checks cover anchor resolution, every chart type
(bar/line/scatter/box/heat), error kinds (SD/SEM/CI/range/computed),
significance marks, missing-cell and missing-code handling, diagram
grounding and relation kinds, edit refusals, export facts, version
snapshots, budget status, standalone re-verification of shipped SVGs,
label-occlusion detection (severe overlap warning, rotation exclusion, and
the 16-check pipeline integration), the v1.7.4 magnitude/log cases
(extreme-value bars warn and stay re-verifiable, log axes skip
non-positive rows honestly, wide- and narrow-range log lines build), and
the v1.8.0 additions (sample sizes on every mark, declared-n consistency,
`styles/` templates, `size_preset` widths).

## 2. Documented minimal example — runs exactly as written

The minimal example in `SKILL.md`, run fresh (real output below; work/out
directories are scratch paths):

```bash
python3 scripts/sciplot.py --input examples/input \
    --work /tmp/ev/w --out /tmp/ev/o make --spec examples/spec.json
```

```
status=success  checks=16 fail=0 warn=0
[elapsed 0s of 900]
outputs: change_log.md, datamap.csv, figure.pdf, figure.png,
figure.source.json, figure.svg, issues.json, result.json, source_map.json,
source_map.md, verify.json, verify_metas.json
real 0m1.650s
```

The artifact set of a real run ships in `examples/` (fictional data, marked
EXAMPLE — not a case answer): `verify.json` holds all 16 checks with
per-mark rows, `datamap.csv` ties every mark to its source cell, and
`source_map.md` renders the same mapping for humans.

## 3. Deterministic rebuild — byte-identical output

Two independent `make` runs from the same spec produced identical SVGs:

```
8b150ab8ab1eb39ab49ac839bbfd8686f851629a9e701bbd665294ead3a42a93  o1/figure.svg
8b150ab8ab1eb39ab49ac839bbfd8686f851629a9e701bbd665294ead3a42a93  o2/figure.svg
```

The same hash also held across the v1.7.2 and v1.7.3 code changes
(verification and documentation only) and through the v1.8.0 changes
(sample-size reporting, `styles/` templates, `size_preset` widths),
confirming those changes do not alter rendering. Inside every build the `deterministic_rebuild` check
re-builds from the spec and compares bytes with the shipped SVG.

## 4. Fault injection — tampered shipped figures fail or warn loudly

The claim "a figure that disagrees with its source fails loudly instead of
shipping" is demonstrated on a shipped artifact, after the build:

```bash
# clean figure, bare verify (no --spec: recovered from figure.source.json)
python3 scripts/sciplot.py --input examples/input --work /tmp/ev/w \
    --out /tmp/ev/o verify
# -> fail 0; the only warns are export_facts and deterministic_rebuild,
#    which are make-time checks and record "not supplied" outside make

# tamper 1: stretch one bar by 10% (height 146.54 -> 161.19, value kept)
# -> status failed, fail 2:
# [fail] data_mapping_readback | a-bar-1 | bar top at 102.96 but base
#      264.15 != zero line 249.5
# [fail] zero_based_bars       | a-bar-1 | bar base 264.15 != zero 249.5

# tamper 2: change a claimed value (data-value 83.2 -> 99.9, geometry kept)
# -> status failed, fail 2:
# [fail] source_grounding      | a-bar-1 | data-value 99.9 != source 83.2
#      (D:viability#r2cViability (%))
# [fail] data_mapping_readback | a-bar-1 | geometry inverts to 83.1988
#      but data-value is 99.9

# tamper 3 (v1.7.3): inject an annotation over the "83.2" value label —
# same anchor point and font size, longer text, inserted inside the
# layer-labels group right after the label it covers:
python3 - <<'EOF'
p = "/tmp/ev/o/figure.svg"
s = open(p, encoding="utf-8").read()
i = s.index('id="a-vl-Trt1None"')
j = s.index("</text>", i) + len("</text>")
inj = ('\n  <text id="tamper-occ" fill="#111111" data-role="annotation"'
       ' font-size="8.67" x="192.00" y="92.24" text-anchor="middle">'
       'Trt1 vs Ctrl, significant</text>')
open(p, "w", encoding="utf-8").write(s[:j] + inj + s[j:])
EOF
python3 scripts/sciplot.py --input examples/input --work /tmp/ev/w \
    --out /tmp/ev/o verify
# -> status partial, fail 0, warn 3 — the v1.7.3 check fires:
#   [warn] label_occlusion
# Row detail from the same verify() report the CLI summarises:
#   [warn] label_occlusion | a-vl-Trt1None | '83.2' overlaps
#        'Trt1 vs Ctrl, significan': 100% of the smaller bbox is covered
# (the other two warns are export_facts and deterministic_rebuild, exactly
#  as in the clean bare verify above)

# restore by re-running make, verify again -> fail 0
python3 scripts/sciplot.py --input examples/input --work /tmp/ev/w \
    --out /tmp/ev/o make --spec examples/spec.json
# -> status=success  checks=16 fail=0 warn=0
```

A standalone `verify` re-runs grounding and the geometry read-back against
the SVG on disk, using the `verify_metas.json` that `make` persists for
panel metadata; its report goes to stdout (the `verify.json` in the output
directory stays the make-time snapshot). When `verify_metas.json` is
missing, the command says so on stderr instead of quietly recording empty
passes.

## 4b. Magnitude anomalies and log axes (v1.7.4) — real runs

The rubric's 量级异常 case, end to end. A bar chart whose positive values span
16 orders of magnitude (`1e-8`, `1.5`, `1e8`) on a linear axis:

```bash
cd <submission root>
mkdir -p /tmp/magdemo/in && cd /tmp/magdemo
printf 'Compound,Value\nA,1e-8\nB,1.5\nC,1e8\n' > in/mag.csv
cat > spec.json <<'EOF'
{"figure": {"width_mm": 90},
 "charts": [{"id": "x", "type": "bar", "data": "D:mag",
             "x": "Compound", "y": "Value"}],
 "output": {"stem": "figure"}}
EOF
python3 scripts/sciplot.py --input in --work w --out o make --spec spec.json
```

Real output (exit code 0; the figure is built and every check passes):

```
status=success  checks=16 fail=0 warn=0
[elapsed 1s of 900]
  issue warn MAGNITUDE_SPAN chart x: positive y values span 1e+16 (from
       1e-08 to 1e+08): on a linear axis the small end draws as a sub-pixel
       hairline - consider log: true (line/scatter), splitting panels, or
       rescaling
  issue warn SUBPIXEL_BAR chart x: 2 bar(s) are below pixel resolution
       (values 1e-08, 1.5); drawn as 0.4px hairlines clamped to the zero
       line (data-clamped) - consider a log axis (line/scatter), splitting
       panels, or rescaling
```

The two sub-pixel bars are drawn as 0.4px hairlines whose base sits exactly
on the zero line and carry `data-clamped="1"`; the third bar is full height
(unclamped). Real SVG rows from `o/figure.svg`:

```
<rect ... id="x-bar-0" ... data-src="D:mag#r1cValue" data-value="1e-8"
      data-role="bar" data-x="A" data-clamped="1"
      x="56.25" y="249.35" width="64.00" height="0.40"/>
<rect ... id="x-bar-1" ... data-src="D:mag#r2cValue" data-value="1.5"
      data-role="bar" data-x="B" data-clamped="1"
      x="157.75" y="249.35" width="64.00" height="0.40"/>
<rect ... id="x-bar-2" ... data-src="D:mag#r3cValue" data-value="1e8"
      data-role="bar" data-x="C"
      x="259.25" y="29.33" width="64.00" height="220.42"/>
```

Standalone re-verification of the same figure (`verify`, no `--spec`):
`"status": "partial"`, `"fail": 0`, with `[pass] data_mapping_readback` and
`[pass] zero_based_bars` — the read-back accepts the flagged hairline
geometry instead of failing it, and the hairline bases are exactly on the
zero line. (This `partial` is `verify.json`'s own check-level status; the
`make`-time `result.json.status` for the same figure is `success` — §4c.)

Log axis with a non-positive row (`Time,Value` = `1,100 / 2,10 / 3,0 / 4,1`,
chart block `"log": true`):

```
status=success  checks=16 fail=0 warn=0
[elapsed 1s of 900]
  issue warn LOG_DOMAIN chart x row 3: row skipped: a log axis cannot
       represent y=0 (only positive values are drawable)
```

The skipped row stays honest in `datamap.csv` (`drawn=False`, reason in the
note column):

```
x,line,,3.0,0.0,0,,,,,,,,D:logz#r3cValue,D:logz#r3cTime,,,,3,1,False,False,,,log axis cannot represent y=0
```

The other three rows draw and the figure re-verifies with `fail 0`. Before
1.7.4 the documented `log: true` axis crashed every wide-range chart
(`PANEL_FAILED: math domain error` — nice ticks overwrote the positive-value
bounds and `log10(0)` was raised); now a 1→1000 log line builds with
`status=success  checks=16 fail=0`, and a narrow 5.2→8.2 log line gets
sub-decade tick candidates (labels 5 and 10) and also re-verifies with
`fail 0`.

## 4c. Status aggregation (v1.7.5) — advisory warns are recorded, not status-bearing

v1.7.5 restores the v1.7.2 rule: `result.json.status` downgrades only on a
hard problem — a verify-level `fail` (→ `failed`) or an issue-level `error`
(→ `partial`, or `failed` when nothing is drawn). Advisory warnings describe a
figure that is still drawn, data-accurate and fully re-verifiable, so they are
recorded in `verify.json`, `issues.json`, the console summary and
`result.json`'s `compliance_checks`, but do not drop the status on their own:
the `label_occlusion` verify rows (v1.7.3) and the issue-level warns (v1.7.4:
`MAGNITUDE_SPAN` / `SUBPIXEL_BAR` / `LOG_DOMAIN` …). The other 15 checks (including v1.8.0's
`sample_size_consistency`) keep their v1.7.2 behaviour (their warns still
downgrade). A draft is the one
advisory-style case that still downgrades: `_mark_draft` sets a `success`
draft to `partial` with a `DRAFT_FIGURE` exception, because a placeholder is
not the finished figure the case asks for.

Real `result.json` / `issues.json` from the §4b extreme-bar figure, re-run
under v1.8.0 (`make` prints `status=success  checks=16 fail=0 warn=0`):

```bash
python3 -c "import json; print(json.load(open('o/result.json'))['status'])"
python3 -c "import json; print([(i['level'], i['code']) for i in json.load(open('o/issues.json'))])"
```

```
success
[('warn', 'MAGNITUDE_SPAN'), ('warn', 'SUBPIXEL_BAR')]
```

The two warns are still recorded and the figure still re-verifies with
`fail 0`; only the aggregate status moved from v1.7.4's `partial` to
`success`. The standalone `verify` subcommand reports `verify.json`'s own
check-level status, which is why §4b's bare-`verify` line still reads
`partial`: outside `make`, `export_facts` and `deterministic_rebuild` record
"not supplied" warns (§4), independently of the figure's quality.

## 4d. Sample sizes, style templates and export presets (v1.8.0) — real runs

A chart block may declare its sample size with `n:`. Every drawn mark then
carries its sample size in the `datamap.csv` `n` column (a box mark: the
replicates behind it, an aggregated mark: the contributing source values, a
plain mark: 1), and the `sample_size_consistency` check compares the
declaration against what was drawn. A bar chart with three replicates per
group whose spec says `n: 5`:

```bash
cd <submission root>
mkdir -p /tmp/mism/in
cat > /tmp/mism/in/rep.csv <<'EOF'
Treatment,Value (%)
ctrl,98.1
ctrl,101.3
ctrl,99.5
trt,87.2
trt,84.9
trt,86.1
EOF
cat > /tmp/mism/spec.json <<'EOF'
{"figure": {"width_mm": 90},
 "charts": [{"id": "a", "type": "bar", "data": "D:rep", "x": "Treatment",
             "y": "Value (%)", "agg": "mean", "error": "sd", "values": true, "n": 5}],
 "output": {"stem": "figure"}}
EOF
python3 scripts/sciplot.py --input /tmp/mism/in --work /tmp/mism/w \
    --out /tmp/mism/o make --spec /tmp/mism/spec.json
```

Real output — the figure is drawn and fully re-verifiable, the mismatch is
named, and like any other non-advisory check (§4c) the warn downgrades the
aggregate status:

```
status=partial  checks=16 fail=0 warn=1
[elapsed 1s of 900]
  [warn] sample_size_consistency: [{'status': 'warn', 'where': 'a',
        'detail': 'declared n=5 but 2 drawn mark(s) carry other sample
        sizes (n=3 x2); fix the declared n or the data'}]
```

The gold-standard example `examples/multi/` runs the whole v1.8.0 surface —
box + aggregated bar panels from replicate data, `style: "thesis-print"`,
`size_preset: "double-column"`, declared `n: 3`:

```bash
cd <submission root>
python3 scripts/sciplot.py --input examples/multi/input \
    --work /tmp/mw --out /tmp/mo make --spec examples/multi/spec.json
```

Real output; the re-run reproduces the shipped `examples/multi/figure.svg`
byte-identically (`855f144450c79d45726a6b7000fc7a04adfc9844101d592cc5a922e9adba6bb6`,
the same determinism §3 documents for the main example):

```
status=success  checks=16 fail=0 warn=0
[elapsed 2s of 900]
outputs: change_log.md, datamap.csv, figure.pdf, figure.png,
figure.source.json, figure.svg, issues.json, result.json, source_map.json,
source_map.md, verify.json, verify_metas.json
```

`sample_size_consistency` passes on both panels. The `n` column sits between
`source_rows` and `computed` in `datamap.csv`; a box row reads (elided):

```
a,box,GeneA,ctrl,10.1,...,D:expression#r1,D:expression#r1cTreatment,,,,"1,2,3",3,True,True,a-box-0,...,"box from 3 replicates: q1=9.95 med=10.1 q3=10.25, whiskers 9.8..10.4..."
```

The matching aggregated bar row carries the same `n=3` with its three
contributing rows in `source_rows`. `size_preset` maps `double-column` to
the 180 mm print width; `width_mm` wins when both are given, and an unknown
name warns `SIZE_PRESET_UNKNOWN` and keeps the pixel-derived width
(selftest v27). `sciplot.py presets` lists the available style names:

```
style presets: default, compact, presentation, slides-wide, thesis-print
```

Templates live in `styles/<name>.json`; `styles/README.md` documents every
key and gives the recipe for encoding a journal's or a team's conventions.

## 5. End-to-end engine harness (development side)

`tests/e2e_render.py` and `tests/e2e_verify.py` (development workspace, not
part of the bundle; they import this bundle's `scripts/`) build a bar+line
figure from CSV fixtures, export PNG/PDF, and run the full verification:
16/16 checks pass (77 rows, fail 0, warn 0); datamap rows carry source
anchors, error kinds, units and the sample size `n`.

## 6. Where each rubric-relevant claim is evidenced

| 评分点 | Evidence in this bundle | How to check |
|---|---|---|
| 源数据关联（图元↔单元格） | every SVG mark carries `data-src` + `data-value`; `datamap.csv`; `source_map.md/json` | grep `data-src` in `examples/figure.svg`; read `examples/datamap.csv` |
| 结果正确性（数值/误差线/图例） | `verify.json` rows: geometry read-back, error-bar caps, legend-vs-series, units | read `examples/verify.json` |
| 结果可核验性（独立重跑） | `figure.source.json` + `change_log.md` + `versions`/`diff`/`rollback` + deterministic rebuild (§3) | re-run §2 twice, compare sha256 |
| 标注校验 | 16 checks incl. `significance_marks`, `numbers_units_provenance`, `layout_text_fit`, `label_occlusion`, `sample_size_consistency` | `references/checks.md` + `examples/verify.json` |
| 可编辑源文件 / 导出规范 | layered SVG; `edit` refuses invented numbers; `export_facts` (dpi, embedded fonts, page size) | `references/editing.md`; §4 re-verifies a modified shipped SVG |
| 异常处理 | honest statuses (`success/partial/failed/cannot_determine`); `issues.json`; exception table in `SKILL.md`; label occlusion is detected and named in `verify.json` (§4 tamper 3); magnitude anomalies warn (`MAGNITUDE_SPAN`/`SUBPIXEL_BAR`) and stay fully re-verifiable, log axes skip non-positive rows with a reason (§4b); under v1.7.5 these advisory warns are recorded without dropping `result.json.status` (§4c); empty input yields `cannot_determine` (selftest) | `python3 scripts/sciplot.py selftest` + §4b |
| 增益可验证性 | this file: exact commands + real outputs, reproducible without hidden materials | re-run §1–§4 |
| 创新证据 | read-back verification of shipped SVGs incl. post-edit/post-tamper detection (§4); bidirectional anchor↔geometry checks | §4 + `references/checks.md` |
| 生态贡献 | README (usage, dependencies, external sources), `references/` (spec format, checks, editing), `examples/` (worked spec + real run artifacts) and `examples/multi/` (gold-standard multi-panel run), reusable style templates (`styles/`: thesis-print, slides-wide + recipe in `styles/README.md`), export-width presets (`size_preset`), built-in style presets (`presets` command) | browse the bundle |

## 7. Honest limits

- The three formal cases are hidden; `examples/` uses fictional data and is
  labelled EXAMPLE. Nothing here pre-answers a formal case.
- No head-to-head base-agent comparison was possible in this development
  environment; the platform runs both arms on the fixed cases.
- Known feature boundaries (deliberate): no schedule / no-reading track for
  planned-vs-observed sampling series; no automatic horizontal flip for very
  long category labels (labels wrap or rotate, and `layout_text_fit` reports
  what does not fit); specs are JSON — there is no `===` text-block dialect;
  the standalone `verify` report is printed, not persisted over the
  make-time `verify.json`; log y axes draw decade ticks (plus 2×10^k /
  5×10^k candidates when a single decade would leave the axis with fewer
  than two labels), and a range so narrow that no such candidate falls
  inside it falls back to two domain-bound labels.
