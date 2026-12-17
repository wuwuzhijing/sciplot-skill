"""Chart layout engine for sciplot.

Turns chart spec blocks + source tables into scene elements. Every mark
carries the source cell it came from (src anchor) and its value, so the
read-back verifier can invert the drawn axes and compare with the table.

Layout model: scene pixels at 96 px/inch. Font sizes are stored in pt
(1 pt = 4/3 px) and the print-width scale is applied at export time.
"""
from __future__ import annotations

import json
import math
import os
import re
import zlib

import dataio
import fonts
import scene

# Paul Tol "bright" qualitative palette (colour-blind safe).
PALETTE = ["#4477AA", "#EE6677", "#228833", "#CCBB44", "#66CCEE", "#AA3377", "#BBBBBB"]
BAR_COLOR = "#4477AA"
AXIS_COLOR = "#111111"
GRID_COLOR = "#DDDDDD"
TEXT_COLOR = "#111111"
MUTED_COLOR = "#444444"

# Colormaps: list of (t, r, g, b) anchors, linear interpolation.
_VIRIDIS = [(0.0, 68, 1, 84), (0.25, 59, 82, 139), (0.5, 33, 145, 140),
            (0.75, 94, 201, 98), (1.0, 253, 231, 37)]
_COOLWARM = [(0.0, 59, 76, 192), (0.5, 221, 221, 221), (1.0, 180, 4, 38)]
_GRAY = [(0.0, 255, 255, 255), (1.0, 20, 20, 20)]
_COLORMAPS = {"viridis": _VIRIDIS, "coolwarm": _COOLWARM, "gray": _GRAY,
              "grays": _GRAY, "sequential": _VIRIDIS, "diverging": _COOLWARM}


def colormap(name, t):
    anchors = _COLORMAPS.get((name or "viridis").lower(), _VIRIDIS)
    t = max(0.0, min(1.0, t))
    for i in range(len(anchors) - 1):
        t0, r0, g0, b0 = anchors[i]
        t1, r1, g1, b1 = anchors[i + 1]
        if t0 <= t <= t1:
            f = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
            return "#%02x%02x%02x" % (round(r0 + (r1 - r0) * f),
                                       round(g0 + (g1 - g0) * f),
                                       round(b0 + (b1 - b0) * f))
    return "#%02x%02x%02x" % anchors[-1][1:]


def fmt_num(v, orig=None, sig_digits=4):
    """Format a number for labels: prefer the source cell's own text."""
    if orig is not None and not isinstance(orig, float):
        s = str(orig).strip()
        if s and dataio._to_float(s) is not None:
            return s
    if v is None:
        return ""
    s = ("%.*g" % (sig_digits, v))
    if "e" in s or "E" in s:
        s = ("%f" % v)
    s = s.rstrip("0").rstrip(".") if "." in s else s
    return s if s else "0"


# ------------------------------------------------------------------ scales

def nice_step(span, target=5):
    if span <= 0:
        return 1.0
    raw = span / max(target, 1)
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1.0, 2.0, 2.5, 5.0, 10.0):
        if raw <= m * mag + 1e-12:
            return m * mag
    return 10.0 * mag


def nice_ticks(lo, hi, target=5):
    """Return (ticks, lo2, hi2) with nice bounds covering [lo, hi]."""
    if lo is None or hi is None:
        return ([0.0], 0.0, 1.0)
    if hi < lo:
        lo, hi = hi, lo
    if hi == lo:
        if hi == 0:
            return ([0.0, 1.0], 0.0, 1.0)
        pad = abs(hi) * 0.05
        lo, hi = lo - pad, hi + pad
    step = nice_step(hi - lo, target)
    start = math.floor(lo / step) * step
    end = math.ceil(hi / step) * step
    n = int(round((end - start) / step))
    ticks = [start + i * step for i in range(n + 1)]
    ticks = [0.0 if abs(t) < step * 1e-9 else t for t in ticks]
    return (ticks, start, end)


def tick_decimals(step):
    if step >= 1:
        return 0
    return max(0, min(6, -int(math.floor(math.log10(step))) + (0 if abs(step * 10 ** 6 % 1) < 1e-6 else 0)))


def fmt_tick(v, step):
    if abs(v) < 1e-12:
        return "0"
    if step >= 1:
        s = "%.0f" % v
    else:
        dec = max(0, min(8, int(math.ceil(-math.log10(step))) + 1))
        s = "%.*f" % (dec, v)
        s = s.rstrip("0").rstrip(".")
    if abs(v) >= 1e5 or (abs(v) < 1e-4 and v != 0):
        s = "%.3g" % v
    return s.replace("-", "\u2212")


class LinearScale:
    kind = "linear"

    def __init__(self, lo, hi, px0, px1):
        self.lo, self.hi = lo, hi
        self.px0, self.px1 = px0, px1  # px at lo, px at hi

    def __call__(self, v):
        if self.hi == self.lo:
            return self.px0
        f = (v - self.lo) / (self.hi - self.lo)
        return self.px0 + f * (self.px1 - self.px0)

    def invert(self, px):
        if self.px1 == self.px0:
            return self.lo
        return self.lo + (px - self.px0) / (self.px1 - self.px0) * (self.hi - self.lo)


class LogScale:
    kind = "log"

    def __init__(self, lo, hi, px0, px1):
        self.lo, self.hi = lo, hi  # positive
        self.llo, self.lhi = math.log10(lo), math.log10(hi)
        self.px0, self.px1 = px0, px1

    def __call__(self, v):
        if v <= 0:
            return self.px0
        f = (math.log10(v) - self.llo) / (self.lhi - self.llo)
        return self.px0 + f * (self.px1 - self.px0)

    def invert(self, px):
        if self.px1 == self.px0:
            return self.lo
        f = (px - self.px0) / (self.px1 - self.px0)
        return 10 ** (self.llo + f * (self.lhi - self.llo))


# ------------------------------------------------------------------ issues

class Issues:
    def __init__(self):
        self.items = []

    def add(self, level, code, where, msg):
        self.items.append({"level": level, "code": code, "where": str(where), "msg": str(msg)})

    def error(self, code, where, msg):
        self.add("error", code, where, msg)

    def warn(self, code, where, msg):
        self.add("warn", code, where, msg)

    def info(self, code, where, msg):
        self.add("info", code, where, msg)

    def has(self, level=None):
        return [i for i in self.items if level is None or i["level"] == level]


# ------------------------------------------------------------------ data prep

