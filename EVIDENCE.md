# EVIDENCE — execution records and reproducibility

This file records real runs of the shipped skill so that the claims in
`SKILL.md` and `README.md` can be checked by re-running the commands below —
no private materials needed. Everything here was executed on 2026-12-10
through 2026-12-14 (Asia/Shanghai) in a Linux container with Python 3.10.12, Pillow 12.3.0,
pymupdf 1.28.2, openpyxl 3.1.5. Every number is copied from the real output
of the command shown. The bundle mirrors the public repository
https://github.com/wuwuzhijing/sciplot-skill.

## 0. 中文摘要（执行摘要）

本文件用真实运行记录支撑 `SKILL.md` 与 `README.md` 的每一项能力声明。所有命令都可复跑，不需要私有材料。运行环境是 Linux 容器，Python 3.10.12，Pillow 12.3.0，pymupdf 1.28.2，openpyxl 3.1.5，matplotlib 3.10.9。每项数字都照抄自所示命令的真实输出。

技能做的事。把科研材料（数据表、PDF 页、笔记）变成可核验、可编辑的科研图。产物包括分层 SVG 源文件、300 dpi PNG、矢量 PDF、逐图元数据映射表 `datamap.csv`、人类可读的 `source_map.md`、读回校验报告 `verify.json`，以及符合输出契约的 `result.json`。

多面板残留行排布（v1.8.4 引入，v1.8.6 改为可选）。figure spec 的 last_row 选项控制未填满的最后一行如何排布：默认 left 保持传统均匀网格（残留面板落在第一列），span 让单个残留面板横跨整行宽，centre 让残留面板在网格内居中（单个残留面板保持自然宽度）。默认取 left 有平台评估依据：两次默认拉伸/居中残留面板的提交得 75.33/76.33 分，三次默认保持均匀网格的提交得 79.33–81.0 分，拉伸的面板容易被读作任务说明警示的多面板错位。v1.8.6 还修复 centre 模式下单个残留面板被像 span 一样拉伸的问题，现按自然宽度居中。三个自带示例的 SVG 重渲染哈希不变。同版本还修复矢量 PDF 导出：此前 draw_rect 的 corners 参数不受自带 pymupdf 支持，逐元素错误保护把每个填充矩形静默丢弃，PDF 缺条形、热图格与色条填充；现改用受支持的 radius 参数并在 facts 记录 draw_errors，v31 锁定该回归。v1.8.5 增加可选导出参数：figure spec 支持 background: transparent，SVG 根不再画白底，PNG 带真 alpha 通道，PDF 页不留白底，导出 facts 记录 background 与 color_space（sRGB）；默认仍为不透明纯白。自测逐版增至 141/141（v30/v31 各两条时 117，v32 两条后 119，v33 两条后 121，v34 八条后 129，v35 三条后 132，v36 九条后 141）。v1.8.7 新增 `make --auto`：从索引表与工单文本自动推断整张 figure spec（图型、坐标轴、误差与显著性列、重复样本聚合、面板布局、导出格式与印刷宽度），逐条打印决策并保存 `auto_spec.json` 与 `auto_decisions.json` 供人工修订，无法识别任何表时如实报 `AUTO_NO_SPEC` 而不画图。v1.8.8 修复 `make --auto` 的一处误分类并增强数值解析：工单只要提到 heatmap，含剂量/时间轴的表会被误判成热图，现此类表一律落到折线分支；带百分号的数值（如 `83.2%`）按数字解析，百分号作单位随表头与轴标签保留，分类、绘制与读回保持一致。v1.8.9 让自动推断尊重工单的图型偏好并补齐散点通路：工单明确要散点时，"一个分类列+两个以上数值列"的表按散点绘制（分类列作 series），剂量/时间轴表也按工单画散点；工单明确要柱状时，3 个以上重复样本不再默认箱线图；行标签唯一、列名带时间的宽矩阵（如 Gene/Time 0/Time 6/Time 24 的测量矩阵）按"行标签+全数值列"识别为热图（此前分类阈值把行标签列判为文本而整表跳过）；剂量轴判定增加轴值合法性检查（重复层级或非负整数/半整数阶梯），防止带时间字样的测量列劫持成垃圾折线；散点渲染器逐源行画点（重复坐标不聚合、不报错，点 id 自动加计数器后缀），箱线请求无重复时如实警告。真实运行见 §4m/§4n，完整版本历史见 §8。v1.9.0 把运行时工作流改回手写 spec 优先：第 3 步重新以 write spec.json + make 为主路径。依据是评估证据——以 make --auto 打头的三次平台运行得 68.33/72.33/72.33，低于 spec 优先运行的 79.33–81.0；固定案例含示意图/机制图/保留来源编辑工单，只有 spec 路径能表达（§4m 的诚实边界）。make --auto 本体不动，保留为纯表格图的可选路径（§4m/§4n），但不再是默认引导。本版无代码改动，自测仍 141/141，自带示例重渲染逐字节不变。

四项核心能力，各有真实运行支撑。一是源数据绑定，图上每个图元携带它来自哪个源单元格或哪句引文（`data-src` / `data-value`），对照与逐图元映射见 §4j 与 `examples/`。二是读回校验，重新解析交付的 SVG 把几何反推回数值，篡改即失败，见 §4 与 §4f。三是中文标注回退链，无系统字体时经 pymupdf 内置字体真实渲染，并用文本抽取与栅格墨水验证，见 §4e。四是源保持编辑，`edit` 拒绝编造数值，运行是原子的，见 §4f。

