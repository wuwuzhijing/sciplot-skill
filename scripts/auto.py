#!/usr/bin/env python3
"""auto.py - infer a chart spec from the readable sources of a case.

`make --auto` uses this module so the agent does not have to hand-write a
spec JSON under budget pressure: every table under the input dir is read,
its shape classified (wide matrix, grouped replicates, dose-response,
precomputed error bars, simple category series) and a complete grounded
spec is emitted together with a human-readable decision report.  The
workorder text always wins for figure kind, formats and print size.

The inference is deliberately conservative.  A table whose shape is not
recognised is skipped with a warning instead of being force-fit, and a
case with nothing classifiable yields no spec at all (an honest failure)
rather than a wrong figure.  Every decision is printed and stored in
<work>/auto_decisions.json next to the inferred <work>/auto_spec.json,
so the agent can review, edit the spec and re-run `make --spec`.
"""
from __future__ import annotations

import glob
import json
import os
import re

import dataio

# header token vocabularies -------------------------------------------------

ERR_TOKENS = {"sd", "sem", "ci", "err", "error", "errors", "std", "dev",
              "range", "ci95", "sem"}
SIG_TOKENS = {"sig", "signif", "significance", "p", "pval", "pvalue",
              "fdr", "qvalue"}
COUNT_TOKENS = {"n", "count", "counts", "samples", "sample", "replicates",
                "reps", "rep", "nrep"}
BOUND_TOKENS = {"lower", "upper", "lo", "hi", "lwr", "upr", "min", "max",
                "cil", "ciu", "cihi", "cilo"}
DOSE_TOKENS = {"dose", "dosage", "conc", "concn", "concentration", "time",
               "day", "days", "dilution", "amount", "hours", "hr", "timepoint",
               "tp"}
VALUEISH = {"value", "values", "response", "viability", "expression", "y",
            "mean", "readout", "signal", "rate", "activity", "inhibition",
            "survival", "uptake", "binding", "fluorescence", "od", "abs"}

HEAT_RE = re.compile(r"heatmap|heat\s*map|热图|热力图", re.I)
BOX_RE = re.compile(r"box\s*-?\s*plot|boxplot|box\s*and\s*whisker|箱线图|violin", re.I)
BAR_RE = re.compile(r"bar\s*chart|barplot|bar\s*graph|柱状图|柱形图", re.I)
LINE_RE = re.compile(r"line\s*(chart|graph|plot|diagram)|折线图|dose[- ]?response|剂量.{0,6}(反应|曲线)|time[- ]?course|时间过程|growth\s*curve|生长曲线", re.I)
SCATTER_RE = re.compile(r"scatter|散点图", re.I)
DIAGRAM_RE = re.compile(r"diagram|schematic|mechanism|flow\s*chart|pathway|示意|机制图|流程图|通路图", re.I)
WIDTH_MM_RE = re.compile(r"(\d{2,3})\s*mm\b", re.I)
PRESET_WIDTHS = {"single-column": 90, "single column": 90,
                 "one-and-a-half-column": 125, "onehalf-column": 125,
                 "double-column": 180, "double column": 180,
                 "slide": 240, "poster": 320}


def _tokens(h):
    return [t for t in re.split(r"[^A-Za-z0-9]+", str(h).lower()) if t]


def _cell(v):
    if v is None:
        return ""
    return str(v).strip()


def _col_profile(t, h):
    """Classify one column: 'numeric', 'categorical', 'empty' or 'text'.

    Returns (role, distinct_values) where distinct_values are the distinct
    non-empty cell strings (capped) for categorical columns.
    """
    vals = [_cell(r.get(h)) for r in t.rows]
    nonempty = [v for v in vals if v]
    if not nonempty:
        return "empty", []
    nums = [dataio._to_float(v) for v in nonempty]
    if all(x is not None for x in nums):
        return "numeric", nums
    distinct = []
    for v in nonempty:
        if v not in distinct:
            distinct.append(v)
    if len(distinct) >= 2 and len(distinct) < max(4, len(vals)):
        return "categorical", distinct
    return "text", distinct