def resolve_chart_block(block, resolver, issues):
    """Resolve a chart spec block against source tables.

    Returns a ChartData dict; raises ValueError on block-level problems
    (such panels are not drawn and the error is reported).
    """
    cid = str(block.get("id") or "a")
    ctype = str(block.get("type") or "bar").lower()
    if ctype not in ("bar", "line", "scatter", "heat", "box"):
        raise ValueError("chart %s: unsupported type %r (bar|line|scatter|heat|box)" % (cid, ctype))
    tref = str(block.get("data") or "").strip()
    if not tref:
        raise ValueError("chart %s: missing 'data' table anchor" % cid)
    if tref.upper().startswith("D:"):
        tref = tref[2:]
    t = resolver.find_table(tref)
    block = dict(block)
    block["_table_name"] = t.name
    if block.get("ack"):
        issues.warn("ACKNOWLEDGED", "chart %s" % cid,
                    "acknowledged deliberate choice: %s" % block.get("ack"))

    xref = block.get("x")
    if not xref:
        raise ValueError("chart %s: missing 'x' column" % cid)
    xcol = t.col(xref)
    block["_xcol"] = xcol

    cd = {"id": cid, "type": ctype, "table": t, "xcol": xcol, "block": block}

    # ---- source-reported missing codes (e.g. "ND", "n.m.") ----------------
    mcodes = block.get("missing_codes")
    if isinstance(mcodes, str):
        mcodes = [c.strip() for c in re.split(r"[,;]", mcodes) if c.strip()]
    block["_mcodes"] = {str(c).strip() for c in (mcodes or [])}
    msrc = block.get("missing_source")
    if block["_mcodes"] and msrc:
        try:
            resolver.resolve(str(msrc))
        except Exception as e:
            issues.warn("MISSING_SOURCE_UNRESOLVED", "chart %s" % cid,
                        "missing_source anchor %r did not resolve (%s); the code "
                        "handling still applies but the citation is unverified"
                        % (msrc, e))
    elif block["_mcodes"]:
        issues.warn("MISSING_SOURCE_ADVISORY", "chart %s" % cid,
                    "missing_codes %s in use without missing_source; cite the "
                    "source sentence defining the code (T:file#pN:\"quote\")"
                    % sorted(block["_mcodes"]))

    if ctype == "heat":
        _resolve_heat(cd, block, t)
        _apply_heat_orders(cd, block, issues)
        return cd

    # ---- series definition ------------------------------------------------
    wide_y = block.get("wide_y") or block.get("wide-y")
    if isinstance(wide_y, str):
        wide_y = [w.strip() for w in re.split(r"[,;]", wide_y) if w.strip()]
    sref = block.get("series")
    yref = block.get("y")

    if wide_y:
        if sref:
            raise ValueError("chart %s: 'series' cannot combine with 'wide_y'" % cid)
        if not yref:
            raise ValueError("chart %s: wide format needs 'y' to name the value columns" % cid)
        # 'y' may be a list-like string of columns for wide tables
        cols = wide_y if isinstance(wide_y, list) else [yref]
        if isinstance(yref, str) and not wide_y:
            cols = [w.strip() for w in re.split(r"[,;]", yref) if w.strip()]
        series = []  # (sname, ycol)
        for w in cols:
            c = t.col(w)
            series.append((t.display_of(c), c))
        cd["scol"] = None
    elif sref:
        scol = t.col(sref)
        ycol = t.col(yref) if yref else None
        if ycol is None:
            raise ValueError("chart %s: long format needs 'y' value column" % cid)
        seen = []
        for r in t.rows:
            s = str(r.get(scol, "")).strip()
            if s and s not in seen:
                seen.append(s)
        if not seen:
            raise ValueError("chart %s: series column %r has no values" % (cid, sref))
        series = [(s, ycol, scol) for s in seen]  # (sname, ycol, scol)
        cd["scol"] = scol
    else:
        if not yref:
            raise ValueError("chart %s: missing 'y' column" % cid)
        series = [(None, t.col(yref), None)]
        cd["scol"] = None
    cd["series"] = series
    block["_ycols"] = [s[1] for s in series]

    # ---- error column resolution ------------------------------------------
    # 'error' may name a column holding precomputed errors (e.g. a column
    # literally headed "SD") or a kind keyword (sd/sem/ci95) to compute from
    # replicates. A real column always wins over the keyword reading.
    eref = block.get("error")
    ecol = None
    computed_err_kind = None
    if isinstance(eref, str) and eref.strip():
        eref = eref.strip()
        try:
            ecol = t.col(eref)
        except dataio.TableError:
            low = eref.lower()
            if low in ("sd", "sem", "se", "ci95", "ci", "range"):
                computed_err_kind = "sem" if low in ("sem", "se") else (
                    "ci95" if low in ("ci95", "ci") else low)
            else:
                raise ValueError("chart %s: error column %r not found in table %s"
                                 % (cid, eref, t.name))
    block["_ecol"] = ecol
    block["_computed_err_kind"] = computed_err_kind
    ekind = str(block.get("error_kind") or "").lower()
    if not ekind:
        if computed_err_kind:
            ekind = computed_err_kind
        elif ecol:
            low = ecol.lower()
            if "sem" in low or re.search(r"\bse\b", low):
                ekind = "sem"
            elif "sd" in low or "stdev" in low or "std" in low:
                ekind = "sd"
            elif "ci" in low:
                ekind = "ci95"
    block["_ekind"] = ekind

    # ---- reported interval endpoints (low/high) ------------------------------
    # Some tables report per-row lower/upper bounds (e.g. 95%% CI endpoints)
    # instead of a mean+error.  'low' and 'high' name those columns; when
    # present they define the drawn error bar and the y-range directly.
    lref = block.get("low")
    href = block.get("high")
    lcol = hcol = None
    if (lref is None) != (href is None):
        raise ValueError("chart %s: 'low' and 'high' must be given together" % cid)
    if lref:
        try:
            lcol = t.col(lref)
            hcol = t.col(href)
        except dataio.TableError as e:
            raise ValueError("chart %s: low/high column not found in table %s (%s)"
                             % (cid, t.name, e))
    if (lcol or hcol) and ctype == "heat":
        issues.warn("LOWHIGH_IGNORED", "chart %s" % cid,
                    "heat charts ignore low/high interval columns")
    block["_lcol"] = lcol
    block["_hcol"] = hcol

    # ---- gather records ----------------------------------------------------
    # groups[(xkey, sname)] = list of records
    groups = {}
    order_seen = []
    x_is_num = True
    for rnum, r in enumerate(t.rows, 1):
        xraw = r.get(xcol)
        xkey = _xkey(xraw)
        if xkey is None:
            issues.warn("MISSING_X", "chart %s row %d" % (cid, rnum),
                        "row skipped: empty x cell (%r)" % (xraw,))
            continue
        if not isinstance(xkey, (int, float)):
            x_is_num = False
        # determine series name for this row
        if cd["scol"] is not None:
            sname = str(r.get(cd["scol"], "")).strip() or None
            if sname is None:
                issues.warn("MISSING_SERIES", "chart %s row %d" % (cid, rnum),
                            "row skipped: empty series cell")
                continue
            ycol = series[0][1]
        elif len(series) == 1 and series[0][0] is None:
            sname = None
            ycol = series[0][1]
        else:
            # wide: one record per value column
            sname = None
            ycol = None
        ycols_for_row = [s[1] for s in series] if (cd["scol"] is None and series[0][0] is not None) else [ycol]
        for yc in ycols_for_row:
            if cd["scol"] is None and series[0][0] is not None:
                # wide format: sname is the column display name
                disp = [s[0] for s in series if s[1] == yc]
                sname = disp[0] if disp else str(yc)
            yraw = r.get(yc)
            ystr = str(yraw).strip() if yraw is not None else ""
            mcode = ystr if (ystr and ystr in block.get("_mcodes", ())) else None
            yval = None if mcode is not None else dataio._to_float(yraw)
            errval = errorig = None
            if ecol:
                errorig = r.get(ecol)
                errval = dataio._to_float(errorig)
            sigval = sigcell = None
            if block.get("sig"):
                try:
                    sigcol = t.col(block["sig"])
                    sv = r.get(sigcol)
                    if sv is not None and str(sv).strip():
                        sigval = str(sv).strip()
                        sigcell = "D:%s#r%d%s" % (t.name, rnum, _cellref(sigcol))
                except dataio.TableError:
                    issues.warn("SIG_COLUMN_NOT_FOUND", "chart %s" % cid,
                                "significance column %r not found" % block.get("sig"))
            errsrc = None
            if ecol and errval is not None:
                errsrc = "D:%s#r%d%s" % (t.name, rnum, _cellref(ecol))
            loral = hiraw = None
            loval = hival = losrc = hisrc = None
            if lcol:
                loral = r.get(lcol)
                hiraw = r.get(hcol)
                loval = dataio._to_float(loral)
                hival = dataio._to_float(hiraw)
                if loval is not None:
                    losrc = "D:%s#r%d%s" % (t.name, rnum, _cellref(lcol))
                if hival is not None:
                    hisrc = "D:%s#r%d%s" % (t.name, rnum, _cellref(hcol))
                if (loval is None) != (hival is None):
                    issues.warn("INTERVAL_PARTIAL", "chart %s row %d" % (cid, rnum),
                                "only one of low/high is numeric (low=%r high=%r)"
                                % (loral, hiraw))
            rec = {"row": rnum, "y": yval, "yraw": yraw, "err": errval, "errraw": errorig,
                   "errsrc": errsrc, "mcode": mcode, "lo": loval, "hi": hival,
                   "losrc": losrc, "hisrc": hisrc,
                   "sig": sigval, "sigsrc": sigcell, "rowdata": r, "ycol": yc}
            key = (xkey, sname)
            groups.setdefault(key, []).append(rec)
            if xkey not in order_seen:
                order_seen.append(xkey)

    cd["x_is_num"] = bool(x_is_num and ctype in ("line", "scatter"))
    cd["groups"] = groups

    # ---- category order ----------------------------------------------------
    order = block.get("order") or block.get("column_order")
    if order:
        if isinstance(order, str):
            order = [o.strip() for o in re.split(r"[,;]", order) if o.strip()]
        order = [(float(o) if _is_num_str(o) else o) for o in order]
        missing = [k for k in order_seen if k not in order]
        extra = [o for o in order if o not in order_seen]
        if missing:
            issues.warn("ORDER_MISSING", "chart %s" % cid,
                        "categories in data but not in order (appended): %s" % missing[:5])
        if extra:
            issues.warn("ORDER_EXTRA", "chart %s" % cid,
                        "order entries not present in data: %s" % extra[:5])
        cd["order"] = list(order) + [k for k in order_seen if k not in order]
    else:
        cd["order"] = list(order_seen)
    if cd["x_is_num"]:
        cd["order"] = sorted(cd["order"], key=_sortkey)

    # ---- build marks ---------------------------------------------------------
    agg = str(block.get("agg") or "").lower()
    sample_col = t.col(block["sample"]) if block.get("sample") else None
    snames = [s[0] for s in series]
    marks = []
    for xkey in cd["order"]:
        for si, sname in enumerate(snames):
            recs = groups.get((xkey, sname))
            if not recs:
                continue
            if ctype == "box":
                marks.append(_box_mark(block, xkey, sname, si, recs))
                continue
            ycol = recs[0]["ycol"]
            # a scatter draws every source row as its own point: repeated
            # (x, series) coordinates overlap on the canvas instead of being
            # aggregated or rejected, the way a dot plot of raw observations
            # reads
            if len(recs) > 1 and ctype != "scatter":
                if agg != "mean":
                    raise ValueError(
                        "chart %s: duplicate rows for category %r series %r (rows %s). "
                        "Set agg: mean (optionally sample: <col>, error: sd|sem) to combine them."
                        % (cid, xkey, sname, [r["row"] for r in recs]))
                yvals = [r["y"] for r in recs if r["y"] is not None]
                if not yvals:
                    codes = sorted({r["mcode"] for r in recs if r.get("mcode")})
                    marks.append(_mk_mark(block, xkey, sname, si, None, None,
                                          [r["row"] for r in recs],
                                          missing_reason=(
                                              "all y cells are source-reported missing "
                                              "codes %s" % codes if codes
                                              else "all y cells empty/non-numeric")))
                    continue
                if sample_col:
                    by_sample = {}
                    for r in recs:
                        sv = str(r["rowdata"].get(sample_col, "")).strip()
                        if r["y"] is not None:
                            by_sample.setdefault(sv, []).append(r["y"])
                    sample_means = [sum(v) / len(v) for v in by_sample.values() if v]
                    ymean = sum(sample_means) / len(sample_means)
                    if computed_err_kind and sample_means:
                        if computed_err_kind == "sem":
                            err = _stdev(sample_means) / math.sqrt(len(sample_means)) if len(sample_means) > 1 else 0.0
                        else:
                            err = _stdev(sample_means) if len(sample_means) > 1 else 0.0
                    else:
                        err = None
                else:
                    ymean = sum(yvals) / len(yvals)
                    if computed_err_kind and len(yvals) > 1:
                        sd = _stdev(yvals)
                        err = sd / math.sqrt(len(yvals)) if computed_err_kind == "sem" else sd
                    else:
                        err = None
                sigval = sigcell = None
                for r in recs:
                    if r["sig"]:
                        sigval, sigcell = r["sig"], r["sigsrc"]
                        break
                los = [r["lo"] for r in recs if r.get("lo") is not None]
                his = [r["hi"] for r in recs if r.get("hi") is not None]
                if block.get("log") and ymean is not None and ymean <= 0:
                    issues.warn("LOG_DOMAIN", "chart %s" % cid,
                                "row skipped: a log axis cannot represent "
                                "aggregated y=%g (only positive values are "
                                "drawable)" % ymean)
                    marks.append(_mk_mark(block, xkey, sname, si, None, None,
                                          [r["row"] for r in recs], computed=True,
                                          missing=True,
                                          missing_reason="log axis cannot "
                                          "represent aggregated y=%g" % ymean))
                    continue
                mk = _mk_mark(block, xkey, sname, si, ymean, None,
                              [r["row"] for r in recs], computed=True,
                              err=err, err_kind=block.get("_ekind"),
                              errsrc=None,
                              lo=(sum(los) / len(los) if los else None),
                              hi=(sum(his) / len(his) if his else None),
                              sig=sigval, sigsrc=sigcell)
                mk["nvals"] = (len(sample_means)
                               if sample_col and sample_means else len(yvals))
                marks.append(mk)
                continue
            for r in (recs if ctype == "scatter" else recs[:1]):
                yv = r["y"]
                log_bad = False
                if block.get("log") and yv is not None and yv <= 0:
                    log_bad = True
                    issues.warn("LOG_DOMAIN", "chart %s row %d" % (cid, r["row"]),
                                "row skipped: a log axis cannot represent y=%g "
                                "(only positive values are drawable)" % yv)
                marks.append(_mk_mark(block, xkey, sname, si, yv, r["yraw"],
                                      [r["row"]], err=r["err"], err_kind=block.get("_ekind"),
                                      errsrc=r.get("errsrc"),
                                      lo=r.get("lo"), hi=r.get("hi"),
                                      losrc=r.get("losrc"), hisrc=r.get("hisrc"),
                                      sig=r["sig"], sigsrc=r["sigsrc"],
                                      missing=(yv is None or log_bad),
                                      missing_reason=("" if yv is not None and not log_bad
                                                      else ("log axis cannot represent y=%g" % yv
                                                            if log_bad else _mreason(r, block)))))
    cd["marks"] = marks
    return cd


def _cellref(colname):
    return "c" + str(colname)


def _mk_mark(block, xkey, sname, si, yval, yraw, rows, computed=False, err=None,
             err_kind=None, errsrc=None, sig=None, sigsrc=None, missing=False,
             missing_reason="", lo=None, hi=None, losrc=None, hisrc=None):
    tname = block.get("_table_name")
    ycol = block.get("_ycols", [None])[0]
    src = None
    if rows:
        if computed:
            src = "D:%s#r%d" % (tname, rows[0])
        else:
            src = "D:%s#r%d%s" % (tname, rows[0], _cellref(ycol)) if ycol else "D:%s#r%d" % (tname, rows[0])
    xsrc = None
    if rows and block.get("_xcol"):
        xsrc = "D:%s#r%d%s" % (tname, rows[0], _cellref(block["_xcol"]))
    return {
        "chart": block.get("id"), "series_idx": si, "series": sname, "x": xkey,
        "y": yval, "y_orig": (str(yraw).strip() if yraw is not None and str(yraw).strip()
                              else fmt_num(yval)),
        "err": err, "err_kind": err_kind, "err_src": errsrc,
        "lo": lo, "hi": hi, "lo_src": losrc, "hi_src": hisrc,
        "sig": sig, "sig_src": sigsrc,
        "src": src, "x_src": xsrc, "rows": rows, "computed": computed,
        "missing": missing, "missing_reason": missing_reason,
    }


def _mreason(r, block):
    """Honest reason why a mark was not drawn."""
    if r.get("mcode"):
        src = block.get("missing_source")
        return "source-reported missing code %r%s" % (
            r["mcode"], (" (defined at %s)" % src) if src else "")
    return "empty or non-numeric y cell %r" % (r.get("yraw"),)