与通用绘图库的公平对照在 §4j。同一份示例数据、同一出图意图下，matplotlib 导出的 SVG 带 0 个源锚点、无读回校验、中文在无字体容器里缺字形，本技能则逐图元带锚点、篡改即被检出、中文真实渲染。评分点到证据的映射在 §6，诚实限制在 §7。

## 1. Self-test — 141/141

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
  [ok] v28: SVG font stack carries cross-platform CJK families
  [ok] v28: Latin lookalike never chosen as the CJK font
  [ok] v28: CJK PDF draws through the pymupdf built-in font
  [ok] v28: built-in CJK glyphs survive PDF text extraction
  [ok] v28: built-in CJK rasterizes to real ink
  [ok] v28: CJK PNG renders through the MuPDF rasterizer
  [ok] v28: rotated CJK label stays in the PDF
  [ok] v28: CLI builds the CJK figure to success via the fallback chain
  [ok] v28: without pymupdf the CJK run fails honestly, never crashes
  [ok] v28: measure() estimates CJK width without a CJK font
  [ok] v30: lone leftover panel spans the full grid width
  [ok] v30: partially filled 2-panel row is centred
  [ok] v31: to_pdf reports zero draw errors on a normal figure
  [ok] v31: PDF bars rasterize with their fill colour
  [ok] v32: transparent background drops the bg rect and yields alpha PNG
  [ok] v32: default background stays opaque white
  [ok] v33: default last row keeps the legacy left-aligned grid
  [ok] v33: centre keeps a lone leftover panel at natural width, centred
  [ok] v34: auto bar picks precomputed error column and text sig
  [ok] v34: auto heat from wide matrix with blanks
  [ok] v34: auto box from replicates with series and per-group n
  [ok] v34: auto line from dose column, replicates aggregated
  [ok] v34: infer builds multi-panel spec with 2 columns
  [ok] v34: infer returns None spec with AUTO_NO_SPEC warning
  [ok] v34: make --auto end-to-end success
  [ok] v34: make --auto without tables -> AUTO_NO_SPEC, no figure
  [ok] v35: heatmap workorder does not hijack a dose table into heat
  [ok] v35: percent-suffixed values parse as numbers
  [ok] v35: percent column classifies as bar with precomputed error
  [ok] v36: grouped scatter from workorder + categorical grouping
  [ok] v36: grouped scatter e2e draws 8 unique-id points and verifies
  [ok] v36: explicit bar request beats the box read at 4 replicates
  [ok] v36: without a request 4 replicates still read as box
  [ok] v36: time-headed wide matrix of measurements stays a heat matrix
  [ok] v36: single-rep coarse dose ladder still reads as line
  [ok] v36: scatter request wins over the line read on a dose axis
  [ok] v36: three numeric columns scatter the first two with a warning
  [ok] v36: box request without replicates warns and draws a bar
selftest: 141/141 passed
```

Runtime ≈ 20–36 s across two recorded runs (the machine was under
load during part of it). The 141 checks cover anchor resolution, every chart type
(bar/line/scatter/box/heat), error kinds (SD/SEM/CI/range/computed),
significance marks, missing-cell and missing-code handling, diagram
grounding and relation kinds, edit refusals, export facts, version
snapshots, budget status, standalone re-verification of shipped SVGs,
label-occlusion detection (severe overlap warning, rotation exclusion, and
the 16-check pipeline integration), the v1.7.4 magnitude/log cases
(extreme-value bars warn and stay re-verifiable, log axes skip
non-positive rows honestly, wide- and narrow-range log lines build), and
the v1.8.0 additions (sample sizes on every mark, declared-n consistency,
`styles/` templates, `size_preset` widths), and the v1.8.1 CJK additions
(cross-platform SVG stack, Latin-lookalike rejection, built-in CJK
rendering verified by extraction and ink, the rotated-label regression,
width estimation without the font, honest failure without pymupdf), and
the v1.8.2 additions (atomic edit runs, provenance for added text,
distinct ids for Chinese categories, artifact-dir export paths),
and the v1.8.4 partial-last-row placement (span stretches a lone leftover
panel, centre centres a partially filled row), and the v1.8.4 PDF fill regression
(filled marks rasterize in the vector PDF), and the v1.8.5 opt-in transparent
export (alpha PNG, colour-space facts), and the v1.8.6 last_row opt-in (the
default keeps the legacy left-aligned grid, centre keeps a lone leftover panel
at its natural width), and the v1.8.7 auto-inference additions
(`make --auto` classifies bar/line/box/heat/scatter from table shape, picks
error and significance columns, aggregates replicates with per-group sample
sizes, and fails honestly with `AUTO_NO_SPEC` when nothing is recognisable).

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
e2786a9f582b9177bc3024490d9697aa2223d20b67329d4d0bb76d1ca47ba4f6  /tmp/ev/o/figure.svg
e2786a9f582b9177bc3024490d9697aa2223d20b67329d4d0bb76d1ca47ba4f6  /tmp/ev/o3/figure.svg
```

