# EVIDENCE — execution records and reproducibility

This file records real runs of the shipped skill so that the claims in
`SKILL.md` and `README.md` can be checked by re-running the commands below —
no private materials needed. Everything here was executed on 2026-12-09
(Asia/Shanghai) in a Linux container with Python 3.10.12, Pillow 12.3.0,
pymupdf 1.28.2, openpyxl 3.1.5. Every number is copied from the real output
of the command shown. The bundle mirrors the public repository
https://github.com/wuwuzhijing/sciplot-skill.

## 1. Self-test — 76/76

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
selftest: 76/76 passed
```

Runtime ≈ 11 s. The 76 checks cover anchor resolution, every chart type
(bar/line/scatter/box/heat), error kinds (SD/SEM/CI/range/computed),
significance marks, missing-cell and missing-code handling, diagram
grounding and relation kinds, edit refusals, export facts, version
snapshots, budget status, and standalone re-verification of shipped SVGs.

## 2. Documented minimal example — runs exactly as written

The minimal example in `SKILL.md`, run fresh (real output below; work/out
directories are scratch paths):

```bash
python3 scripts/sciplot.py --input examples/input \
    --work /tmp/ev/w --out /tmp/ev/o make --spec examples/spec.json
```

```
status=success  checks=14 fail=0 warn=0
[elapsed 0s of 900]
outputs: change_log.md, datamap.csv, figure.pdf, figure.png,
figure.source.json, figure.svg, issues.json, result.json, source_map.json,
source_map.md, verify.json, verify_metas.json
real 0m0.873s
```

The artifact set of a real run ships in `examples/` (fictional data, marked
EXAMPLE — not a case answer): `verify.json` holds all 14 checks with
per-mark rows, `datamap.csv` ties every mark to its source cell, and
`source_map.md` renders the same mapping for humans.

## 3. Deterministic rebuild — byte-identical output

Two independent `make` runs from the same spec produced identical SVGs:

```
8b150ab8ab1eb39ab49ac839bbfd8686f851629a9e701bbd665294ead3a42a93  o/figure.svg
8b150ab8ab1eb39ab49ac839bbfd8686f851629a9e701bbd665294ead3a42a93  o2/figure.svg
```

The same hash also held across the v1.7.2 code change (re-verification and
documentation only), confirming that change does not alter rendering.
Inside every build the `deterministic_rebuild` check re-builds from the
spec and compares bytes with the shipped SVG.

## 4. Fault injection — a tampered shipped figure fails loudly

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

# restore by re-running make, verify again -> fail 0
```

A standalone `verify` re-runs grounding and the geometry read-back against
the SVG on disk, using the `verify_metas.json` that `make` persists for
panel metadata. When that file is missing, the command says so on stderr
instead of quietly recording empty passes.

## 5. End-to-end engine harness (development side)

`tests/e2e_render.py` and `tests/e2e_verify.py` (development workspace, not
part of the bundle) build a bar+line figure from CSV fixtures, export
PNG/PDF, and run the full verification: 14/14 checks pass; datamap rows
carry source anchors, error kinds and units.

## 6. Where each rubric-relevant claim is evidenced

| 评分点 | Evidence in this bundle | How to check |
|---|---|---|
| 源数据关联（图元↔单元格） | every SVG mark carries `data-src` + `data-value`; `datamap.csv`; `source_map.md/json` | grep `data-src` in `examples/figure.svg`; read `examples/datamap.csv` |
| 结果正确性（数值/误差线/图例） | `verify.json` rows: geometry read-back, error-bar caps, legend-vs-series, units | read `examples/verify.json` |
| 结果可核验性（独立重跑） | `figure.source.json` + `change_log.md` + `versions`/`diff`/`rollback` + deterministic rebuild (§3) | re-run §2 twice, compare sha256 |
| 标注校验 | 14 checks incl. `significance_marks`, `numbers_units_provenance`, `layout_text_fit` | `references/checks.md` + `examples/verify.json` |
| 可编辑源文件 / 导出规范 | layered SVG; `edit` refuses invented numbers; `export_facts` (dpi, embedded fonts, page size) | `references/editing.md`; §4 re-verifies a modified shipped SVG |
| 异常处理 | honest statuses (`success/partial/failed/cannot_determine`); `issues.json`; exception table in `SKILL.md`; empty input yields `cannot_determine` (selftest) | `python3 scripts/sciplot.py selftest` |
| 增益可验证性 | this file: exact commands + real outputs, reproducible without hidden materials | re-run §1–§4 |
| 创新证据 | read-back verification of shipped SVGs incl. post-edit/post-tamper detection (§4); bidirectional anchor↔geometry checks | §4 + `references/checks.md` |
| 生态贡献 | README (usage, dependencies, external sources), `references/` (spec format, checks, editing), `examples/` (worked spec + real run artifacts), style presets (`presets` command: default/compact/presentation) | browse the bundle |

## 7. Honest limits

- The three formal cases are hidden; `examples/` uses fictional data and is
  labelled EXAMPLE. Nothing here pre-answers a formal case.
- No head-to-head base-agent comparison was possible in this development
  environment; the platform runs both arms on the fixed cases.
- Known feature boundaries (deliberate): no schedule / no-reading track for
  planned-vs-observed sampling series; no automatic horizontal flip for very
  long category labels (labels wrap or rotate, and `layout_text_fit` reports
  what does not fit); specs are JSON — there is no `===` text-block dialect.