def _quartiles(sorted_vals):
    """Linear-interpolation quartiles (numpy's default method)."""
    def q(p):
        n = len(sorted_vals)
        if n == 1:
            return sorted_vals[0]
        pos = p * (n - 1)
        lo = int(math.floor(pos))
        hi = min(lo + 1, n - 1)
        frac = pos - lo
        return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac
    return q(0.25), q(0.5), q(0.75)


def _box_mark(block, xkey, sname, si, recs):
    """Box-plot summary mark: Tukey quartiles from the group's raw values."""
    vals = [(r["y"], r["yraw"], r["row"]) for r in recs if r["y"] is not None]
    codes = sorted({r["mcode"] for r in recs if r.get("mcode")})
    if not vals:
        return _mk_mark(block, xkey, sname, si, None, None,
                        [r["row"] for r in recs],
                        missing=True,
                        missing_reason=("all y cells are source-reported missing "
                                        "codes %s" % codes if codes
                                        else "all y cells empty/non-numeric"))
    ys = sorted(v[0] for v in vals)
    q1, med, q3 = _quartiles(ys)
    iqr = q3 - q1
    lo_fence, hi_fence = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    inside = [v for v in vals if lo_fence <= v[0] <= hi_fence]
    wlo = min(v[0] for v in inside) if inside else q1
    whi = max(v[0] for v in inside) if inside else q3
    outs = [(v[0], v[1], v[2]) for v in vals
            if not (lo_fence <= v[0] <= hi_fence)]
    m = _mk_mark(block, xkey, sname, si, med, med,
                 [r["row"] for r in recs], computed=True, err=None,
                 errsrc=None)
    m["box"] = {"q1": q1, "med": med, "q3": q3, "wlo": wlo, "whi": whi,
                "outliers": outs, "n": len(ys),
                "note": ("box from %d replicates: q1=%s med=%s q3=%s, "
                         "whiskers %s..%s (1.5xIQR), %d outlier(s)"
                         % (len(ys), fmt_num(q1), fmt_num(med), fmt_num(q3),
                            fmt_num(wlo), fmt_num(whi), len(outs)))}
    return m


def _xkey(raw):
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s.lower() in dataio.MISSING_TOKENS:
        return None
    v = dataio._to_float(s)
    return v if v is not None else s


def _is_num_str(s):
    try:
        float(s)
        return True
    except Exception:
        return False


def _sortkey(k):
    return (0, k) if isinstance(k, (int, float)) else (1, str(k))


def _stdev(vals):
    n = len(vals)
    if n < 2:
        return 0.0
    m = sum(vals) / n
    return math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1))


def _apply_heat_orders(cd, block, issues):
    """order: move x categories to the front; column_order: move series up."""
    heat = cd["heat"]
    for key, lst, numeric in (("order", heat["x"], True),
                              ("column_order", heat["s"], False)):
        pref = block.get(key)
        if not pref:
            continue
        if isinstance(pref, str):
            pref = [p.strip() for p in re.split(r"[,;]", pref) if p.strip()]
        pref = list(pref)
        if numeric:
            pref = [(float(p) if _is_num_str(str(p)) else p) for p in pref]
        missing = [k for k in lst if k not in pref]
        extra = [p for p in pref if p not in lst]
        code = "ORDER" if key == "order" else "COLUMN_ORDER"
        if missing:
            issues.warn(code + "_MISSING", "chart %s" % cd["id"],
                        "labels in data but not in %s (appended): %s"
                        % (key, missing[:5]))
        if extra:
            issues.warn(code + "_EXTRA", "chart %s" % cd["id"],
                        "%s entries not present in data: %s" % (key, extra[:5]))
        lst[:] = [p for p in pref if p in lst] + [k for k in lst if k not in pref]
    cd["order"] = list(heat["x"])


def _resolve_heat(cd, block, t):
    xcol = cd["xcol"]
    yref = block.get("y")
    sref = block.get("series")
    wide_y = block.get("wide_y") or block.get("y")
    if sref:
        scol = t.col(sref)
        if not yref:
            raise ValueError("heat chart %s: needs 'y' value column with 'series'" % cd["id"])
        ycol = t.col(yref)
        cells = []
        xseen, sseen = [], []
        for rnum, r in enumerate(t.rows, 1):
            xk = _xkey(r.get(xcol))
            sk = str(r.get(scol, "")).strip()
            if xk is None or not sk:
                continue
            yraw_h = r.get(ycol)
            ystr_h = str(yraw_h).strip() if yraw_h is not None else ""
            mcode_h = (ystr_h if (ystr_h and ystr_h in block.get("_mcodes", ()))
                       else None)
            v = None if mcode_h is not None else dataio._to_float(yraw_h)
            if xk not in xseen:
                xseen.append(xk)
            if sk not in sseen:
                sseen.append(sk)
            cells.append({"x": xk, "s": sk, "v": v, "row": rnum,
                          "src": "D:%s#r%d%s" % (t.name, rnum, _cellref(ycol)),
                          "orig": r.get(ycol), "mcode": mcode_h})
        cd["heat"] = {"x": xseen, "s": sseen, "cells": cells, "long": True,
                      "ycol": ycol, "xcol": xcol,
                      "ylab": block.get("y_label") or "",
                      "yunit": t.unit_of(ycol)}
        cd["order"] = xseen
        cd["x_is_num"] = False
        cd["scol"] = scol
        block["_ycols"] = [ycol]
        cd["marks"] = []
        return
    # wide heat: y lists value columns, x = category column
    if isinstance(wide_y, str):
        wide_y = [w.strip() for w in re.split(r"[,;]", wide_y) if w.strip()]
    if not wide_y:
        raise ValueError("heat chart %s: needs 'series'+'y' (long) or 'y' column list (wide)" % cd["id"])
    cols = [t.col(w) for w in wide_y]
    snames = [t.display_of(c) for c in cols]
    cells = []
    xseen, sseen = [], list(snames)
    for rnum, r in enumerate(t.rows, 1):
        xk = _xkey(r.get(xcol))
        if xk is None:
            continue
        if xk not in xseen:
            xseen.append(xk)
        for c, sn in zip(cols, snames):
            yraw_w = r.get(c)
            ystr_w = str(yraw_w).strip() if yraw_w is not None else ""
            mcode_w = (ystr_w if (ystr_w and ystr_w in block.get("_mcodes", ()))
                       else None)
            v = None if mcode_w is not None else dataio._to_float(yraw_w)
            cells.append({"x": xk, "s": sn, "v": v, "row": rnum,
                          "src": "D:%s#r%d%s" % (t.name, rnum, _cellref(c)),
                          "orig": r.get(c), "mcode": mcode_w})
    cd["heat"] = {"x": xseen, "s": sseen, "cells": cells, "long": False,
                  "ycol": cols[0], "xcol": xcol,
                  "ylab": block.get("y_label") or "",
                  "yunit": t.unit_of(cols[0])}
    cd["order"] = xseen
    cd["x_is_num"] = False
    cd["scol"] = None
    block["_ycols"] = cols
    cd["marks"] = []

# ------------------------------------------------------------------ drawing

DEFAULT_STYLE = {
    "tick_pt": 7.0, "axislab_pt": 8.0, "letter_pt": 10.0, "title_pt": 9.0,
    "legend_pt": 7.0, "sig_pt": 7.5, "valuelab_pt": 6.5, "cbar_pt": 6.5,
    "axis_lw": 1.2, "tick_lw": 1.0, "mark_lw": 0.8, "err_lw": 1.0, "grid_lw": 0.6,
    "grid": False, "palette": PALETTE, "cmap": "viridis", "cmap_center": None,
    "min_font_pt": 6.0, "marker": "circle", "bar_max_w": 64.0,
}

STYLE_PRESETS = {
    "default": {},
    "compact": {"tick_pt": 6.5, "axislab_pt": 7.5, "letter_pt": 9.0, "title_pt": 8.5,
                "legend_pt": 6.5, "sig_pt": 7.0, "valuelab_pt": 6.0},
    "presentation": {"tick_pt": 8.5, "axislab_pt": 9.5, "letter_pt": 12.0, "title_pt": 11.0,
                     "legend_pt": 8.5, "sig_pt": 9.0, "valuelab_pt": 8.0,
                     "axis_lw": 1.6, "mark_lw": 1.1},
}


# Reusable print-width presets (figure.size_preset).  An explicit
# figure.width_mm always wins; the preset only names the common targets.
SIZE_PRESETS = {
    "single-column": 90.0,
    "onehalf-column": 125.0,
    "double-column": 180.0,
    "slide": 240.0,
    "poster": 320.0,
}

# User/team style templates shipped with the bundle: styles/<name>.json.
# A template is a JSON object of DEFAULT_STYLE keys ("_"-prefixed keys are
# comments); it overrides the built-in preset of the same name, and
# figure.style_overrides still win over everything.
_STYLES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "styles")


def style_names():
    """Built-in preset names plus every styles/<name>.json in the bundle."""
    names = list(STYLE_PRESETS)
    try:
        names += sorted(f[:-len(".json")] for f in os.listdir(_STYLES_DIR)
                        if f.endswith(".json"))
    except OSError:
        pass
    seen = []
    for nm in names:
        if nm not in seen:
            seen.append(nm)
    return seen


def _resolve_width_mm(figure_spec, w_px, issues):
    """figure.width_mm wins; then figure.size_preset; then the px layout."""
    w = figure_spec.get("width_mm")
    if w:
        return float(w)
    preset = figure_spec.get("size_preset")
    if preset:
        key = str(preset).strip().lower()
        if key in SIZE_PRESETS:
            return SIZE_PRESETS[key]
        issues.warn("SIZE_PRESET_UNKNOWN", "figure",
                    "unknown size_preset %r; known presets: %s"
                    % (preset, ", ".join(sorted(SIZE_PRESETS))))
    return scene.px_to_mm(w_px)


def make_style(name=None, overrides=None, issues=None):
    """Resolve a style: built-in preset, then a styles/<name>.json template,
    then per-figure overrides.  An unknown name warns (when an issues
    collector is available) and falls back to the default style."""
    st = dict(DEFAULT_STYLE)
    known = name is None or str(name) in STYLE_PRESETS
    if name in STYLE_PRESETS:
        st.update(STYLE_PRESETS[name])
    if name:
        safe = re.sub(r"[^A-Za-z0-9_-]", "_", str(name))
        fp = os.path.join(_STYLES_DIR, safe + ".json")
        if os.path.isfile(fp):
            try:
                with open(fp, encoding="utf-8") as f:
                    tpl = json.load(f)
                if not isinstance(tpl, dict):
                    raise ValueError("template must be a JSON object")
                unknown = [k for k in tpl
                           if k not in DEFAULT_STYLE and not str(k).startswith("_")]
                if unknown and issues is not None:
                    issues.warn("STYLE_UNKNOWN_KEY", os.path.basename(fp),
                                "ignored keys outside the style schema: %s"
                                % ", ".join(sorted(str(k) for k in unknown)))
                st.update({k: v for k, v in tpl.items() if k in DEFAULT_STYLE})
                known = True
            except (OSError, ValueError) as e:
                if issues is not None:
                    issues.warn("STYLE_FILE_UNREADABLE", os.path.basename(fp), str(e))
    if overrides:
        st.update(overrides)
    if name and not known and issues is not None:
        issues.warn("STYLE_UNKNOWN", str(name),
                    "no built-in preset and no styles/%s.json; using the "
                    "default style" % re.sub(r"[^A-Za-z0-9_-]", "_", str(name)))
    return st


def _series_color(st, si):
    pal = st["palette"]
    return pal[si % len(pal)]


def _fmt_axislab(display, unit):
    if unit:
        return "%s (%s)" % (display, unit)
    return display