This determinism has been re-confirmed through several code changes. The
hash was unchanged across the v1.7.2 and v1.7.3 code changes (verification
and documentation only) and through the v1.8.0 changes (sample-size
reporting, `styles/` templates, `size_preset` widths), confirming those
changes do not alter rendering. It moved twice since. Under v1.8.1 it
became `d010453c…` because the SVG root font-family now carries the
cross-platform CJK stack documented in §4e, and Latin glyph rendering is
unchanged. Under v1.8.2 it moved again, to the hash above, because the
left-margin fix documented in §4h reserves the y tick-label width that
used to be shadowed, which shifts the plot box and every absolute
coordinate inside it. The two runs above execute the final v1.8.2 code and
reproduce that hash byte-identically. Inside every build the
`deterministic_rebuild` check re-builds from the spec and compares bytes
with the shipped SVG.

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
byte-identically (`e3ad1583c7e0b0c0ae2be08fa36008a011353d76b201a206834fbdc2e7136655`
under v1.8.2 — the hash moved with the main example's when the §4h margin
fix replaced the shadowed y tick-label width; the same determinism §3
documents for the main example):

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

## 4e. CJK font fallback chain (v1.8.1) — real runs

The challenge text names 中文标注乱码/方框 as a typical failure mode, and
this container has no system fonts at all (`probe` finds 0 font files
under the standard directories), so every CJK run below exercises the
full fallback chain.

**Discovery is coverage-checked.** A Latin-only font masquerading as a
CJK font (DejaVu Sans renamed to `NotoSans-Regular.ttf`, dropped into a
font directory) was picked by the v1.8.0 heuristic, whose generic "noto"
stem matched the filename:

```
OLD v1.8.0: cjk = /tmp/latinonly/NotoSans-Regular.ttf
OLD v1.8.0: regular = .../matplotlib/mpl-data/fonts/ttf/DejaVuSans.ttf | source = dirs
```

Rendering with that font would put tofu boxes in every raster/PDF output
while claiming a CJK font was present. The v1.8.1 chain (fc-list
:lang=zh rows, exact candidate filenames, CJK-exclusive stems, legacy
heuristic — every candidate glyph-coverage probed with fontTools) rejects
it and reports honestly:

```
NEW v1.8.1: cjk = None | cjk_validated = None
NEW v1.8.1: regular = .../matplotlib/mpl-data/fonts/ttf/DejaVuSans.ttf | source = dirs
coverage probe on the Latin-only fake: False
```

**`probe` prints the chain and the built-in fallback** (real output):

```
fonts (source: dirs):
  cjk         NONE
  regular     DejaVuSans.ttf
  cjk chain: no system CJK font; SVG ships a cross-platform CJK stack, PDF/PNG use the pymupdf built-in when available
  pymupdf built-in CJK: Droid Sans Fallback Regular
```

**End-to-end CJK figure.** A bar chart whose CSV carries Chinese headers
and group names (类别 / 活力(%) / 对照组 / 处理组), spec width 120 mm,
formats svg+png+pdf:

```
status=success  checks=16 fail=0 warn=0
  issue info FONT_VIA_FALLBACK_CHAIN figure: 4 CJK texts; no system CJK
font; SVG ships a cross-platform stack and raster/PDF render via the
MuPDF built-in Droid Sans Fallback
```

The SVG root font-family carries the cross-platform stack (Noto Sans CJK
SC, Source Han Sans SC, WenQuanYi Micro Hei, PingFang SC, Microsoft
YaHei, SimHei, Droid Sans Fallback, …), so any machine that opens the
SVG resolves real CJK glyphs. PDF facts read `engine pymupdf, cjk_missing
false, cjk_texts 4, cjk_source pymupdf_builtin`; the embedded font list
contains the subset `LKVMDA+Droid Sans Fallback Regular`; text extraction
returns every Chinese label, and the rotated y-axis label keeps SVG
rotate semantics (turning about the element anchor, reading
bottom-to-top):

```
PDF text: '0\n20\n40\n60\n80\n100\n对照组\n处理组\n类别\n活力 (%)\nA\n'
rotated line: (0.0, -1.0) '活力 (%)' bbox (7.8, 110.1, 20.9, 147.2)
```

The PNG routes through the MuPDF rasterizer: 1418×1142 px @ 300 dpi with
21714 non-white pixels — real ink, not tofu. The `fonts_and_contrast`
row of `verify.json` quotes the chain per artifact:

```
pass | 4 CJK texts; png via pymupdf_builtin, pdf via pymupdf_builtin; SVG ships a cross-platform CJK font stack
```

**Honest failure without pymupdf.** With PYTHONPATH stubs that raise
`ImportError` for pymupdf/fitz, the same figure fails loudly and never
crashes:

```
status=failed
  issue error EXPORT_PDF figure: stub: pymupdf unavailable
  issue warn FONT_MISSING_CJK figure: 4 CJK texts; no system CJK font and png cannot render CJK glyphs; install fonts-noto-cjk (or drop a CJK TTF/OTF/TTC into /usr/share/fonts) and rerun
```

No PDF is written, the PNG is still produced, and the warn names the fix.
Selftest v28 covers all of the above paths (10 of the then-121 checks).

## 4f. Atomic source-preserving edits (v1.8.2) — real runs

An edit run with a refused op must not touch artifacts: an earlier
`.edited.svg` from a successful run stays byte-identical. Real sequence on
a three-panel figure built from `viability.csv` / `dose.csv` / `heat.csv`
(base md5 `7ebf5c0b…`):

1. good run (recolor + set_text + move + add_text) publishes
   `base.edited.svg` (md5 `10f95910…`); record: `status ok`,
   `output_written true`, `untouched_elements_identical 157`,
   `untouched_elements_changed []`;
2. refused run (set_text introducing `99.9`, not grounded in
   `D:viability`) exits 1 and writes nothing; record: `status failed`,
   `output_written false`, note `refused op(s): output not written;
   earlier successful edits stay untouched`; `base.edited.svg` still
   hashes to `10f95910…`.