def _meta_role(h):
    """Map a numeric column header to its statistics role, or None."""
    toks = set(_tokens(h))
    if toks & ERR_TOKENS:
        return "err"
    if toks & SIG_TOKENS:
        return "sig"
    if toks & COUNT_TOKENS:
        return "count"
    if toks & BOUND_TOKENS:
        return "bound"
    return None


def _is_index_col(t, h):
    """True for a leading 1..N row-index column (not a data dimension)."""
    if set(_tokens(h)) & DOSE_TOKENS:
        return False  # a numeric axis named like a dose/time axis is data
    vals = [_cell(r.get(h)) for r in t.rows]
    nonempty = [v for v in vals if v]
    if len(nonempty) != len(t.rows) or not nonempty:
        return False
    nums = [dataio._to_float(v) for v in nonempty]
    if any(x is None for x in nums):
        return False
    ints = [x for x in nums if float(x).is_integer()]
    if len(ints) != len(nums):
        return False
    ordered = sorted(int(x) for x in ints)
    return ordered == list(range(ordered[0], ordered[0] + len(ordered)))


def _valueish(h):
    return bool(set(_tokens(h)) & VALUEISH)


def _axis_like(vals):
    """True when a numeric column's values behave like a controlled axis.

    Replicated levels (a long table with replicates per level) always
    qualify.  A single-replicate column qualifies only when its values
    form a non-negative coarse ladder (integers or halves): dose/time
    axes look like that, while measurement columns that merely carry a
    time-like header (a wide matrix headed "Time 0", "Day 3") do not.
    """
    nums = [v for v in vals if v is not None]
    if not nums:
        return False
    distinct = sorted(set(nums))
    if len(distinct) < len(nums):
        return True  # repeated levels: replicate rows of a dose/time axis
    if len(distinct) < 2:
        return False
    if any(v < 0 for v in distinct):
        return False
    return (all(float(v).is_integer() for v in distinct)
            or all(abs(v * 2 - round(v * 2)) < 1e-9 for v in distinct))


def _fmt_vals(nums, cap=4):
    out = []
    for v in nums[:cap]:
        out.append(("%g" % v) if isinstance(v, float) else str(v))
    return ",".join(out) + ("..." if len(nums) > cap else "")


# workorder hints ------------------------------------------------------------

def collect_hints(inp, case):
    """Scan the case contract and every workorder-ish file for the figure
    kind, export formats and print size the workorder asks for."""
    parts = []
    for k in ("title", "description", "task", "workorder", "instructions"):
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            parts.append(v)
    files = []
    for fn in ("task.md", "workorder.md", "WORKORDER.md", "case.json"):
        p = os.path.join(inp, fn)
        if os.path.isfile(p):
            files.append(p)
    for pat in ("*workorder*.json", "artifacts/*.json"):
        files.extend(sorted(glob.glob(os.path.join(inp, pat))))
    text = "\n".join(parts)
    for p in files:
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                text += "\n" + f.read(200000)
        except OSError:
            continue
    hints = {
        "text": text,
        "want_heat": bool(HEAT_RE.search(text)),
        "want_box": bool(BOX_RE.search(text)),
        "want_bar": bool(BAR_RE.search(text)),
        "want_line": bool(LINE_RE.search(text)),
        "want_scatter": bool(SCATTER_RE.search(text)),
        "want_diagram": bool(DIAGRAM_RE.search(text)),
        "formats": None,
        "width_mm": None,
    }
    fmts = [f for f, pat in (("svg", r"\bsvg\b"), ("png", r"\bpng\b"),
                             ("pdf", r"\bpdf\b"),
                             ("tiff", r"\btiff?\b"))
            if re.search(pat, text, re.I)]
    if fmts:
        hints["formats"] = fmts
    m = WIDTH_MM_RE.search(text)
    if m:
        w = float(m.group(1))
        if 40 <= w <= 400:
            hints["width_mm"] = w
    else:
        low = text.lower()
        for name, w in PRESET_WIDTHS.items():
            if name in low:
                hints["width_mm"] = w
                break
    return hints