def _draw_axes(sc, cd, panel, style, issues, leg_right=0.0, leg_bottom=0.0):
    """Draw axes, ticks, grid, labels for one chart panel.

    panel: dict with x0, y0, w, h (panel rect). leg_right / leg_bottom reserve
    space (px) for the legend before anything is drawn. Returns a geometry
    dict: plot=(px0,py0,px1,py1), xscale, yscale, slots, labels, etc.
    """
    t = cd["table"]
    block = cd["block"]
    ctype = cd["type"]
    marks = cd["marks"]
    pid = cd["id"]

    # ---- collect ranges
    is_heat = ctype == "heat"
    yvals = [] if is_heat else [m["y"] for m in marks if m["y"] is not None]
    err_span = []
    for m in marks:
        if m["y"] is None:
            continue
        ends = [v for v in (m.get("lo"), m.get("hi")) if v is not None]
        if ends:
            err_span.append((min(ends), max(ends)))
            continue
        if m["err"] is not None and m["err"] > 0 and ctype != "heat":
            if block.get("_ekind") == "range":
                err_span.append((m["y"], m["y"] + m["err"]))
            else:
                err_span.append((m["y"] - m["err"], m["y"] + m["err"]))
    if ctype == "box":
        for m in marks:
            b = m.get("box")
            if b:
                yvals.extend([b["q1"], b["q3"], b["wlo"], b["whi"]])
                yvals.extend(v[0] for v in b["outliers"])
    lo_y = min([v for pair in err_span for v in pair] + yvals) if (yvals or err_span) else 0.0
    hi_y = max([v for pair in err_span for v in pair] + yvals) if (yvals or err_span) else 1.0
    if ctype == "bar":
        lo_y = min(0.0, lo_y)
        hi_y = max(0.0, hi_y)
    if block.get("log"):
        pos = [v for v in (yvals + [v for p in err_span for v in p]) if v is not None and v > 0]
        if not pos:
            raise ValueError("chart %s: log axis requires positive values" % pid)
        lo_y = min(pos) * 0.8
        hi_y = max(pos) * 1.25
    ticks_y = None
    ymin, ymax = block.get("ymin"), block.get("ymax")
    if ymin is not None or ymax is not None:
        lo_y = float(ymin) if ymin is not None else lo_y
        hi_y = float(ymax) if ymax is not None else hi_y
        clipped = [v for v in yvals + [x for p in err_span for x in p]
                   if v is not None and (v < lo_y - 1e-9 or v > hi_y + 1e-9)]
        if clipped:
            issues.error("AXIS_CLIPS_DATA", "chart %s" % pid,
                         "explicit y limits [%s, %s] clip data values %s"
                         % (ymin, ymax, clipped[:5]))
    elif is_heat:
        ticks_y, lo_y, hi_y = None, 0.0, 1.0
    elif block.get("log"):
        pass  # keep the positive-value bounds; log ticks come from _log_ticks
    else:
        ticks_y, lo_y, hi_y = nice_ticks(lo_y, hi_y, 5)
    if block.get("log") and lo_y <= 0:
        raise ValueError("chart %s: log axis needs lo_y > 0 (ymin=%r)"
                         % (pid, ymin))
    if not block.get("log") and not is_heat:
        pos = [v for v in yvals if v > 0]
        if pos and max(pos) / min(pos) > 1e6:
            issues.warn("MAGNITUDE_SPAN", "chart %s" % pid,
                        "positive y values span %.0e (from %g to %g): on a linear "
                        "axis the small end draws as a sub-pixel hairline - "
                        "consider log: true (line/scatter), splitting panels, or "
                        "rescaling" % (max(pos) / min(pos), min(pos), max(pos)))

    # ---- x domain
    xs = cd["heat"]["x"] if is_heat else cd["order"]
    numeric_x = (not is_heat) and cd["x_is_num"] and all(
        isinstance(k, (int, float)) for k in xs)
    if numeric_x and xs:
        xlo, xhi = min(xs), max(xs)
        if xhi == xlo:
            xlo, xhi = xlo - 1, xhi + 1
        ticks_x, xlo2, xhi2 = nice_ticks(xlo, xhi, 5)
        xlo, xhi = xlo2, xhi2
    else:
        ticks_x = None

    # ---- margins (measured)
    st = style
    _yt_for_width = (ticks_y if ticks_y is not None else
                     (_log_ticks(lo_y, hi_y) if block.get("log") else nice_ticks(lo_y, hi_y)[0]))
    ylabels = ([str(s) for s in cd["heat"]["s"]] if is_heat else
               [fmt_tick(v, nice_step(hi_y - lo_y, 5)) for v in _yt_for_width])
    ytick_w = max([fonts.measure(s, st["tick_pt"])[0] for s in ylabels] or [20])
    xlabels_raw = [_cat_label(k) for k in xs] if not numeric_x else \
        [fmt_tick(v, nice_step((xhi - xlo) / 5, 5)) for v in (ticks_x or [])]
    if is_heat:
        # the y axis of a heat panel carries the series names; the value
        # scale and its unit belong to the colour bar, so the axis label
        # is only the spec-supplied y_label, never a value column name
        ydisp = cd["heat"].get("ylab") or ""
        yunit = cd["heat"].get("yunit")
        ylab_unit = None
    else:
        ydisp = t.display_of(block["_ycols"][0]) if block.get("_ycols") else ""
        yunit = t.unit_of(block["_ycols"][0]) if block.get("_ycols") else None
        ylab_unit = yunit
    xdisp = t.display_of(cd["xcol"])
    xunit = t.unit_of(cd["xcol"])
    xlab = _fmt_axislab(xdisp, xunit)
    ylab = _fmt_axislab(ydisp, ylab_unit)
    if block.get("unit") and yunit and str(block["unit"]) != str(yunit):
        issues.error("UNIT_MISMATCH", "chart %s" % pid,
                     "spec unit %r != table header unit %r" % (block["unit"], yunit))
    xlab_h = fonts.measure(xlab, st["axislab_pt"])[1]
    ylab_h = fonts.measure(ylab, st["axislab_pt"])[1]  # rotated: height becomes width

    # x tick labels: wrap when crowded, rotate as fallback
    rot_x = 0
    xtick_wrapped = {}
    slot_guess = panel["w"] / max(len(xs), 1)
    max_xlab_w = max([fonts.measure(s, st["tick_pt"])[0] for s in xlabels_raw] or [10])
    if not numeric_x and len(xs) > 1 and max_xlab_w > slot_guess * 0.95:
        full = {i: fonts.wrap_text(s, st["tick_pt"], slot_guess * 0.96, max_lines=99)
                for i, s in enumerate(xlabels_raw)}
        if full and all(len(w) <= 3 for w in full.values()):
            xtick_wrapped = full
            xlab_bottom_h = (max(len(w) for w in full.values())
                             * st["tick_pt"] * fonts.PT * 1.25 + 2)
        else:
            rot_x = -40
            xlab_bottom_h = (max_xlab_w * math.sin(math.radians(40))
                             + st["tick_pt"] * fonts.PT)
    else:
        _longest = max(xlabels_raw, key=len) if xlabels_raw else "0"
        xlab_bottom_h = fonts.measure(_longest, st["tick_pt"])[1] + 2

    # left margin: y axis label (rotated, its height = text height) + tick labels + padding.
    # (The tick-label width used to be shadowed by the axis-label height here,
    # so long tick labels such as 1.5e+07 could draw outside the figure.)
    ml = 4 + ylab_h + 3 + ytick_w + 4
    mr = 8 + leg_right
    if ctype == "heat":
        # colour bar + its tick labels live in the right margin
        mr += 12 + 6 + 26
    tlines = cd.get("_title_lines") or []
    title_h = 0.0
    if block.get("title"):
        title_h = fonts.measure(str(block["title"]), st["title_pt"])[1]
        title_h += (len(tlines) - 1) * st["title_pt"] * fonts.PT * 1.25
    mt = 6 + st["letter_pt"] * fonts.PT + (title_h + 3 if block.get("title") else 0)
    mb = 4 + xlab_bottom_h + 4 + xlab_h + 3 + leg_bottom

    px0 = panel["x0"] + ml
    py0 = panel["y0"] + mt
    px1 = panel["x0"] + panel["w"] - mr
    py1 = panel["y0"] + panel["h"] - mb
    if px1 - px0 < 40 or py1 - py0 < 40:
        raise ValueError("chart %s: panel too small for labels (%dx%d)"
                         % (pid, panel["w"], panel["h"]))

    # ---- scales
    if block.get("log"):
        yscale = LogScale(lo_y, hi_y, py1, py0)
    else:
        yscale = LinearScale(lo_y, hi_y, py1, py0)
    if numeric_x:
        xscale = LinearScale(xlo, xhi, px0, px1)
    else:
        xscale = None

    geo = {"plot": (px0, py0, px1, py1), "yscale": yscale, "xscale": xscale,
           "numeric_x": numeric_x, "ticks_y": ticks_y, "ticks_x": ticks_x,
           "ylabels": ylabels, "xlabels_raw": xlabels_raw, "rot_x": rot_x,
           "slots": {}, "panel": panel, "log": bool(block.get("log")),
           "xlab": xlab, "ylab": ylab, "xdisp": xdisp, "ydisp": ydisp,
           "xunit": xunit, "yunit": yunit}

    if not numeric_x:
        n = max(len(xs), 1)
        slot = (px1 - px0) / n
        for i, k in enumerate(xs):
            geo["slots"][k] = px0 + (i + 0.5) * slot
        geo["slot"] = slot
    else:
        geo["slot"] = None

    L = "layer-axes"
    # axis lines
    sc.add(L, {"kind": "line", "id": "%s-axis-y" % pid, "x1": px0, "y1": py0,
               "x2": px0, "y2": py1, "stroke": AXIS_COLOR, "stroke-width": st["axis_lw"],
               "role": "axis"})
    sc.add(L, {"kind": "line", "id": "%s-axis-x" % pid, "x1": px0, "y1": py1,
               "x2": px1, "y2": py1, "stroke": AXIS_COLOR, "stroke-width": st["axis_lw"],
               "role": "axis"})
    # zero line emphasis when axis crosses zero for bars
    if ctype == "bar" and lo_y < 0 < hi_y and not block.get("log"):
        zy = yscale(0)
        sc.add(L, {"kind": "line", "id": "%s-zeroline" % pid, "x1": px0, "y1": zy,
                   "x2": px1, "y2": zy, "stroke": "#666666", "stroke-width": st["tick_lw"]})

    # grid + y ticks
    if is_heat:
        # categorical y axis: one label per series, at row centres
        ss_h = cd["heat"]["s"]
        for i, sk in enumerate(ss_h):
            y = py0 + (py1 - py0) * (i + 0.5) / max(len(ss_h), 1)
            sc.add(L, {"kind": "text", "id": "%s-yticklabel-%d" % (pid, i),
                       "x": px0 - 5, "y": y + st["tick_pt"] * fonts.PT * 0.35,
                       "s": str(sk), "size_pt": st["tick_pt"], "fill": TEXT_COLOR,
                       "anchor": "end", "data": {"series": str(sk)},
                       "role": "tick-label"})
        yt_vals = []
    else:
        yt_vals = ticks_y if not block.get("log") else _log_ticks(lo_y, hi_y)
    yt_labels = ([] if is_heat else
                 [fmt_tick(v, nice_step((hi_y - lo_y) / 5, 5)) if not block.get("log")
                  else _fmt_log_tick(v) for v in yt_vals])
    for i, (v, lab) in enumerate(zip(yt_vals, yt_labels)):
        y = yscale(v)
        if py0 - 1 <= y <= py1 + 1:
            sc.add(L, {"kind": "line", "id": "%s-ytick-%d" % (pid, i), "x1": px0 - 3, "y1": y,
                       "x2": px0, "y2": y, "stroke": AXIS_COLOR, "stroke-width": st["tick_lw"]})
            sc.add(L, {"kind": "text", "id": "%s-yticklabel-%d" % (pid, i), "x": px0 - 5,
                       "y": y + st["tick_pt"] * fonts.PT * 0.35, "s": lab,
                       "size_pt": st["tick_pt"], "fill": TEXT_COLOR, "anchor": "end",
                       "data": {"value": repr(v)}, "role": "tick-label"})
            if st["grid"]:
                sc.add("layer-grid", {"kind": "line", "id": "%s-grid-%d" % (pid, i),
                                      "x1": px0, "y1": y, "x2": px1, "y2": y,
                                      "stroke": GRID_COLOR, "stroke-width": st["grid_lw"]})
    # x ticks
    if numeric_x:
        for i, v in enumerate(ticks_x or []):
            x = xscale(v)
            if px0 - 1 <= x <= px1 + 1:
                sc.add(L, {"kind": "line", "id": "%s-xtick-%d" % (pid, i), "x1": x, "y1": py1,
                           "x2": x, "y2": py1 + 3, "stroke": AXIS_COLOR,
                           "stroke-width": st["tick_lw"]})
                sc.add(L, {"kind": "text", "id": "%s-xticklabel-%d" % (pid, i), "x": x,
                           "y": py1 + 3 + st["tick_pt"] * fonts.PT,
                           "s": fmt_tick(v, nice_step((xhi - xlo) / 5, 5)),
                           "size_pt": st["tick_pt"], "fill": TEXT_COLOR, "anchor": "middle",
                           "data": {"value": repr(v)}, "role": "tick-label"})
    else:
        for i, k in enumerate(xs):
            x = geo["slots"][k]
            sc.add(L, {"kind": "line", "id": "%s-xtick-%d" % (pid, i), "x1": x, "y1": py1,
                       "x2": x, "y2": py1 + 3, "stroke": AXIS_COLOR,
                       "stroke-width": st["tick_lw"]})
            el = {"kind": "text", "id": "%s-xticklabel-%d" % (pid, i), "x": x,
                  "y": py1 + 3 + st["tick_pt"] * fonts.PT,
                  "s": _cat_label(k), "size_pt": st["tick_pt"], "fill": TEXT_COLOR,
                  "anchor": "middle", "role": "tick-label"}
            if i in xtick_wrapped:
                el["lines"] = xtick_wrapped[i]
            if rot_x:
                el["rotate"] = rot_x
                el["anchor"] = "end"
                el["y"] = py1 + 4
            sc.add(L, el)

    # axis labels
    cx = (px0 + px1) / 2
    sc.add("layer-labels", {"kind": "text", "id": "%s-xlabel" % pid, "x": cx,
                            "y": py1 + mb - 4, "s": xlab, "size_pt": st["axislab_pt"],
                            "fill": TEXT_COLOR, "anchor": "middle", "role": "axis-label",
                            "data": {"axis": "x", "unit": xunit or ""}})
    cy = (py0 + py1) / 2
    if ylab:
        sc.add("layer-labels", {"kind": "text", "id": "%s-ylabel" % pid,
                                "x": panel["x0"] + 4 + st["axislab_pt"] * fonts.PT * 0.5,
                                "y": cy, "s": ylab, "size_pt": st["axislab_pt"],
                                "fill": TEXT_COLOR, "anchor": "middle", "rotate": -90,
                                "role": "axis-label",
                                "data": {"axis": "y", "unit": ylab_unit or ""}})
    return geo