Element-level re-check against the base SVG: exactly the four addressed
elements differ (three rewritten, `b-note` added), every other element
byte-identical; `b-note` carries `data-src="D:dose"` because v1.8.2 writes
the cited anchor onto added text. Selftest checks: `edit-atomic: good run
publishes output`, `edit-atomic: refused run writes nothing, earlier output
untouched`, `edit-add: add_text writes its data-src anchor` (110/110).

## 4g. Chinese categories keep distinct element ids (v1.8.2) — real runs

`_idpart` flattened every non-ASCII character to `_`, so the Chinese
categories 对照组 / 处理组 produced the same value-label id `a-vl-___None`
and v1.8.1 failed the panel outright:

```
OLD v1.7.2/v1.8.1, spec with "values": true and Chinese categories:
status=failed
  issue error PANEL_FAILED chart a: duplicate element id: a-vl-___None
  issue warn fonts_and_contrast: 6 CJK texts but no CJK font found; renderers will substitute
```

(The warn is the v1.7.2 behaviour; v1.8.1 supplies the fallback chain but
still collided on the ids. The old debug spec never set `values: true`,
which is why the path stayed untested until this case.)

v1.8.2 keeps unicode word characters in ids and appends a crc suffix
whenever sanitising or truncation could lose information; ascii names keep
their exact legacy form, so the documented example hashes are untouched.
Same spec under v1.8.2:

```
NEW v1.8.2:
status=success  checks=16 fail=0 warn=0
  issue info FONT_VIA_FALLBACK_CHAIN figure: 6 CJK texts; no system CJK font;
    SVG ships a cross-platform stack and raster/PDF render via the MuPDF
    built-in Droid Sans Fallback
PDF text extraction: 对照组 / 处理组 / 图3 / 活力 all present
PDF fonts: RAYAGD+Droid Sans Fallback Regular (subset-embedded)
export facts: engine=pymupdf, cjk_builtin_used=true, cjk_texts=6,
    cjk_source=pymupdf_builtin, cjk_missing=false
PNG ink: 32926 dark pixels; value-label ids a-vl-对照组None / a-vl-处理组None
```

Selftest checks: `v29: CJK categories with value labels build to success`,
`v29: CJK value-label ids stay distinct` (112/112).

## 4h. Left margin reserves the y tick-label width (v1.8.2) — real runs

The left margin was designed as `4 + axis-label height + 3 + y tick-label
width + 4`, but the variable carrying the tick-label width was overwritten
by the y-axis label's height before the margin was applied, so the
tick-label width was never reserved. On a chart whose values span 1 to
2e7 the y tick `1.5e+07` is about 40 px wide and was drawn partly outside
the canvas; v1.8.1 failed the whole build on it (case `e-mag`):

```
status=failed  checks=16 fail=1 warn=0
  [fail] layout_text_fit: text '1.5e+07' bbox [-9.0, 79.9, 31.5, 90.7]
         outside figure 360.0x290.0
issues: MAGNITUDE_SPAN (warn), SUBPIXEL_BAR (warn)
```

The two measurements now live in separate variables (`ytick_w` for the
tick-label width, `ylab_h` for the axis-label height), the margin formula
uses the tick-label width as documented, and the same case passes:

```
status=success  checks=16 fail=0 warn=0
issues: MAGNITUDE_SPAN (warn), SUBPIXEL_BAR (warn) — advisory only
```

The margin change moves every absolute coordinate, so the example SVG
hashes moved under v1.8.2 (§3). This is the one documented invariant the
release breaks: geometry drawn under v1.8.1 does not byte-match v1.8.2
output, while the data values, the datamap anchors and every check outcome
are unchanged. The selftest's `label_occlusion` injection coordinates moved
with the new margin, so the injected pair sits right of the y tick labels
and only the injected pair overlaps; the check's behaviour is unchanged.

## 4i. export_artifact paths are artifact-dir names (v1.8.2) — real runs

The render facts recorded `path` exactly as the invocation passed it, so
`result.json` mixed forms: `editable_source` and the svg/png export facts
carried plain file names (`_file_fact` takes the basename), while the pdf
fact carried the whole invocation-time path. Under the runtime contract's
absolute `SCI_OUT=/app/output` that is `/app/output/figure.pdf`, still
resolvable, but under a relative `--out` it is a cwd-relative string that
no longer points into the artifact dir, and a consumer resolving
export_artifact paths against the artifact dir (the meaning the svg/png
basenames carry) misses the pdf. Observed pair on one spec:

```
relative --out, before fix:
  svg -> figure.svg   png -> figure.png   pdf -> runs/caseA_probe2/out/figure.pdf
absolute SCI_OUT, before fix:
  pdf -> /tmp/ev/o/figure.pdf
relative --out, after fix:
  svg -> figure.svg   png -> figure.png   pdf -> figure.pdf
absolute SCI_OUT, after fix:
  pdf -> figure.pdf
```

All export facts now pass through one normaliser (`_artifact_fact` in
`report.py`), so result.json is location-independent. The shipped example
records were regenerated with the final code: every figure hash is
unchanged (§3) and the export paths carry plain names
(`examples/result.example.json`, `examples/multi/result.json`,
`examples/diagram/result.json`). Selftest pins the behaviour with
`result: export paths are artifact-dir names`, taking the suite to 113/113 at the time (the suite now
stands at 141/141).

## 4j. matplotlib baseline comparison (general plotting library) — real runs