# per-table classification ---------------------------------------------------

def _classify(t, name, hints):
    """Return (chart_fields, decisions, warnings) for one table.

    chart_fields is the dict of spec keys for the panel (without id/data)
    or None when the table shape is not recognised.
    """
    dec, warn = [], []
    if not t.headers or not t.rows:
        return None, dec, ["table %r skipped: no header row or no data rows" % name]

    headers = list(t.headers)
    profiles = {}
    for h in headers:
        role, info = _col_profile(t, h)
        profiles[h] = (role, info)
    shape = "rows=%d cols=%s" % (len(t.rows), headers)
    dec.append("table %r: %s" % (name, shape))
    for h in headers:
        role, info = profiles[h]
        if role == "numeric":
            dec.append("  col %r: numeric, %s" % (h, _fmt_vals(info)))
        elif role == "categorical":
            dec.append("  col %r: categorical (%d distinct: %s)"
                       % (h, len(info), ", ".join(info[:5])
                          + ("..." if len(info) > 5 else "")))
        else:
            dec.append("  col %r: %s" % (h, role))

    # drop a leading row-index column from the dimension candidates
    idx_col = None
    if headers and _is_index_col(t, headers[0]):
        idx_col = headers[0]
        dec.append("  col %r treated as a row index, not a dimension" % idx_col)
    dims = [h for h in headers if h != idx_col]
    cats = [h for h in dims if profiles[h][0] == "categorical"]
    nums = [h for h in dims if profiles[h][0] == "numeric"]
    meta = {h: _meta_role(h) for h in nums}
    val_cols = [h for h in nums if meta[h] is None]
    err_cols = [h for h in nums if meta[h] == "err"]
    sig_cols = [h for h in nums if meta[h] == "sig"]
    # significance markers are often stored as text (**, ns, p<0.05)
    for h in dims:
        if h == idx_col or h in val_cols or h in sig_cols:
            continue
        if set(_tokens(h)) & SIG_TOKENS:
            sig_cols.append(h)
    count_cols = [h for h in nums if meta[h] == "count"]
    bound_cols = [h for h in nums if meta[h] == "bound"]

    # a wide matrix labels its rows in the first column; those labels are
    # unique per row, so the column profiles as text rather than categorical
    # - accept a leading short-text column as the matrix label when every
    # other dimension column is numeric (v1.8.9)
    matrix_label = None
    if (not cats and dims and dims[0] == headers[0]
            and profiles[headers[0]][0] == "text"
            and all(profiles[h][0] == "numeric" for h in dims if h != headers[0])):
        lens = [len(_cell(r.get(headers[0]))) for r in t.rows
                if _cell(r.get(headers[0]))]
        if lens and max(lens) <= 32:
            matrix_label = headers[0]
    heat_x = cats[0] if len(cats) == 1 else matrix_label

    # the workorder text wins for figure kind: an explicit scatter request
    # (with no competing kind request) steers compatible shapes to scatter
    want_scatter = bool(hints.get("want_scatter"))
    scatter_ok = (want_scatter and not hints.get("want_heat")
                  and not hints.get("want_box") and not hints.get("want_bar"))

    # 1. wide matrix -> heat ----------------------------------------------
    # A numeric column that matches the dose/time vocabulary marks a
    # dose-response / time-course table, never a wide comparison matrix, so a
    # "heatmap" mention in the workorder must not hijack it into a heat panel
    # (v1.8.8); such a table falls through to the line branch below.
    dose_axis_col = None
    for h in nums:
        if (meta[h] is None and (set(_tokens(h)) & DOSE_TOKENS)
                and _axis_like(profiles[h][1])):
            dose_axis_col = h
            break

    wants = hints.get("want_heat")
    matrix_ok = (heat_x is not None and len(val_cols) >= 2
                 and len(t.rows) >= 3
                 and not err_cols and not sig_cols and not count_cols)
    if wants and matrix_ok and dose_axis_col is None:
        x, ys = heat_x, val_cols
        dec.append("chart: heat x=%s wide_y=%s (workorder asks for a heatmap)"
                   % (x, ",".join(ys)))
        return {"type": "heat", "x": x, "wide_y": ",".join(ys)}, dec, warn
    if (not wants and dose_axis_col is None and heat_x is not None
            and len(val_cols) >= 2
            and len(t.rows) >= 3 and not err_cols and not sig_cols
            and not count_cols
            and not any(_valueish(h) for h in val_cols)
            and max(len(profiles[h][1]) for h in val_cols) <= 12):
        x, ys = heat_x, val_cols
        dec.append("chart: heat x=%s wide_y=%s (wide matrix: one label column "
                   "and %d condition columns, no value/error/significance "
                   "columns)" % (x, ",".join(ys), len(ys)))
        return {"type": "heat", "x": x, "wide_y": ",".join(ys)}, dec, warn

    # 2. dose-response / time course -> line -------------------------------
    dose_x = None
    for h in dims:
        if profiles[h][0] == "numeric" and meta[h] is None:
            if (set(_tokens(h)) & DOSE_TOKENS
                    and _axis_like(profiles[h][1])):
                dose_x = h
                break
    y_for_line = None
    for h in val_cols:
        if h != dose_x:
            y_for_line = h
            break
    if dose_x is not None and y_for_line is not None:
        if scatter_ok and not cats and len(t.rows) >= 4:
            dec.append("chart: scatter x=%s y=%s (the workorder asks for a "
                       "scatter; a numeric axis column with one value column "
                       "reads as a scatter)" % (dose_x, y_for_line))
            return {"type": "scatter", "x": dose_x, "y": y_for_line}, dec, warn
        xvals = profiles[dose_x][1]
        reps = len(xvals) > len(set(xvals))
        chart = {"type": "line", "x": dose_x, "y": y_for_line}
        if err_cols:
            chart["error"] = err_cols[0]
        elif reps:
            chart["agg"] = "mean"
            chart["error"] = "sd"
            n = _uniform_group_size(t, dose_x)
            if n and n >= 3:
                chart["n"] = n
        if hints.get("want_line") is False and not reps:
            pass  # a plain line is still the honest read of a dose axis
        dec.append("chart: line x=%s y=%s%s (numeric x column matches dose/time "
                   "vocabulary%s)" % (dose_x, y_for_line,
                   (", error=" + chart.get("error", "")) if chart.get("error") else "",
                   ", replicates aggregated" if reps else ""))
        return chart, dec, warn

    # 2b. workorder asks for a scatter and the table carries one categorical
    # grouping column plus two or more numeric measures -> scatter ---------
    if (scatter_ok and len(cats) == 1 and len(val_cols) >= 2
            and len(t.rows) >= 4):
        x, y = val_cols[0], val_cols[1]
        if len(val_cols) > 2:
            warn.append("table %r: %d numeric columns; the scatter uses %r "
                        "vs %r - check the decision report"
                        % (name, len(val_cols), x, y))
        if err_cols:
            warn.append("table %r: error column(s) %s are not drawn on a "
                        "scatter" % (name, ", ".join(err_cols)))
        dec.append("chart: scatter x=%s y=%s series=%s (the workorder asks "
                   "for a scatter; one categorical grouping column and %d "
                   "numeric columns)" % (x, y, cats[0], len(val_cols)))
        return {"type": "scatter", "x": x, "y": y, "series": cats[0]}, dec, warn

    # 3. grouped replicates -> box, or precomputed-error bar ---------------
    if cats and val_cols:
        x = cats[0]
        y = val_cols[0]
        if len(val_cols) > 1:
            warn.append("table %r: several numeric columns (%s); plotted %r "
                        "only - check the decision report" % (name, ", ".join(val_cols), y))
        xvals = [_cell(r.get(x)) for r in t.rows]
        groups = {}
        for v in xvals:
            if v:
                groups[v] = groups.get(v, 0) + 1
        max_rep = max(groups.values()) if groups else 0
        # a second categorical column that varies inside groups names series
        series = None
        for c in cats[1:]:
            if len(set(_cell(r.get(c)) for r in t.rows if _cell(r.get(x)))) >= 2:
                series = c
                break
        want_box = bool(hints.get("want_box"))
        want_bar = bool(hints.get("want_bar"))
        # the workorder wins for figure kind: an explicit bar request that
        # does not also ask for boxes draws aggregated bars even when
        # categories repeat 3+ times; without an explicit request, 3+
        # repeats read as box territory (raw replicates, Tukey statistics)
        if ((max_rep >= 3 and not (want_bar and not want_box))
                or (want_box and max_rep >= 2)):
            chart = {"type": "box", "x": x, "y": y}
            if series:
                chart["series"] = series
            n = _uniform_group_size(t, x, series)
            if n and n >= 3:
                chart["n"] = n
            dec.append("chart: box x=%s y=%s%s (categories repeat up to %d "
                       "times: Tukey box from raw replicates)"
                       % (x, y, (", series=" + series) if series else "", max_rep))
            return chart, dec, warn
        if want_box and max_rep < 2:
            warn.append("table %r: the workorder asks for box but no category "
                        "repeats; a box needs replicates - drawing a bar "
                        "instead" % name)
        if max_rep == 2 or want_bar:
            chart = {"type": "bar", "x": x, "y": y, "agg": "mean",
                     "values": True}
            if err_cols:
                chart["error"] = err_cols[0]
            elif max_rep >= 2:
                chart["error"] = "sd"
            if sig_cols:
                chart["sig"] = sig_cols[0]
            n = _uniform_group_size(t, x)
            if n and n >= 2:
                chart["n"] = n
            dec.append("chart: bar x=%s y=%s agg=mean%s%s (categories repeat "
                       "%d times; mean +- computed sd shown)"
                       % (x, y, (", error=" + chart.get("error", "")) if chart.get("error") else "",
                          (", sig=" + chart["sig"]) if chart.get("sig") else "", max_rep))
            return chart, dec, warn
        if err_cols and max_rep == 1:
            chart = {"type": "bar", "x": x, "y": y, "values": True,
                     "error": err_cols[0]}
            if sig_cols:
                chart["sig"] = sig_cols[0]
            if len(bound_cols) >= 2:
                chart["low"], chart["high"] = bound_cols[0], bound_cols[1]
                chart.pop("error", None)
            dec.append("chart: bar x=%s y=%s error=%s%s (one row per category, "
                       "precomputed error column)"
                       % (x, y, err_cols[0],
                          (", sig=" + chart["sig"]) if chart.get("sig") else ""))
            return chart, dec, warn
        if len(bound_cols) >= 2 and max_rep == 1:
            chart = {"type": "bar", "x": x, "y": y, "values": True,
                     "low": bound_cols[0], "high": bound_cols[1]}
            if sig_cols:
                chart["sig"] = sig_cols[0]
            dec.append("chart: bar x=%s y=%s low/high=%s/%s (interval endpoints "
                       "given as columns)" % (x, y, bound_cols[0], bound_cols[1]))
            return chart, dec, warn
        # 4. simple category series -> bar ---------------------------------
        chart = {"type": "bar", "x": x, "y": y, "values": True}
        if err_cols:
            chart["error"] = err_cols[0]
        if sig_cols:
            chart["sig"] = sig_cols[0]
        if hints.get("want_scatter") or (hints.get("want_line") and not series):
            dec.append("note: workorder mentions scatter/line but the table is "
                       "one value per category; drawing a bar")
        dec.append("chart: bar x=%s y=%s%s%s (categorical x, one numeric value "
                   "column)" % (x, y,
                                (", error=" + chart.get("error", "")) if chart.get("error") else "",
                                (", sig=" + chart["sig"]) if chart.get("sig") else ""))
        return chart, dec, warn

    # 5. numeric dimensions, no categorical groups -> scatter --------------
    if not cats and len(t.rows) >= 4 and (
            len(val_cols) == 2 or (want_scatter and len(val_cols) >= 3)):
        x, y = val_cols[0], val_cols[1]
        if len(val_cols) > 2:
            warn.append("table %r: %d numeric columns; the scatter uses %r "
                        "vs %r - check the decision report"
                        % (name, len(val_cols), x, y))
        dec.append("chart: scatter x=%s y=%s (%d numeric columns, no "
                   "categorical grouping)" % (x, y, len(val_cols)))
        return {"type": "scatter", "x": x, "y": y}, dec, warn

    warn.append("table %r skipped: no chart shape recognised from the column "
                "roles above; write the spec by hand if this table matters" % name)
    return None, dec, warn