def _log_ticks(lo, hi):
    out = []
    v = 10 ** math.floor(math.log10(max(lo, 1e-300)))
    while v < hi * 1.0001:
        if v >= lo * 0.999:
            out.append(v)
        v *= 10
        if len(out) > 12:
            break
    if len(out) < 2:
        # a narrow axis needs sub-decade ticks: one decade label cannot be
        # read (and the read-back check needs >= 2 tick labels to recover
        # the scale), so add the 2x10^k / 5x10^k candidates inside the range
        cands = []
        e = math.floor(math.log10(max(lo, 1e-300))) - 1
        for _ in range(4):
            e += 1
            for base in (2.0, 5.0):
                c = base * 10.0 ** e
                if lo * 0.999 <= c <= hi * 1.0001:
                    cands.append(c)
        out = sorted(set(out) | set(cands))
    if len(out) < 2:
        out = [lo, hi]
    return out


def _fmt_log_tick(v):
    e = round(math.log10(v))
    if abs(v - 10 ** e) < 10 ** e * 1e-9:
        return "10^%d" % e if e != 0 else "1"
    return fmt_tick(v, v * 0.1)


def _cat_label(k):
    if isinstance(k, float) and k == int(k):
        return str(int(k))
    return str(k)



def _darken(hexcolor, f=0.75):
    r, g, b = scene.hex_rgb(hexcolor)
    return "#%02x%02x%02x" % (int(r * f), int(g * f), int(b * f))