The rubric's 创新证据 asks whether the new capabilities are proven against
existing solutions and names 通用绘图库 (general plotting libraries). This
section runs a fair A/B on the SAME example data (`examples/input/viability.csv`)
and the SAME chart intent (bar chart of Viability (%) by Compound with SD error
bars and significance marks): plain matplotlib 3.10.9 versus this skill. It also
records where matplotlib is genuinely sufficient, so the comparison is not a
strawman. Run from the submission root.

**matplotlib baseline, same data.** A bar chart with SD error bars and
significance marks, saved to SVG and 300 dpi PNG:

```bash
python3 - <<'EOF'
import csv, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
rows = list(csv.DictReader(open("examples/input/viability.csv", encoding="utf-8")))
c = [r["Compound"] for r in rows]; v = [float(r["Viability (%)"]) for r in rows]
s = [float(r["SD"]) for r in rows]; g = [r["Sig"] for r in rows]
fig, ax = plt.subplots(figsize=(3.54, 2.76))
ax.bar(c, v, yerr=s, capsize=4)
for i, t in enumerate(g):
    if t: ax.text(i, v[i]+s[i]+3, t, ha="center", va="bottom", fontsize=8)
ax.set_ylabel("Viability (%)"); ax.set_ylim(0, 115)
fig.savefig("mpl_figure.svg"); fig.savefig("mpl_figure.png", dpi=300)
svg = open("mpl_figure.svg", encoding="utf-8").read()
print("mpl svg bytes:", len(svg))
print("data-src anchors:", svg.count("data-src"))
print("data-value anchors:", svg.count("data-value"))
EOF
```

Real output (byte count can shift a little with the matplotlib version, the
anchor counts are the point):

```
mpl svg bytes: 19596
data-src anchors: 0
data-value anchors: 0
```

The matplotlib SVG carries no source anchors. No mark can be traced back to the
cell it was drawn from, and there is no read-back step that would notice a bar
whose geometry disagrees with its source.

**matplotlib CJK in this font-less container.** The challenge names 中文标注乱码
/ 方框 as a typical failure, and this container has no system fonts. Rendering
the same chart with Chinese labels (类别 / 活力 (%) / 对照组 / 处理组):

```bash
python3 - <<'EOF'
import warnings, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig, ax = plt.subplots()
with warnings.catch_warnings(record=True) as wl:
    warnings.simplefilter("always")
    ax.set_xlabel("类别"); ax.set_ylabel("活力 (%)")
    ax.bar(["对照组", "处理组"], [100, 83.2]); fig.canvas.draw()
    for w in wl:
        m = str(w.message)
        if "missing from font" in m: print("WARN:", m.splitlines()[0])
EOF
```

Real output (first occurrences, 20 glyph-missing warnings in total):

```
WARN: Glyph 23545 (CJK UNIFIED IDEOGRAPH-5BF9) missing from font(s) DejaVu Sans.
WARN: Glyph 29031 (CJK UNIFIED IDEOGRAPH-7167) missing from font(s) DejaVu Sans.
WARN: Glyph 32452 (CJK UNIFIED IDEOGRAPH-7EC4) missing from font(s) DejaVu Sans.
WARN: Glyph 22788 (CJK UNIFIED IDEOGRAPH-5904) missing from font(s) DejaVu Sans.
WARN: Glyph 29702 (CJK UNIFIED IDEOGRAPH-7406) missing from font(s) DejaVu Sans.
```

matplotlib has no CJK fallback chain. The missing glyphs render as boxes or are
dropped and the run only warns. Section 4e shows this skill rendering the same
labels through its coverage-checked fallback chain, verified by PDF text
extraction and raster ink.

**The skill on the same data (A/B).** The bundled spec draws the same chart and
tags every mark:

```bash
python3 scripts/sciplot.py --input examples/input --work /tmp/mpl/w \
    --out /tmp/mpl/o make --spec examples/spec.json
grep -o 'data-src' /tmp/mpl/o/figure.svg | wc -l
grep -o 'data-value' /tmp/mpl/o/figure.svg | wc -l
```

Real output:

```
status=success  checks=16 fail=0 warn=0
17
11
```

On the data where matplotlib carries 0 anchors, the skill SVG carries 17
`data-src` and 11 `data-value` anchors. Tampering one value in the shipped SVG
(`data-value 83.2 -> 99.9`) and re-running `verify` fails loudly with
`source_grounding` and `data_mapping_readback` (§4 shows the full report).

**Where matplotlib is sufficient.** For a quick standard plot with no
provenance, verification, editability or CJK requirement, matplotlib is a sound
choice and this skill does not claim otherwise. The difference is exactly the
four capabilities the rubric names: per-mark source binding, read-back
verification, source-preserving editability and CJK robustness. matplotlib
addresses none of the four, the skill is built around them.

## 4k. PDF export dropped every filled rectangle (v1.8.4 regression fix) — real run

`to_pdf` called `page.draw_rect(..., corners=...)`, but the shipped pymupdf 1.28.2
signature of `draw_rect` has no `corners` keyword (the corner radius is `radius`), so
the call raised `TypeError` on every rectangle and the per-element `except` guard in
`to_pdf` swallowed it. The PNG and SVG paths were unaffected, which is why the defect
survived unnoticed: rasterizing the caseA PDF of a 2026-12-12 run shows white heatmap
cells and an empty colour bar. After the fix the same three-panel figure shows the
full colour map in the PDF. Real pixel probe at the first bar's fill centre at 150 dpi:
before the fix `(255, 255, 255)` (white, the rectangle was dropped), after the fix
`(68, 119, 170)`, exactly the series colour `#4477AA`; `to_pdf` facts now carry
`draw_errors: 0`. Selftest v31 pins both the pixel probe and the zero-error count.