def _uniform_group_size(t, x, series=None):
    """Replicates per category (or per category x series value) when every
    group has the same count."""
    groups = {}
    for r in t.rows:
        v = _cell(r.get(x))
        if not v:
            continue
        key = (v, _cell(r.get(series))) if series else v
        groups[key] = groups.get(key, 0) + 1
    if not groups:
        return None
    sizes = set(groups.values())
    return next(iter(sizes)) if len(sizes) == 1 else None


# top-level inference ---------------------------------------------------------

MAX_PANELS = 4


def infer(tables, hints):
    """Build the whole figure spec.  Returns (spec|None, decisions, warnings)."""
    dec, warn = [], []
    dec.append("auto inference from %d readable table(s)" %
               sum(1 for n in tables if not n.isdigit()))
    if hints.get("want_diagram"):
        warn.append("the workorder mentions a diagram/schematic; auto inference "
                    "covers charts only - write the diagram spec by hand "
                    "(references/spec-format.md, the rels command helps)")
    charts = []
    letters = "abcdef"
    for name in sorted(tables):
        if name.isdigit():
            continue
        if len(charts) >= MAX_PANELS:
            warn.append("table %r not plotted: the %d-panel cap is reached; "
                        "edit the spec to reorder panels" % (name, MAX_PANELS))
            continue
        t = tables[name]
        try:
            fields, tdec, twarn = _classify(t, name, hints)
        except Exception as e:  # a weird table must never kill the run
            fields, tdec, twarn = None, [], ["table %r skipped: classifier "
                                             "error %s" % (name, e)]
        dec.extend(tdec)
        warn.extend(twarn)
        if fields is None:
            continue
        chart = {"id": letters[len(charts)]}
        chart.update(fields)
        chart["data"] = "D:%s" % name
        chart["title"] = name
        charts.append(chart)
    if not charts:
        return None, dec, warn + ["AUTO_NO_SPEC: no readable table could be "
                                  "classified; the figure cannot be grounded "
                                  "automatically"]
    fig = {"columns": 2 if len(charts) >= 2 else 1}
    if hints.get("width_mm"):
        fig["width_mm"] = hints["width_mm"]
    spec = {"figure": fig, "charts": charts,
            "output": {"stem": "figure",
                       "formats": hints.get("formats") or ["svg", "png", "pdf"]}}
    dec.append("figure: %d panel(s), columns=%d, formats=%s, width_mm=%s"
               % (len(charts), fig["columns"],
                  ",".join(spec["output"]["formats"]),
                  hints.get("width_mm") or "auto"))
    return spec, dec, warn