def build_chart_panel(sc, cd, panel, style, issues, letter):
    """Draw one chart into a panel rect. Returns (geo, datamap_rows)."""
    pid = cd["id"]
    ctype = cd["type"]
    block = cd["block"]
    st = style
    t = cd["table"]

    if ctype == "bar" and block.get("log"):
        issues.error("LOG_BAR", "chart %s" % pid,
                     "log y-axis with bars is not meaningful; bars must start at zero")
        raise ValueError("chart %s: log axis with bars rejected" % pid)

    # panel letter + title
    lx = panel["x0"] + 2
    ly = panel["y0"] + st["letter_pt"] * fonts.PT + 2
    sc.add("layer-panel-letters", {"kind": "text", "id": "%s-letter" % pid, "x": lx, "y": ly,
                                   "s": letter, "size_pt": st["letter_pt"], "weight": "bold",
                                   "fill": TEXT_COLOR, "anchor": "start",
                                   "role": "panel-letter"})
    title_lines = []
    if block.get("title"):
        title_lines = fonts.wrap_text(str(block["title"]), st["title_pt"],
                                      panel["w"] * 0.86, weight="bold", max_lines=3)
        cd["_title_lines"] = title_lines
    # top space taken by letter + wrapped title (same formula as _draw_axes mt)
    leg_top = 6 + st["letter_pt"] * fonts.PT
    if block.get("title"):
        leg_top += (fonts.measure(str(block["title"]), st["title_pt"])[1]
                    + (len(title_lines) - 1) * st["title_pt"] * fonts.PT * 1.25
                    + 3)
        sc.add("layer-labels", {"kind": "text", "id": "%s-title" % pid,
                                "x": panel["x0"] + panel["w"] / 2, "y": ly,
                                "s": str(block["title"]), "lines": title_lines,
                                "size_pt": st["title_pt"],
                                "weight": "bold", "fill": TEXT_COLOR, "anchor": "middle",
                                "role": "panel-title"})

    # ---- legend decision (before axes so space is reserved)
    drawn_series = []
    for m in cd["marks"]:
        if not m.get("missing") and m["series"] is not None and m["series"] not in drawn_series:
            drawn_series.append(m["series"])
    legend_items = []
    if len(drawn_series) > 1:
        for si, s in enumerate(cd["series"]):
            if s[0] in drawn_series:
                legend_items.append((s[0], _series_color(st, si)))
    leg_right = leg_bottom = 0.0
    legend_box = None
    legend_draw_items, legend_heights = legend_items, None
    if legend_items and ctype != "heat":
        longest = max(fonts.measure(lab, st["legend_pt"])[0] for lab, _ in legend_items)
        lh = st["legend_pt"] * fonts.PT * 1.7
        if longest > panel["w"] * 0.38:
            # long series names: wrap to at most three lines, size items by height
            leg_lab_w = panel["w"] * 0.34
            legend_draw_items = [(lab, color,
                                  fonts.wrap_text(lab, st["legend_pt"], leg_lab_w,
                                                  max_lines=3))
                                 for lab, color in legend_items]
            legend_heights = [max(len(wl), 1) * st["legend_pt"] * fonts.PT * 1.3 + 3
                              for _, _, wl in legend_draw_items]
            leg_w = max(fonts.measure(l, st["legend_pt"])[0]
                        for it in legend_draw_items for l in it[2]) + 26
            total_h = sum(legend_heights)
            if leg_w <= panel["w"] * 0.42 and total_h <= panel["h"] * 0.8:
                leg_right = leg_w + 14
                legend_box = ("right", panel["x0"] + panel["w"] - 8 - leg_w + 14,
                              panel["y0"] + leg_top, leg_w, total_h)
            else:
                px, row_h, rows_h = 6.0, 0.0, 0.0
                for it, ih in zip(legend_draw_items, legend_heights):
                    witem = max(fonts.measure(l, st["legend_pt"])[0] for l in it[2])
                    if px > 6.0 and px + witem + 24 > panel["w"] - 12:
                        px = 6.0
                        rows_h += row_h
                        row_h = 0.0
                    px += witem + 24
                    row_h = max(row_h, ih)
                rows_h += row_h
                leg_bottom = rows_h + 8
                legend_box = ("bottom", panel["x0"] + 6,
                              panel["y0"] + panel["h"] - leg_bottom + 4,
                              panel["w"] - 12, rows_h)
        else:
            leg_w = longest + 26
            if leg_w <= panel["w"] * 0.42 and len(legend_items) * lh <= panel["h"] * 0.75:
                leg_right = leg_w + 14
                legend_box = ("right", panel["x0"] + panel["w"] - 8 - leg_w + 14,
                              panel["y0"] + leg_top, leg_w, len(legend_items) * lh)
            else:
                per_row = max(int((panel["w"] - 20) / (longest + 26)), 1)
                rows = max(1, (len(legend_items) + per_row - 1) // per_row)
                leg_bottom = rows * lh + 8
                legend_box = ("bottom", panel["x0"] + 6, panel["y0"] + panel["h"] - leg_bottom + 4,
                              panel["w"] - 12, rows * lh)
    elif legend_items and ctype == "heat":
        pass  # heat legend is the colour bar

    geo = _draw_axes(sc, cd, panel, style, issues, leg_right=leg_right,
                     leg_bottom=leg_bottom)
    if legend_box and legend_box[0] == "right":
        lx0, ly0 = legend_box[1], legend_box[2]
        _draw_legend_vertical(sc, pid, legend_draw_items, st, lx0, ly0,
                              heights=legend_heights)
    elif legend_box and legend_box[0] == "bottom":
        _draw_legend_bottom(sc, pid, legend_draw_items, st, legend_box[1], legend_box[2],
                            legend_box[3], heights=legend_heights)

    plot = geo["plot"]
    px0, py0, px1, py1 = plot
    yscale, xscale = geo["yscale"], geo["xscale"]

    datamap = []
    if ctype == "heat":
        datamap = _draw_heat(sc, cd, geo, style, issues, panel)
        return geo, datamap

    # x position helper
    def xpos(m):
        if geo["numeric_x"] and xscale is not None:
            return xscale(m["x"])
        return geo["slots"].get(m["x"])

    drawn_marks = [m for m in cd["marks"] if not m.get("missing")]
    n_series_drawn = len(set(m["series"] for m in drawn_marks)) or 1

    if ctype == "bar":
        datamap = _draw_bars(sc, cd, geo, style, issues, xpos, drawn_marks, n_series_drawn)
    elif ctype == "line":
        # all marks (missing included) so runs split at gaps
        datamap = _draw_lines(sc, cd, geo, style, issues, xpos, cd["marks"])
    elif ctype == "scatter":
        datamap = _draw_scatter(sc, cd, geo, style, issues, xpos, drawn_marks)
    elif ctype == "box":
        datamap = _draw_boxes(sc, cd, geo, style, issues, xpos, drawn_marks,
                              n_series_drawn)

    # record missing marks in datamap (never drawn, always reported)
    for m in cd["marks"]:
        if m.get("missing"):
            datamap.append(_datamap_row(cd, m, None, drawn=False,
                                        note=m.get("missing_reason", "")))
    if ctype in ("bar", "line"):
        _draw_errorbars(sc, cd, geo, style, issues, xpos)
    _draw_significance(sc, cd, geo, style, issues, xpos)
    if block.get("values") and ctype != "box":
        _draw_value_labels(sc, cd, geo, style, issues, xpos, drawn_marks)
    return geo, datamap


def _datamap_row(cd, m, geom, drawn=True, note=""):
    xu = None
    try:
        xu = cd["table"].unit_of(cd["xcol"]) if cd.get("xcol") else None
    except Exception:
        xu = None
    rows = m.get("rows") or []
    n = len(rows)
    if m.get("box") and m["box"].get("n") is not None:
        n = m["box"]["n"]
    elif m.get("nvals") is not None:
        n = m["nvals"]
    return {
        "chart": cd["id"], "type": cd["type"], "series": m.get("series"),
        "x": m.get("x"), "y": m.get("y"), "y_source_text": m.get("y_orig"),
        "err": m.get("err"), "err_kind": m.get("err_kind"), "sig": m.get("sig"),
        "lo": m.get("lo"), "hi": m.get("hi"),
        "lo_cell": m.get("lo_src"), "hi_cell": m.get("hi_src"),
        "source_cell": m.get("src"), "x_source_cell": m.get("x_src"),
        "x_unit": xu,
        "error_cell": m.get("err_src"), "sig_cell": m.get("sig_src"),
        "source_rows": m.get("rows"), "n": n,
        "computed": bool(m.get("computed")),
        "drawn": drawn, "svg_id": (geom or {}).get("id", ""),
        "geom_px": (geom or {}).get("geom"), "note": note,
    }


def _draw_bars(sc, cd, geo, style, issues, xpos, drawn_marks, n_series_drawn):
    pid = cd["id"]
    st = style
    yscale = geo["yscale"]
    zero_y = yscale(0.0) if not geo["log"] else None
    # series order within a group = order of cd["series"]
    sidx = {s[0]: i for i, s in enumerate(cd["series"])}
    slot = geo.get("slot") or 40.0
    group_w = slot * 0.74
    bar_w = max(2.0, min(group_w / max(n_series_drawn, 1), st["bar_max_w"]))
    gap = 0.0
    datamap = []
    # group bars by x
    by_x = {}
    for m in drawn_marks:
        by_x.setdefault(m["x"], []).append(m)
    clamped = []
    mi = 0
    for xk in cd["order"]:
        ms = by_x.get(xk)
        if not ms:
            continue
        ms.sort(key=lambda m: sidx.get(m["series"], 0))
        cx = xpos({"x": xk})
        if cx is None:
            continue
        n = len(ms)
        total_w = bar_w * n + gap * (n - 1)
        x = cx - total_w / 2
        for m in ms:
            v = m["y"]
            color = _series_color(st, sidx.get(m["series"], 0))
            yv = yscale(v)
            y0, y1 = sorted([zero_y, yv])
            h_true = y1 - y0
            if h_true < 0.4:
                # a bar thinner than a pixel is invisible; keep it visible as a
                # 0.4px hairline whose base sits exactly on the zero line and
                # flag it (data-clamped) so verification does not read the
                # clamped geometry back as the data value
                h_draw = 0.4
                y_draw = zero_y - 0.4 if v >= 0 else zero_y
                clamped.append(v)
            else:
                h_draw, y_draw = h_true, y0
            el = {"kind": "rect", "id": "%s-bar-%d" % (pid, mi),
                  "x": x, "y": y_draw, "w": bar_w, "h": h_draw,
                  "fill": color, "stroke": _darken(color, 0.8), "stroke-width": 0.5,
                  "src": m["src"], "value": m["y_orig"], "series": m["series"],
                  "computed": m.get("computed"), "role": "bar",
                  "data": {"x": _cat_label(xk)}}
            if h_true < 0.4:
                el["data"]["clamped"] = "1"
            if m.get("computed"):
                el["data"]["rows"] = ",".join(map(str, m.get("rows", [])))
            sc.add("layer-marks", el)
            datamap.append(_datamap_row(cd, m, {"id": el["id"],
                                                "geom": [x, y_draw, bar_w, h_draw]}))
            x += bar_w + gap
            mi += 1
    if clamped:
        shown = sorted(clamped, key=abs)[:4]
        issues.warn("SUBPIXEL_BAR", "chart %s" % pid,
                    "%d bar(s) are below pixel resolution (values %s%s); drawn "
                    "as 0.4px hairlines clamped to the zero line (data-clamped) "
                    "- consider a log axis (line/scatter), splitting panels, or "
                    "rescaling" % (len(clamped),
                                   ", ".join("%g" % v for v in shown),
                                   ", ..." if len(clamped) > len(shown) else ""))
    return datamap


def _draw_lines(sc, cd, geo, style, issues, xpos, marks):
    pid = cd["id"]
    st = style
    yscale = geo["yscale"]
    sidx = {s[0]: i for i, s in enumerate(cd["series"])}
    datamap = []
    by_series = {}
    for m in marks:
        by_series.setdefault(m["series"], []).append(m)
    for sname, ms in by_series.items():
        si = sidx.get(sname, 0)
        color = _series_color(st, si)
        ms_sorted = sorted(ms, key=lambda m: _sortkey(m["x"]))
        # split into contiguous runs at missing/None marks
        run = []
        runs = []
        for m in ms_sorted:
            if m["y"] is None or m.get("missing"):
                if run:
                    runs.append(run)
                run = []
            else:
                run.append(m)
        if run:
            runs.append(run)
        li = 0
        for run in runs:
            pts = [(xpos(m), yscale(m["y"])) for m in run if xpos(m) is not None]
            if len(pts) >= 2:
                sc.add("layer-marks", {"kind": "polyline", "id": "%s-line-%d-%d" % (pid, si, li),
                                       "pts": pts, "fill": "none", "stroke": color,
                                       "stroke-width": 1.4, "series": sname,
                                       "role": "line"})
            li += 1
        for m in ms_sorted:
            if m.get("missing"):
                continue
            px, py = xpos(m), yscale(m["y"])
            if px is None:
                continue
            el = {"kind": "circle", "id": "%s-pt-%s-%s" % (pid, si, _idpart(m["x"])),
                  "cx": px, "cy": py, "r": 3.2, "fill": color, "stroke": "none",
                  "src": m["src"], "value": m["y_orig"], "series": sname,
                  "computed": m.get("computed"), "role": "point",
                  "data": {"x": _cat_label(m["x"])}}
            if m.get("computed"):
                el["data"]["rows"] = ",".join(map(str, m.get("rows", [])))
            sc.add("layer-marks", el)
            datamap.append(_datamap_row(cd, m, {"id": el["id"], "geom": [px, py]}))
    return datamap


def _draw_scatter(sc, cd, geo, style, issues, xpos, drawn_marks):
    pid = cd["id"]
    st = style
    yscale = geo["yscale"]
    sidx = {s[0]: i for i, s in enumerate(cd["series"])}
    datamap = []
    seen_pt = {}
    for m in drawn_marks:
        px, py = xpos(m), yscale(m["y"])
        if px is None:
            continue
        color = _series_color(st, sidx.get(m["series"], 0))
        # repeated (series, x) coordinates keep unique ids: the first point
        # keeps the legacy id form, later ones gain a -2/-3 counter suffix
        base_id = "%s-pt-%s-%s" % (pid, sidx.get(m["series"], 0), _idpart(m["x"]))
        if base_id in seen_pt:
            seen_pt[base_id] += 1
            pt_id = "%s-%d" % (base_id, seen_pt[base_id])
        else:
            seen_pt[base_id] = 1
            pt_id = base_id
        el = {"kind": "circle", "id": pt_id,
              "cx": px, "cy": py, "r": 3.4, "fill": color, "stroke": _darken(color, 0.7),
              "stroke-width": 0.5, "src": m["src"], "value": m["y_orig"],
              "series": m["series"], "computed": m.get("computed"), "role": "point",
              "data": {"x": _cat_label(m["x"])}}
        if m.get("computed"):
            el["data"]["rows"] = ",".join(map(str, m.get("rows", [])))
        sc.add("layer-marks", el)
        datamap.append(_datamap_row(cd, m, {"id": el["id"], "geom": [px, py]}))
    return datamap


def _draw_boxes(sc, cd, geo, style, issues, xpos, drawn_marks, n_series_drawn):
    pid = cd["id"]
    st = style
    yscale = geo["yscale"]
    sidx = {s[0]: i for i, s in enumerate(cd["series"])}
    slot = geo.get("slot") or 40.0
    box_w = max(5.0, min(slot * 0.62, st["bar_max_w"] * 2.4))
    cap_w = box_w * 0.55
    tname = cd["block"].get("_table_name")
    ycol = (cd["block"].get("_ycols") or [None])[0]
    datamap = []
    by_x = {}
    for m in drawn_marks:
        by_x.setdefault(m["x"], []).append(m)
    bi = 0
    for xk in cd["order"]:
        ms = by_x.get(xk)
        if not ms:
            continue
        ms.sort(key=lambda m: sidx.get(m["series"], 0))
        cx = xpos({"x": xk})
        if cx is None:
            continue
        x0 = cx - box_w * len(ms) / 2.0
        for m in ms:
            b = m.get("box")
            color = _series_color(st, sidx.get(m["series"], 0))
            bx = x0
            x0 += box_w
            if not b:
                continue
            xc = bx + box_w / 2.0
            yq1, yq3 = yscale(b["q1"]), yscale(b["q3"])
            ymed = yscale(b["med"])
            ylo, yhi = yscale(b["wlo"]), yscale(b["whi"])
            top, bot = sorted([yq1, yq3])
            box_h = max(bot - top, 0.5)
            for wl_id, y_a, y_b in (("%s-boxwlo-%d" % (pid, bi), yq1, ylo),
                                    ("%s-boxwhi-%d" % (pid, bi), yq3, yhi)):
                sc.add("layer-marks", {
                    "kind": "line", "id": wl_id, "x1": xc, "y1": y_a,
                    "x2": xc, "y2": y_b, "stroke": color,
                    "stroke-width": 0.8, "role": "whisker",
                    "series": m["series"]})
            for cap_id, yy in (("%s-boxcaplo-%d" % (pid, bi), ylo),
                               ("%s-boxcaphi-%d" % (pid, bi), yhi)):
                sc.add("layer-marks", {
                    "kind": "line", "id": cap_id, "x1": xc - cap_w / 2.0,
                    "y1": yy, "x2": xc + cap_w / 2.0, "y2": yy,
                    "stroke": color, "stroke-width": 0.8,
                    "role": "whisker-cap", "series": m["series"]})
            stats = {"x": _cat_label(xk), "stat": "box",
                     "q1": fmt_num(b["q1"]), "q3": fmt_num(b["q3"]),
                     "wlo": fmt_num(b["wlo"]), "whi": fmt_num(b["whi"]),
                     "n": b["n"],
                     "rows": ",".join(map(str, m.get("rows", [])))}
            sc.add("layer-marks", {
                "kind": "rect", "id": "%s-box-%d" % (pid, bi),
                "x": bx, "y": top, "w": box_w, "h": box_h,
                "fill": color, "opacity": 0.30,
                "src": m["src"], "value": m["y_orig"], "series": m["series"],
                "computed": True, "role": "box", "data": dict(stats)})
            sc.add("layer-marks", {
                "kind": "rect", "id": "%s-boxedge-%d" % (pid, bi),
                "x": bx, "y": top, "w": box_w, "h": box_h,
                "fill": "none", "stroke": _darken(color, 0.8),
                "stroke-width": 0.9, "role": "box-edge",
                "series": m["series"]})
            sc.add("layer-marks", {
                "kind": "line", "id": "%s-boxmed-%d" % (pid, bi),
                "x1": bx, "y1": ymed, "x2": bx + box_w, "y2": ymed,
                "stroke": _darken(color, 0.9), "stroke-width": 1.6,
                "src": m["src"], "value": m["y_orig"], "series": m["series"],
                "computed": True, "role": "median", "data": dict(stats)})
            datamap.append(_datamap_row(cd, m, {"id": "%s-box-%d" % (pid, bi),
                                                "geom": [bx, top, box_w, box_h]},
                                        note=b["note"]))
            # outliers: real source values, drawn as open circles
            for k, (oval, oyraw, orow) in enumerate(b["outliers"]):
                oid = "%s-pt-out-%d-%d" % (pid, bi, k)
                osrc = None
                if tname and ycol and orow is not None:
                    osrc = "D:%s#r%d%s" % (tname, orow, _cellref(ycol))
                sc.add("layer-marks", {
                    "kind": "circle", "id": oid, "cx": xc,
                    "cy": yscale(oval), "r": 2.6, "fill": "none",
                    "stroke": color, "stroke-width": 0.9, "src": osrc,
                    "value": (str(oyraw).strip() if oyraw is not None
                              and str(oyraw).strip() else fmt_num(oval)),
                    "series": m["series"], "role": "point",
                    "data": {"x": _cat_label(xk)}})
                datamap.append({
                    "chart": pid, "type": cd["type"], "series": m["series"],
                    "x": xk, "y": oval,
                    "y_source_text": (str(oyraw).strip() if oyraw is not None
                                      else fmt_num(oval)),
                    "err": None, "err_kind": None, "sig": None,
                    "lo": None, "hi": None, "lo_cell": None, "hi_cell": None,
                    "source_cell": osrc, "x_source_cell": None,
                    "error_cell": None, "sig_cell": None,
                    "source_rows": [orow] if orow is not None else [],
                    "n": 1 if orow is not None else 0,
                    "computed": False, "drawn": True, "svg_id": oid,
                    "geom_px": None,
                    "note": "outlier beyond 1.5xIQR whiskers"})
            bi += 1
    return datamap


def _idpart(x):
    s = _cat_label(x)
    if s.isascii():
        s = re.sub(r"[^A-Za-z0-9_.-]", "_", s)
        return s[:40]
    # Non-ASCII label (e.g. a Chinese category): keep unicode word
    # characters so distinct labels keep distinct ids; append a crc
    # suffix whenever sanitising or truncation could have lost
    # information, so two labels can never collapse onto one id.
    safe = re.sub(r"[^\w_.-]", "_", s, flags=re.UNICODE)
    lost = safe != s or len(safe) > 40
    safe = safe[:40]
    if lost:
        safe = re.sub(r"[_.]+$", "", safe)
        safe = (safe + "_%08x"
                % (zlib.crc32(s.encode("utf-8")) & 0xFFFFFFFF))[:44]
    return safe


def _draw_errorbars(sc, cd, geo, style, issues, xpos):
    pid = cd["id"]
    st = style
    yscale = geo["yscale"]
    sidx = {s[0]: i for i, s in enumerate(cd["series"])}
    slot = geo.get("slot") or 40.0
    cap = min(6.0, slot * 0.16)
    by_x = {}
    for m in cd["marks"]:
        if m.get("missing") or m["y"] is None:
            continue
        by_x.setdefault(m["x"], []).append(m)
    n = 0
    for xk, ms in by_x.items():
        cx = xpos({"x": xk})
        if cx is None:
            continue
        ms.sort(key=lambda m: sidx.get(m["series"], 0))
        bar_w = min(slot * 0.74 / max(len(ms), 1), st["bar_max_w"]) if cd["type"] == "bar" else 6.0
        total_w = bar_w * len(ms)
        x = cx - total_w / 2
        for m in ms:
            v = m["y"]
            lo = m.get("lo")
            hi = m.get("hi")
            e = m.get("err")
            if lo is None and hi is None:
                if e is None or e <= 0:
                    x += bar_w
                    continue
                lo, hi = v - e, v + e
            if geo["log"]:
                lo = max(lo, 1e-12)
                hi = max(hi, lo * 1.0001)
            y_lo, y_hi = yscale(lo), yscale(hi)
            top, bot = min(y_lo, y_hi), max(y_lo, y_hi)
            color = "#111111"
            base = {"stroke": color, "stroke-width": st["err_lw"], "role": "errorbar",
                    "src": m["src"], "series": m["series"]}
            eb_data = {}
            if m.get("err_src"):
                eb_data["error_cell"] = m["err_src"]
            if m.get("lo") is not None:
                eb_data["lo"] = m["lo"]
                if m.get("lo_src"):
                    eb_data["lo_cell"] = m["lo_src"]
            if m.get("hi") is not None:
                eb_data["hi"] = m["hi"]
                if m.get("hi_src"):
                    eb_data["hi_cell"] = m["hi_src"]
            if eb_data:
                base["data"] = eb_data
            sc.add("layer-errorbars", dict(base, kind="line", id="%s-eb-%d" % (pid, n),
                                           x1=cx if cd["type"] != "bar" else x + bar_w / 2,
                                           y1=top, x2=cx if cd["type"] != "bar" else x + bar_w / 2,
                                           y2=bot))
            bx = x + bar_w / 2 if cd["type"] == "bar" else cx
            sc.add("layer-errorbars", dict(base, kind="line", id="%s-eb-%d-top" % (pid, n),
                                           x1=bx - cap, y1=top, x2=bx + cap, y2=top))
            sc.add("layer-errorbars", dict(base, kind="line", id="%s-eb-%d-bot" % (pid, n),
                                           x1=bx - cap, y1=bot, x2=bx + cap, y2=bot))
            n += 1
            x += bar_w


def _draw_significance(sc, cd, geo, style, issues, xpos):
    pid = cd["id"]
    st = style
    yscale = geo["yscale"]
    # category -> list of (sig, src)
    by_x = {}
    for m in cd["marks"]:
        if m.get("sig") and not m.get("missing"):
            by_x.setdefault(m["x"], []).append((m["sig"], m.get("sig_src")))
    # top of data per category (for bracket height)
    tops = {}
    for m in cd["marks"]:
        if m.get("missing") or m["y"] is None:
            continue
        if m.get("hi") is not None:
            v = max(m["hi"], m["y"])
        else:
            v = m["y"] + (m["err"] or 0)
        tops[m["x"]] = max(tops.get(m["x"], v), v)
    n = 0
    stack = {}
    for xk, sigs in by_x.items():
        cx = xpos({"x": xk})
        if cx is None:
            continue
        base_y = yscale(tops.get(xk, 0)) - 6
        for (sigval, src) in sigs:
            k = stack.get(xk, 0)
            y = base_y - k * (st["sig_pt"] * fonts.PT * 1.4) - 4
            comp = re.split(r"\s*(?:vs\.?|[-\u2013~])\s*", sigval)
            comp = [c.strip() for c in comp if c.strip()]
            drawn_bracket = False
            if len(comp) == 2 and cd["type"] == "bar":
                # try to interpret as two categories
                c1 = _match_cat(comp[0], cd["order"])
                c2 = _match_cat(comp[1], cd["order"])
                if c1 is not None and c2 is not None and c1 != c2:
                    x1, x2 = sorted([xpos({"x": c1}), xpos({"x": c2})])
                    sc.add("layer-significance", {"kind": "line", "id": "%s-sig-%d" % (pid, n),
                                                  "x1": x1, "y1": y, "x2": x2, "y2": y,
                                                  "stroke": "#111111", "stroke-width": 0.9,
                                                  "src": src, "value": sigval,
                                                  "role": "significance"})
                    for (xx, sgn) in ((x1, 1), (x2, -1)):
                        sc.add("layer-significance",
                               {"kind": "line", "id": "%s-sig-%d-d%dx" % (pid, n, sgn),
                                "x1": xx, "y1": y, "x2": xx, "y2": y + 5,
                                "stroke": "#111111", "stroke-width": 0.9})
                    sc.add("layer-labels", {"kind": "text", "id": "%s-sigtext-%d" % (pid, n),
                                            "x": (x1 + x2) / 2, "y": y - 2, "s": sigval,
                                            "size_pt": st["sig_pt"], "fill": TEXT_COLOR,
                                            "anchor": "middle", "src": src,
                                            "role": "significance"})
                    drawn_bracket = True
            if not drawn_bracket:
                sc.add("layer-significance", {"kind": "text", "id": "%s-sig-%d" % (pid, n),
                                              "x": cx, "y": y, "s": sigval,
                                              "size_pt": st["sig_pt"], "fill": TEXT_COLOR,
                                              "anchor": "middle", "src": src,
                                              "value": sigval, "role": "significance"})
            stack[xk] = k + 1
            n += 1


def _match_cat(text, order):
    text = str(text).strip()
    if text in order:
        return text
    for k in order:
        if _cat_label(k) == text:
            return k
    try:
        f = float(text)
        for k in order:
            if isinstance(k, (int, float)) and float(k) == f:
                return k
    except ValueError:
        pass
    return None


def _draw_value_labels(sc, cd, geo, style, issues, xpos, drawn_marks):
    pid = cd["id"]
    st = style
    yscale = geo["yscale"]
    for m in drawn_marks:
        if m["y"] is None:
            continue
        cx = xpos(m)
        if cx is None:
            continue
        # place the label clear of the error bar when one is drawn
        err = m.get("err")
        if err is not None and m["y"] >= 0:
            top = m["y"] + err
        elif err is not None:
            top = m["y"] - err
        else:
            top = m["y"]
        yv = yscale(top)
        below = top < 0
        y = yv + (10 if below else -3.5)
        sc.add("layer-labels", {"kind": "text", "id": "%s-vl-%s" % (pid, _idpart(str(m["x"]) + str(m["series"]))),
                                "x": cx, "y": y, "s": str(m.get("y_orig", "")),
                                "size_pt": st["valuelab_pt"], "fill": MUTED_COLOR,
                                "anchor": "middle", "src": m["src"],
                                "role": "value-label"})


def _draw_legend_vertical(sc, pid, items, st, x, y, heights=None):
    lh = st["legend_pt"] * fonts.PT * 1.7
    yy = y
    for i, item in enumerate(items):
        lab, color = item[0], item[1]
        wl = item[2] if len(item) > 2 else None
        ih = heights[i] if heights else lh
        sc.add("layer-legend", {"kind": "rect", "id": "%s-legswatch-%d" % (pid, i),
                                "x": x, "y": yy + 1, "w": 9, "h": 9,
                                "fill": color, "stroke": "#333333", "stroke-width": 0.4,
                                "role": "legend-swatch"})
        el = {"kind": "text", "id": "%s-leglabel-%d" % (pid, i),
              "x": x + 13, "y": yy + 9, "s": lab,
              "size_pt": st["legend_pt"], "fill": TEXT_COLOR,
              "anchor": "start", "role": "legend-label",
              "data": {"series": lab}}
        if wl:
            el["lines"] = wl
        sc.add("layer-legend", el)
        yy += ih


def _draw_legend_bottom(sc, pid, items, st, x0, y0, wmax, heights=None):
    lh = st["legend_pt"] * fonts.PT * 1.7
    x, y = x0, y0
    row_h = 0.0
    for i, item in enumerate(items):
        lab, color = item[0], item[1]
        wl = item[2] if len(item) > 2 else None
        ih = heights[i] if heights else lh
        witem = max(fonts.measure(l, st["legend_pt"])[0] for l in (wl or [lab]))
        if x > x0 and x + witem + 24 > x0 + wmax:
            x = x0
            y += row_h
            row_h = 0.0
        sc.add("layer-legend", {"kind": "rect", "id": "%s-legswatch-%d" % (pid, i),
                                "x": x, "y": y + 1, "w": 9, "h": 9, "fill": color,
                                "stroke": "#333333", "stroke-width": 0.4,
                                "role": "legend-swatch"})
        el = {"kind": "text", "id": "%s-leglabel-%d" % (pid, i),
              "x": x + 13, "y": y + 9, "s": lab,
              "size_pt": st["legend_pt"], "fill": TEXT_COLOR,
              "anchor": "start", "role": "legend-label",
              "data": {"series": lab}}
        if wl:
            el["lines"] = wl
        sc.add("layer-legend", el)
        x += witem + 24
        row_h = max(row_h, ih)


def _draw_heat(sc, cd, geo, style, issues, panel):
    pid = cd["id"]
    st = style
    heat = cd["heat"]
    xs, ss, cells = heat["x"], heat["s"], heat["cells"]
    plot = geo["plot"]
    px0, py0, px1, py1 = plot
    # colour bar space: reserve inside panel right edge by shrinking plot done in axes?
    # simpler: draw colour bar in the right margin area (mr=8 too small) -> use panel right strip
    cbar_w = 12
    cbar_x = px1 + 6
    if cbar_x + cbar_w + 34 > panel["x0"] + panel["w"]:
        cbar_x = panel["x0"] + panel["w"] - cbar_w - 4
    vals = [c["v"] for c in cells if c["v"] is not None]
    center = st.get("cmap_center")
    if vals:
        if center is not None:
            d = max(max(abs(v - center) for v in vals), 1e-9)
            lo, hi = center - d, center + d
        else:
            lo, hi = min(vals), max(vals)
            if hi == lo:
                hi = lo + 1
    else:
        lo, hi = 0.0, 1.0
    def t_of(v):
        return (v - lo) / (hi - lo) if hi != lo else 0.5
    # colour bar: 40 strips
    nstrip = 40
    for i in range(nstrip):
        t0 = 1.0 - i / nstrip
        t1 = 1.0 - (i + 1) / nstrip
        y = py0 + (py1 - py0) * i / nstrip
        h = (py1 - py0) / nstrip + 0.5
        sc.add("layer-labels", {"kind": "rect", "id": "%s-cbar-%d" % (pid, i),
                                "x": cbar_x, "y": y, "w": cbar_w, "h": h,
                                "fill": colormap(st["cmap"], (t0 + t1) / 2),
                                "stroke": "none", "role": "colorbar"})
    sc.add("layer-labels", {"kind": "rect", "id": "%s-cbar-frame" % pid,
                            "x": cbar_x, "y": py0, "w": cbar_w, "h": py1 - py0,
                            "fill": "none", "stroke": "#333333", "stroke-width": 0.6,
                            "role": "colorbar",
                            "data": {"lo": repr(lo), "hi": repr(hi), "cmap": st["cmap"]}})
    cb_ticks, _, _ = nice_ticks(lo, hi, 4)
    yinv = lambda v: py0 + (py1 - py0) * (1.0 - t_of(v))
    for i, v in enumerate(cb_ticks):
        if lo - 1e-9 <= v <= hi + 1e-9:
            y = yinv(v)
            sc.add("layer-labels", {"kind": "line", "id": "%s-cbark-%d" % (pid, i),
                                    "x1": cbar_x + cbar_w, "y1": y, "x2": cbar_x + cbar_w + 3,
                                    "y2": y, "stroke": "#111111", "stroke-width": 0.8})
            sc.add("layer-labels", {"kind": "text", "id": "%s-cbarlab-%d" % (pid, i),
                                    "x": cbar_x + cbar_w + 5, "y": y + 3,
                                    "s": fmt_tick(v, nice_step((hi - lo) / 4, 4)),
                                    "size_pt": st["cbar_pt"], "fill": TEXT_COLOR,
                                    "anchor": "start", "role": "colorbar-label",
                                    "data": {"value": repr(v)}})
    if heat.get("long"):
        cblab = cd["table"].display_of(heat["ycol"]) if heat.get("ycol") else ""
    else:
        cblab = "value"
    if cblab:
        unit = heat.get("yunit")
        txt = _fmt_axislab(cblab, unit)
        sc.add("layer-labels", {"kind": "text", "id": "%s-cbarlabel" % pid,
                                "x": cbar_x + cbar_w / 2, "y": py0 - 6, "s": txt,
                                "size_pt": st["cbar_pt"], "fill": TEXT_COLOR,
                                "anchor": "middle", "role": "colorbar-title"})
    # cells
    cw = (px1 - px0) / max(len(xs), 1)
    chh = (py1 - py0) / max(len(ss), 1)
    cellmap = {}
    for c in cells:
        cellmap[(c["x"], c["s"])] = c
    datamap = []
    for xi, xk in enumerate(xs):
        for si, sk in enumerate(ss):
            c = cellmap.get((xk, sk))
            cx = px0 + xi * cw
            cy = py0 + si * chh
            if c is None:
                sc.add("layer-marks", {"kind": "rect", "id": "%s-heatnr-%d-%d" % (pid, xi, si),
                                       "x": cx, "y": cy, "w": cw, "h": chh,
                                       "fill": "none", "stroke": "#BBBBBB",
                                       "stroke-width": 0.6, "role": "no-record"})
                continue
            if c["v"] is None:
                sc.add("layer-marks", {"kind": "rect", "id": "%s-heat-%d-%d" % (pid, xi, si),
                                       "x": cx, "y": cy, "w": cw, "h": chh,
                                       "fill": "#FFFFFF", "stroke": "#888888",
                                       "stroke-width": 0.6, "src": c["src"],
                                       "value": str(c.get("orig", "")), "role": "heat-missing"})
                for k in range(1, 4):
                    sc.add("layer-marks", {"kind": "line", "id": "%s-heatm-%d-%d-%d" % (pid, xi, si, k),
                                           "x1": cx + cw * k / 4, "y1": cy,
                                           "x2": cx, "y2": cy + chh * k / 4,
                                           "stroke": "#AAAAAA", "stroke-width": 0.7})
                datamap.append({"chart": pid, "type": "heat", "series": sk, "x": _cat_label(xk),
                                "y": None, "y_source_text": str(c.get("orig", "")),
                                "source_cell": c["src"], "drawn": False,
                                "svg_id": "%s-heat-%d-%d" % (pid, xi, si),
                                "note": ("source-reported missing code %r (hatched)"
                                         % c["mcode"] if c.get("mcode")
                                         else "missing cell (hatched)")})
                continue
            color = colormap(st["cmap"], t_of(c["v"]))
            el = {"kind": "rect", "id": "%s-heat-%d-%d" % (pid, xi, si),
                  "x": cx, "y": cy, "w": cw, "h": chh, "fill": color,
                  "stroke": "#FFFFFF", "stroke-width": 0.5, "src": c["src"],
                  "value": c.get("orig") if c.get("orig") is not None else c["v"],
                  "role": "heat-cell", "data": {"x": _cat_label(xk), "series": sk}}
            sc.add("layer-marks", el)
            datamap.append({"chart": pid, "type": "heat", "series": sk,
                            "x": _cat_label(xk), "y": c["v"],
                            "y_source_text": str(c.get("orig", "")),
                            "source_cell": c["src"], "drawn": True,
                            "svg_id": el["id"], "geom": [cx, cy, cw, chh],
                            "note": "fill %s" % color})
    return datamap


def build_figure(figure_spec, chart_blocks, resolver, issues):
    """Build the whole scene. Returns (scene, metas, datamaps, info)."""
    figure_spec = figure_spec or {}
    style = make_style(figure_spec.get("style"), figure_spec.get("style_overrides"),
                       issues)
    st = style
    n = len(chart_blocks)
    columns = int(figure_spec.get("columns") or (1 if n <= 1 else 2))
    columns = max(1, min(columns, max(n, 1)))
    psize = figure_spec.get("panel_size") or figure_spec.get("chart_size") or [340, 270]
    if isinstance(psize, str):
        psize = [float(x) for x in re.split(r"[x×,]", psize)]
    pw, ph = float(psize[0]), float(psize[1])
    gap_x, gap_y = 18.0, 22.0
    outer = 10.0
    W = outer * 2 + columns * pw + (columns - 1) * gap_x
    fig_title_lines = []
    title_h = 0.0
    if figure_spec.get("title"):
        fig_title_lines = fonts.wrap_text(str(figure_spec["title"]), st["title_pt"],
                                          W * 0.92, weight="bold", max_lines=2)
        title_h = st["title_pt"] * fonts.PT * 2.2
        if len(fig_title_lines) > 1:
            title_h += (len(fig_title_lines) - 1) * st["title_pt"] * fonts.PT * 1.25

    # resolve blocks
    cds = []
    for i, block in enumerate(chart_blocks):
        cid = str(block.get("id") or chr(ord('a') + i))
        try:
            cd = resolve_chart_block(block, resolver, issues)
            cd["id"] = cid
            block["id"] = cid
            cds.append(cd)
        except ValueError as e:
            issues.error("CHART_BLOCK_REJECTED", "chart %s" % cid, str(e))
        except dataio.TableError as e:
            issues.error("TABLE_ERROR", "chart %s" % cid, str(e))
    if not cds:
        return None, [], [], {"reason": "no chart block could be resolved"}

    rows = (len(cds) + columns - 1) // columns
    n_last = len(cds) - (rows - 1) * columns
    grid_w = columns * pw + (columns - 1) * gap_x
    last_row_mode = str(figure_spec.get("last_row") or "left").strip().lower()
    if last_row_mode in ("center",):
        last_row_mode = "centre"
    if last_row_mode not in ("left", "span", "centre"):
        last_row_mode = "left"
    last_partial = rows > 1 and n_last < columns and last_row_mode != "left"
    H = outer * 2 + title_h + rows * ph + (rows - 1) * gap_y
    bgfig = None if str(figure_spec.get("background") or "").lower() in (
        "transparent", "alpha", "none") else "#ffffff"
    sc = scene.Scene(W, H, bg=bgfig, title=str(figure_spec.get("title") or ""),
                     desc="sciplot figure", lang=str(figure_spec.get("lang") or "en"))
    metas, datamaps = [], []
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    for i, cd in enumerate(cds):
        r_, c_ = divmod(i, columns)
        x0 = outer + c_ * (pw + gap_x)
        w = pw
        if last_partial and r_ == rows - 1:
            if n_last == 1 and columns >= 2:
                if last_row_mode == "span":
                    # a single leftover panel spans the full grid width so
                    # the bottom row carries no empty cell
                    w = grid_w
                else:
                    # centre: keep the panel's normal width, centred in the
                    # row, so "centre" and "span" stay distinct
                    x0 = outer + (grid_w - pw) / 2.0
            else:
                # centre a partially filled last row
                row_w = n_last * pw + (n_last - 1) * gap_x
                x0 = outer + (grid_w - row_w) / 2.0 + c_ * (pw + gap_x)
        panel = {"x0": x0,
                 "y0": outer + title_h + r_ * (ph + gap_y),
                 "w": w, "h": ph}
        try:
            geo, dm = build_chart_panel(sc, cd, panel, st, issues, letters[i % 26])
            datamaps.extend(dm)
            metas.append({"id": cd["id"], "letter": letters[i % 26], "panel": panel,
                          "type": cd["type"], "table": cd["table"].name,
                          "geo": {k: v for k, v in geo.items()
                                  if k in ("numeric_x", "log", "xlab", "ylab",
                                           "xunit", "yunit", "xdisp", "ydisp")},
                          "plot": list(geo["plot"]),
                          "yscale": {"lo": geo["yscale"].lo, "hi": geo["yscale"].hi,
                                     "kind": geo["yscale"].kind,
                                     "px_at_lo": geo["yscale"].px0 if hasattr(geo["yscale"], "px0") else None},
                          })
        except ValueError as e:
            issues.error("PANEL_FAILED", "chart %s" % cd["id"], str(e))
    if figure_spec.get("title"):
        sc.add("layer-title", {"kind": "text", "id": "figure-title",
                               "x": W / 2, "y": outer + st["title_pt"] * fonts.PT + 4,
                               "s": str(figure_spec["title"]), "lines": fig_title_lines,
                               "size_pt": st["title_pt"],
                               "weight": "bold", "fill": TEXT_COLOR, "anchor": "middle",
                               "role": "figure-title"})
    info = {"columns": columns, "rows": rows, "panel_size": [pw, ph],
            "style": st, "n_charts": len(cds),
            "print_width_mm": _resolve_width_mm(figure_spec, W, issues),
            "dpi": int(figure_spec.get("dpi") or 300),
            "lang": str(figure_spec.get("lang") or "en")}
    return sc, metas, datamaps, info