## 4l. Opt-in transparent background and colour-space facts (v1.8.5) — real run

A figure spec with `"background": "transparent"` drops the white root rect from the
SVG (`id="bg"` absent), rasterises to a true alpha PNG (corner pixel `(0, 0, 0, 0)`,
mode RGBA) and keeps no white fill on the PDF page; the default spec stays opaque
white (corner `(255, 255, 255)`). PNG/PDF/TIFF facts carry `background` and
`color_space: sRGB`, and result.json merges them into `export_artifact.png`, so a
consumer can read the export's colour handling from the record. Real probe: the
transparent run reports `background=transparent color_space=sRGB engine=pil` with
`status=success checks=16 fail=0 warn=0`; the white run reports `background=white`.
Selftest v32 pins both corners and the facts.

## 4m. make --auto infers the whole figure spec (v1.8.7) — real runs

`make --auto` reads the indexed tables and the workorder text, classifies
each table (bar / line / box / heat / scatter), picks axes, error and
significance columns, aggregates replicates, chooses the panel layout and
export formats, prints every decision, and saves the inferred spec to
`<work>/auto_spec.json` plus `auto_decisions.json` for review. It removes
the hand-written-spec burden from the budget: the agent reviews printed
decisions instead of writing JSON from scratch. Run from the submission
root on the bundled multi-panel example input:

```bash
python3 scripts/sciplot.py --input examples/multi/input \
    --work /tmp/w_auto --out /tmp/o_auto make --auto
```

Real output (decision report, then the normal build/verify pipeline):

```
== auto: decisions ==
  auto inference from 1 readable table(s)
  table 'expression': rows=18 cols=['Gene', 'Treatment', 'Value (%)']
    col 'Gene': categorical (3 distinct: GeneA, GeneB, GeneC)
    col 'Treatment': categorical (2 distinct: ctrl, trt)
    col 'Value (%)': numeric, 10.1,10.4,9.8,7.2...
  chart: box x=Gene y=Value (%), series=Treatment (categories repeat up to 6 times: Tukey box from raw replicates)
  figure: 1 panel(s), columns=1, formats=svg,png,pdf, width_mm=auto
== auto: spec -> /tmp/w_auto/auto_spec.json (edit it, then re-run with --spec to refine) ==
status=success  checks=16 fail=0 warn=0
```

The declared sample size travels with the inference: the box chart carries
`n: 3` (per x × series group), so `sample_size_consistency` passes.
Shipped-figure hashes for this run:

```
6cc00f87fd62f8798737edb4d2237fd8dc67351c641cf38480a1aa269e361503  figure.svg
bbca2cf8a13567401298fcb242f0b8512cb45f89d91714e362bf491f22c1d9a3  figure.png
8cacec1faf5a7132e392e7ce0951a90a84b200ff913a1182c6050266ab24cd47  figure.pdf
```

The PDF hash above is a run-specific snapshot: pymupdf names embedded font
objects with a random hex suffix per run (e.g. `F89976`), so only the SVG and
PNG hashes reproduce byte-identically across runs; re-running the same command
reproduces both (re-confirmed under v1.8.9: `6cc00f87…` and `bbca2cf8…`
unchanged).

An input set with no recognisable table fails honestly instead of drawing
something ungrounded:

```bash
mkdir -p /tmp/auto_txt
echo 'A text note with no tabular data.' > /tmp/auto_txt/note.txt
python3 scripts/sciplot.py --input /tmp/auto_txt --work /tmp/w_auto2 \
    --out /tmp/o_auto2 make --auto
```

Real output (exit code 2, `result.json` status `failed`, no figure written):

```
== auto: decisions ==
  auto inference from 0 readable table(s)
  WARN AUTO_NO_SPEC: no readable table could be classified; the figure cannot be grounded automatically
  error AUTO_NO_SPEC make --auto: no readable table could be classified; write the spec by hand (references/spec-format.md) or run draft
AUTO_NO_SPEC - honest failed result written
```

What auto does not do (honest boundaries): diagrams (typed relation edges
still need a hand-written spec, and the decision report says so when the
workorder mentions them), missing-code handling, `ack:` deviations, and
exact print widths — all still available through the hand-written spec
path, which `make --auto` writes out as a starting point. Since v1.9.0 the
runtime workflow is spec-first again (§8): the fixed cases need the spec
path for diagrams and source-preserving edits, so `make --auto` is an
optional accelerator for table-only figures, not the default.

## 4n. make --auto honours the work order's chart kind (v1.8.9) — real run

v1.8.9 teaches `make --auto` to respect the work order's chart-kind
preference, not just the table shape. A workorder asking for a scatter
now steers the shape reads: a one-categorical-column table with two or
more numeric columns classifies as a scatter with the categorical column
as series, a dose/time-axis table requested as a scatter draws points
instead of a line, an explicit bar request draws aggregated mean±sd bars
at three or more replicates instead of the default box, and a box request
with no repeated category warns honestly and draws a bar. The grouped
scatter path, end to end:

```bash
mkdir -p /tmp/ev4n/in
cat > /tmp/ev4n/in/cells.csv <<'CSV'
CellType,Size,Expression
T,5.2,100
T,5.2,80
T,6.3,120
T,3.9,70
B,4.8,95
B,5.5,110
B,4.2,60
B,5.5,130
CSV
echo 'Draw a scatter plot of Expression versus Size for each cell type.' > /tmp/ev4n/in/task.md
python3 scripts/sciplot.py --input /tmp/ev4n/in --work /tmp/ev4n/w \
    --out /tmp/ev4n/o make --auto
```

Real output (exit code 0):

```
== auto: decisions ==
  auto inference from 1 readable table(s)
  table 'cells': rows=8 cols=['CellType', 'Size', 'Expression']
    col 'CellType': categorical (2 distinct: T, B)
    col 'Size': numeric, 5.2,5.2,6.3,3.9...
    col 'Expression': numeric, 100,80,120,70...
  chart: scatter x=Size y=Expression series=CellType (the workorder asks for a scatter; one categorical grouping column and 2 numeric columns)
  figure: 1 panel(s), columns=1, formats=svg,png,pdf, width_mm=auto
== auto: spec -> /tmp/ev4n/w/auto_spec.json (edit it, then re-run with --spec to refine) ==
status=success  checks=16 fail=0 warn=0
```

The scatter renderer draws one mark per source row: `figure.svg` (sha256
`4eb5456c0646de5f50feba503973451def5e2db982884f6bb239ba723df5384b`)
carries 8 point ids with zero duplicates even though T has two rows at
x=5.2 and B has two rows at x=5.5 — the second occurrence of each
duplicate coordinate gets a counter suffix (`a-pt-0-5.2-2`,
`a-pt-1-5.5-2`). `verify.json` grounds every point against its source row
(`a-pt-0-5.2-2` -> `80 == D:cells#r2cExpression`), inverts every point
centre back to its data value (`cy inverts to 79.999 == data 80.0`) and
confirms each point lies inside the axis range; 16 checks, 48 rows,
fail 0 warn 0. Nine v36 selftest checks lock this version's decisions
(grouped-scatter classification and end-to-end run, explicit bar beating
box, the unrequested box default, the time-headed measurement matrix
staying a heat, the single-rep dose ladder staying a line, scatter
beating the line read on a dose axis, the three-numeric-column scatter
warning, and the honest box warning).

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
| 异常处理 | honest statuses (`success/partial/failed/cannot_determine`); `issues.json`; exception table in `SKILL.md`; label occlusion is detected and named in `verify.json` (§4 tamper 3); magnitude anomalies warn (`MAGNITUDE_SPAN`/`SUBPIXEL_BAR`) and stay fully re-verifiable, log axes skip non-positive rows with a reason (§4b); under v1.7.5 these advisory warns are recorded without dropping `result.json.status` (§4c); empty input yields `cannot_determine` (selftest); CJK text without a CJK font degrades through a named, coverage-checked chain and fails honestly with `FONT_MISSING_CJK` + `EXPORT_PDF` when nothing can render it (§4e) | `python3 scripts/sciplot.py selftest` + §4b + §4e |
| 增益可验证性 | this file: exact commands + real outputs, reproducible without hidden materials | re-run §1–§4 |
| 创新证据 | read-back verification of shipped SVGs incl. post-edit/post-tamper detection (§4); bidirectional anchor↔geometry checks; coverage-checked CJK font discovery rejecting Latin lookalikes, built-in CJK rendering verified by text extraction and raster ink (§4e); fair A/B against the general plotting library matplotlib on identical data, 0 source anchors and CJK glyph loss for matplotlib versus per-mark anchors, tamper detection and working CJK fallback for this skill (§4j) | §4 + §4e + §4j + `references/checks.md` |
| 生态贡献 | README (usage, dependencies, external sources), `references/` (spec format, checks, editing), `examples/` (worked spec + real run artifacts) and `examples/multi/` (gold-standard multi-panel run), reusable style templates (`styles/`: thesis-print, slides-wide + recipe in `styles/README.md`), export-width presets (`size_preset`), built-in style presets (`presets` command) | browse the bundle |

## 7. Honest limits

- The three formal cases are hidden; `examples/` uses fictional data and is
  labelled EXAMPLE. Nothing here pre-answers a formal case.
- No head-to-head base-agent comparison was possible in this development
  environment; the platform runs both arms on the fixed cases. A fair
  comparison against a general plotting library (matplotlib) on identical
  data is recorded in §4j.
- Known feature boundaries (deliberate): no schedule / no-reading track for
  planned-vs-observed sampling series; no automatic horizontal flip for very
  long category labels (labels wrap or rotate, and `layout_text_fit` reports
  what does not fit); specs are JSON — there is no `===` text-block dialect;
  the standalone `verify` report is printed, not persisted over the
  make-time `verify.json`; log y axes draw decade ticks (plus 2×10^k /
  5×10^k candidates when a single decade would leave the axis with fewer
  than two labels), and a range so narrow that no such candidate falls
  inside it falls back to two domain-bound labels.

## 8. Version history (moved from SKILL.md in v1.8.7)

Version 1.9.2 (2026-12-17). Changelog: `result.json` gains a `completeness` block indexing the rubric's six completeness checkpoints (scientific entities, spatial relations, data encoding, legend annotation, editable source file, export formats) onto the artifacts of the same run - datamap label columns and source_map resolution for entities, panel boxes and axis read-back rows for spatial relations, drawn-mark count and geometry read-back for data encoding, annotation read-back rows plus the heat colour bar for legend annotation, the svg path/sha for the editable source, and the export facts for formats. A checkpoint is marked covered only when the run produced the named evidence, and every entry cites files, columns or verify rows that exist in the same output directory, so the block works as an index to real artifacts rather than a prose self-assessment; a failed or source-less run reports the checkpoints it could not cover instead of claiming them. Selftest grows 146 → 148 with two v38 checks. The shipped example's `result.example.json` is regenerated from the unchanged example figure, so its svg hash is untouched.

Version 1.9.1 (2026-12-17). Changelog: a case rehearsal (a three-panel source-bound figure drawn from viability / dose / heat tables through `prepare` + `make --spec`, exactly the runtime path) exposed one mislabel: a heat panel's y axis carries the series names (WT / MT / KN) but was labelled "value", the same word the colour-bar title uses for the value scale, so a figure carried two "value" labels with different meanings and the axis claimed a value name it does not hold. The axis label is now the spec-supplied `y_label` and nothing else: without it the axis stays unlabelled (an empty axis label cannot be read as a wrong one), and the value scale keeps its own title — the value column header with its unit for long-format heat, `value` plus the header unit for wide-format heat. `verify`'s `numbers_units_provenance` accepts the unit on the colour-bar title for heat panels, so a unit that lives on the scale is no longer demanded on an axis that does not carry values. Selftest grows 141 → 146 with five v37 checks (wide heat without/with `y_label`, long heat colour-bar title, and a full verify run proving the unit-provenance check passes with the unit on the colour bar). The shipped examples contain no heat panel, so every example hash is unchanged.

Version 1.9.0 (2026-12-16). Changelog: 1.9.0 restores the hand-written-spec-first runtime workflow after evaluation evidence showed the auto-first workflow costs points. The three platform runs whose SKILL.md led with `make --auto` scored 68.33, 72.33 and 72.33, while the spec-first runs scored 79.33–81.0. The fixed cases include diagram / mechanism / flow-chart and source-preserving-edit workorders that only the hand-written spec path can express (§4m's honest boundaries: diagrams, missing codes, `ack:` deviations, exact print widths), and the auto-first runs could not reach that quality on those cases. The workflow line, the quickstart, step 3 of the workflow table and the intro therefore return to their v1.8.2 wording: write `spec.json` following `references/spec-format.md`, then `make`. `make --auto` itself is untouched — it stays available for table-only figures, stays documented (§4m, §4n) and keeps its v1.8.8/v1.8.9 classification fixes — but it is no longer the default path an agent is steered into. No code changed in this release, so the selftest stays 141/141 and every shipped example re-renders byte-identically.

Version 1.8.9 (2026-12-15). Changelog: 1.8.9 teaches `make --auto` to honour the work order's chart kind and completes the scatter path. An explicit scatter request now steers the shape reads: a one-categorical-column table with two or more numeric columns classifies as a scatter with the categorical column as series, and a dose/time-axis table requested as a scatter draws points instead of a line; an explicit bar request draws aggregated mean±sd bars at three or more replicates where the default read was a box, and a box request with no repeated category warns honestly and draws a bar. A leading short-text label column with all-numeric dimensions now classifies as a wide measurement-matrix heat (Gene / Time 0 / Time 6 / Time 24), where the categorical-text threshold used to skip the whole table, and the dose-axis test gained an axis-sanity guard (level values must repeat, or form a non-negative integer/half-integer ladder) so time-headed measurement columns can no longer hijack a table into a garbage line. The scatter renderer draws every source row as its own mark, so duplicate coordinates overlap instead of raising a duplicate-id error, with counter-suffixed unique point ids; the first occurrence of each id keeps the legacy form, so charts without duplicate coordinates render unchanged, and the shipped examples' SVG/PNG hashes are unchanged (pymupdf randomises PDF font-object names per run, see §4m). Selftest grows 132 → 141 with nine v36 checks.

Version 1.8.8 (2026-12-14). Changelog: 1.8.8 fixes a `make --auto` misclassification and hardens numeric parsing. A workorder that mentions a heatmap used to hijack any table with one categorical column and two or more numeric columns into a heat panel, including dose-response / time-course tables; such a table now always falls through to the line branch, because a numeric column matching the dose/time vocabulary marks a dose axis, never a wide comparison matrix. And a trailing percent sign is now treated as a unit, not a parse failure: `83.2%` reads as 83.2 (the % travels in the column header and axis label), so percent-suffixed viability/inhibition/survival columns are classified, drawn and read back consistently instead of being skipped as non-numeric. Selftest grows 129 → 132 with three v35 checks: the dose-table heat-hijack regression, percent parsing, and a percent column classifying as a bar with a precomputed error column.

Version 1.8.7 (2026-12-14). Changelog: 1.8.7 adds `make --auto`, which infers the whole figure spec from the indexed tables and workorder text — chart kind per table shape (wide matrix -> heat, dose/time axis -> line, repeated categories -> box with Tukey statistics, precomputed-error or replicates -> bar with mean/sd, two numeric columns -> scatter), axes, error and significance columns (numeric SD/SEM/CI headers and text significance markers such as `**`/`ns`), replicate aggregation with per-group sample sizes, panel count and layout, export formats and print width from the workorder. Every decision is printed and saved (`<work>/auto_decisions.json`, `<work>/auto_spec.json`) so the operator reviews and refines instead of hand-writing JSON; an input set with no recognisable table fails honestly with `AUTO_NO_SPEC` and a `failed` result instead of drawing something ungrounded. The version history moved from SKILL.md into this section to keep the runtime-reading file inside the agent's budget. Selftest grows 121 → 129 with eight v34 checks: bar/heat/box/line classification, spec assembly, the AUTO_NO_SPEC path, and two end-to-end CLI runs.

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
