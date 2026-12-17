"""Read-back verification for sciplot.

Verification runs in two directions and both must agree:

1. forward  - every mark element in the *shipped SVG* carries `data-src`
   (a source anchor) and `data-value`; the anchor is resolved against the
   source table and the two must denote the same number.
2. backward - the *geometry* of each mark in the SVG (bar edges, point
   centres, error-bar caps, heat-cell fill) is inverted through the axis
   scale recovered from the shipped y-tick labels, and the recovered value
   must equal `data-value`.

A mismatch in either direction fails the check `data_mapping_readback` or
`source_grounding`.  The report is written next to the figure and embedded
in result.json so a reviewer can re-run it against any export.
"""
from __future__ import annotations

import json
import math
import os
import re
import xml.etree.ElementTree as ET

import dataio
import fonts
import layout
import scene

NS = "{http://www.w3.org/2000/svg}"


# ----------------------------------------------------------------- parsing

def _strip(tag):
    return tag.split("}", 1)[-1] if tag.startswith("{") else tag


def parse_svg(path):
    """Return (root_attrs, els) where els maps element id -> dict."""
    tree = ET.parse(path)
    root = tree.getroot()
    root_attrs = dict(root.attrib)
    els = {}

    def visit(node, layer):
        for ch in node:
            tag = _strip(ch.tag)
            if tag == "g":
                gid = ch.attrib.get("id", "")
                visit(ch, gid or layer)
                continue
            eid = ch.attrib.get("id")
            if not eid:
                continue
            a = dict(ch.attrib)
            a["_tag"] = tag
            a["_layer"] = layer
            if tag == "text":
                txt = "".join(ch.itertext())
                tspans = [t for t in ch if _strip(t.tag) == "tspan"]
                a["_lines"] = ([t.text or "" for t in tspans] if tspans
                               else ([txt] if txt else []))
            els[eid] = a
    for ch in root:
        if _strip(ch.tag) == "g":
            visit(ch, ch.attrib.get("id", ""))
    return root_attrs, els


def _nospace(s):
    return re.sub(r"\s+", "", s or "")


def _f(el, key, default=None):
    if el is None:
        return default
    v = el.get(key)
    if v is None:
        return default
    try:
        return float(v)
    except ValueError:
        return default


# ------------------------------------------------------------- scale fit

def fit_yscale(els, pid, is_log=None):
    """Recover (kind, inv) from the shipped y tick labels of one panel.

    is_log: the panel's declared scale (from verify_metas); breaks ties when
    the tick labels alone cannot (e.g. two fallback ticks on a narrow log
    axis), and makes a log-declared panel verify against a log fit."""
    pts = []
    for eid, el in els.items():
        if el["_tag"] != "text" or not eid.startswith(pid + "-yticklabel-"):
            continue
        v = el.get("data-value")
        y = _f(el, "y")
        if v is None or y is None:
            continue
        fs = _f(el, "font-size", 0) or 0
        try:
            # layout draws tick labels at yscale(v) + 0.35 * font-size px;
            # remove that constant offset so the fit matches mark geometry
            pts.append((float(v), y - 0.35 * fs))
        except ValueError:
            continue
    if len(pts) < 2:
        return None
    pts.sort(key=lambda p: p[1])  # by y, ascending

    def lin_fit(xs):
        n = len(xs)
        mx = sum(x for x, _ in xs) / n
        my = sum(y for _, y in xs) / n
        den = sum((x - mx) ** 2 for x, _ in xs)
        if den <= 0:
            return None
        a = sum((x - mx) * (y - my) for x, y in xs) / den
        b = my - a * mx
        res = max(abs(a * x + b - y) for x, y in xs)
        return a, b, res

    lin = lin_fit(pts)
    pos = [(math.log10(v), y) for v, y in pts if v > 0]
    log = lin_fit(pos) if len(pos) == len(pts) and len(pos) >= 2 else None
    # SVG coordinates carry 2 decimals, so even a perfect log fit leaves a
    # ~0.01px residual; require the log fit to beat the linear one by 10x
    # (capped at 0.05px), or to be the panel's declared scale
    if log and log[2] < 0.05 and (is_log or (lin and log[2] < lin[2] * 0.1)):
        a, b, _ = log
        return {"kind": "log", "inv": lambda y: 10.0 ** ((y - b) / a),
                "a": a, "b": b}
    if lin:
        a, b, _ = lin
        return {"kind": "linear", "inv": lambda y: (y - b) / a, "a": a, "b": b}
    return None


# ---------------------------------------------------------------- helpers

def _num(s):
    try:
        return float(str(s).strip())
    except Exception:
        return None


def _rel_ok(got, want, rel=2e-3, abs_tol=1e-6):
    if got is None or want is None:
        return False
    return abs(got - want) <= max(abs_tol, rel * max(abs(got), abs(want), 1e-9))


# ------------------------------------------------------------ the report

class Check:
    def __init__(self, name):
        self.name = name
        self.rows = []  # (status, where, detail)

    def add(self, status, where, detail=""):
        self.rows.append((status, where, detail))

    def out(self):
        sts = [s for s, _, _ in self.rows]
        if not sts:
            st = "warn"  # nothing observed at all
        elif "fail" in sts:
            st = "fail"
        elif "warn" in sts:
            st = "warn"
        else:
            st = "pass"
        return {"name": self.name, "status": st,
                "rows": [{"status": s, "where": w, "detail": d} for s, w, d in self.rows]}


def _box_quartiles(sorted_vals):
    """Linear-interpolation quartiles, same method as layout._quartiles."""
    def q(p):
        n = len(sorted_vals)
        if n == 1:
            return sorted_vals[0]
        pos = p * (n - 1)
        lo = int(pos)
        hi = min(lo + 1, n - 1)
        frac = pos - lo
        return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac
    return q(0.25), q(0.5), q(0.75)


def verify(svg_path, metas, datamaps, resolver, blocks, style,
           export_facts=None, rebuilt_svg=None, formats=None):
    """Run all read-back checks.  Returns a report dict."""
    rep = {"checks": [], "counts": {}, "status": "cannot_determine",
           "svg_path": svg_path}
    checks = []
    try:
        root_attrs, els = parse_svg(svg_path)
    except Exception as e:
        c = Check("svg_structure")
        c.add("fail", svg_path, "SVG could not be parsed: %s" % e)
        checks.append(c)
        rep["checks"] = [c.out()]
        rep["counts"] = {"fail": 1}
        rep["status"] = "failed"
        return rep

    c = Check("svg_structure")
    vb = root_attrs.get("viewBox", "")
    if not vb or not root_attrs.get("width"):
        c.add("fail", svg_path, "missing viewBox/width on <svg>")
    else:
        c.add("pass", svg_path, "viewBox=%s width=%s height=%s"
              % (vb, root_attrs.get("width"), root_attrs.get("height")))
    W, H = [float(x) for x in vb.split()[2:4]] if vb else (0, 0)
    checks.append(c)
    if W <= 0:
        W, H = scene.px_to_mm(0), 0

    by_pid = {}
    for m in metas:
        by_pid[str(m.get("id"))] = m
    # chart-geometry checks only apply to chart panels; diagram nodes are
    # checked by source_grounding / layout_text_fit / export_facts instead
    chart_pids = {p for p, m in by_pid.items()
                  if m.get("type") in ("bar", "line", "scatter", "heat", "box")}
    blocks_by_id = {str(b.get("id") or chr(ord('a') + i)): b
                    for i, b in enumerate(blocks or [])}

    # ---- 1. source grounding (forward: data-src -> table cell) -----------
    c = Check("source_grounding")
    n_checked = n_fail = 0
    for eid, el in sorted(els.items()):
        if el.get("_layer") not in ("layer-marks", "layer-errorbars"):
            continue
        src = el.get("data-src")
        dv = el.get("data-value")
        if not src:
            if el.get("data-role") in ("bar", "point", "heat-cell"):
                c.add("fail", eid, "mark element has no data-src anchor")
            continue
        n_checked += 1
        try:
            info = resolver.resolve(src)
        except Exception as e:
            c.add("fail", eid, "anchor %s does not resolve: %s" % (src, e))
            n_fail += 1
            continue
        want = _num(dv)
        if info.get("kind") == "table":
            if el.get("data-computed") == "true":
                # mean of the cited rows in the y column
                blk = _block_for(eid, by_pid, blocks_by_id)
                t = resolver.find_table(info["table"])
                ycol = None
                if blk is not None:
                    try:
                        ycol = t.col(blk.get("y"))
                    except Exception:
                        ycol = None
                rows = [int(x) for x in (el.get("data-rows") or "").split(",") if x]
                vals = []
                for r in rows:
                    rowv = t.row(r)
                    v = _num(rowv.get(ycol)) if ycol else None
                    if v is None and ycol:
                        v = _num(rowv.get(ycol.split("(")[0].strip()))
                    if v is not None:
                        vals.append(v)
                if not vals:
                    c.add("fail", eid, "computed mark: no numeric rows %s" % rows)
                    n_fail += 1
                elif el.get("data-stat") == "box":
                    sv = sorted(vals)
                    q1, med, q3 = _box_quartiles(sv)
                    iqr = q3 - q1
                    lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                    inside = [v for v in vals if lo_f <= v <= hi_f]
                    wlo = min(inside) if inside else q1
                    whi = max(inside) if inside else q3
                    pairs = (("q1", q1, el.get("data-q1")),
                             ("median", med, want),
                             ("q3", q3, el.get("data-q3")),
                             ("whisker-lo", wlo, el.get("data-wlo")),
                             ("whisker-hi", whi, el.get("data-whi")))
                    # The stored q1/med/q3/whisker attributes are display-rounded
                    # to 4 significant digits (layout.fmt_num), while gv is full
                    # precision, so the comparison must allow the display rounding
                    # (~5e-4 relative); 1e-3 still rejects genuine row mismatches.
                    bad = ["%s: drawn %s != recomputed %s" % (nm, wv, round(gv, 6))
                           for nm, gv, wv in pairs
                           if wv is None or not _rel_ok(gv, _num(wv), 1e-3)]
                    if bad:
                        c.add("fail", eid, "box stats mismatch rows %s: %s"
                              % (rows, "; ".join(bad)))
                        n_fail += 1
                    else:
                        c.add("pass", eid,
                              "box stats re-derived from rows %s (q1=%s med=%s q3=%s)"
                              % (rows, round(q1, 6), round(med, 6), round(q3, 6)))
                elif want is None or not _rel_ok(sum(vals) / len(vals), want, 1e-3):
                    c.add("fail", eid, "computed value %s != mean(rows %s)=%s"
                          % (dv, rows, sum(vals) / len(vals) if vals else None))
                    n_fail += 1
                else:
                    c.add("pass", eid, "computed mean of rows %s = %s" % (rows, dv))
            else:
                got = _num(info.get("value"))
                if want is None:
                    c.add("pass", eid, "anchor resolves; data-value absent")
                elif got is None:
                    c.add("fail", eid, "anchor %s value is not numeric (%r)"
                          % (src, info.get("value")))
                    n_fail += 1
                elif not _rel_ok(got, want, 1e-6):
                    c.add("fail", eid, "data-value %s != source %s (%s)"
                          % (dv, got, src))
                    n_fail += 1
                else:
                    c.add("pass", eid, "%s == %s" % (dv, src))
        else:
            c.add("pass", eid, "text anchor resolves")
    if n_fail == 0 and n_checked:
        c.add("pass", "(summary)", "%d/%d marks grounded in source cells"
              % (n_checked - 0, n_checked))
    checks.append(c)

    # ---- 2. read-back geometry (backward: SVG geometry -> value) ---------
    c = Check("data_mapping_readback")
    dm_by_svg = {}
    for row in datamaps or []:
        if row.get("svg_id"):
            dm_by_svg.setdefault(row["svg_id"], []).append(row)
    n_ok = n_fail = 0
    for pid in sorted(chart_pids):
        meta = by_pid[pid]
        sc_fit = fit_yscale(els, pid,
                                is_log=bool(meta.get("geo", {}).get("log")))
        if meta.get("type") == "heat":
            frame = els.get(pid + "-cbar-frame")
            lo = _num((frame or {}).get("data-lo"))
            hi = _num((frame or {}).get("data-hi"))
            cmap = (frame or {}).get("data-cmap") or style.get("cmap", "viridis")
            for eid, el in els.items():
                if not eid.startswith(pid + "-heat-") or "-heatm-" in eid or "-heatnr-" in eid:
                    continue
                if el["_tag"] != "rect":
                    continue
                rows = dm_by_svg.get(eid, [])
                want = _num(el.get("data-value"))
                if want is None and rows:
                    want = _num(rows[0].get("y"))
                if want is None:
                    continue
                if lo is None or hi is None:
                    c.add("warn", eid, "colour bar range not recorded; skip colour readback")
                    continue
                t = (want - lo) / (hi - lo) if hi != lo else 0.5
                exp = layout.colormap(cmap, t).lower()
                got = (el.get("fill") or "").lower()
                if got == exp:
                    n_ok += 1
                    c.add("pass", eid, "fill %s matches value %s on [%s,%s]"
                          % (got, want, lo, hi))
                else:
                    n_fail += 1
                    c.add("fail", eid, "fill %s != expected %s for value %s"
                          % (got, exp, want))
            checks.append(c)
            continue
        if sc_fit is None:
            c.add("fail", pid, "cannot recover y scale from tick labels")
            continue
        inv = sc_fit["inv"]
        zero_y = _f(els.get(pid + "-zeroline"), "y1")
        if zero_y is None:
            zero_y = _f(els.get(pid + "-axis-x"), "y1")
        # bars
        for eid, el in els.items():
            if not eid.startswith(pid + "-bar-") or el["_tag"] != "rect":
                continue
            y0, y1 = _f(el, "y"), _f(el, "y") + _f(el, "height", _f(el, "h", 0))
            want = _num(el.get("data-value"))
            if want is None:
                rows = dm_by_svg.get(eid, [])
                want = _num(rows[0].get("y")) if rows else None
            if want is None or zero_y is None:
                continue
            if el.get("data-clamped"):
                # not counted in n_ok: the hairline geometry deliberately does
                # not invert to the data value
                c.add("pass", eid, "value %s is below pixel resolution on this "
                      "axis; drawn as a 0.4px hairline clamped to the zero line"
                      % want)
                continue
            if want >= 0:
                got = inv(y0)
                if abs(y1 - zero_y) > 0.06:
                    c.add("fail", eid, "bar top at %s but base %s != zero line %s"
                          % (y0, y1, zero_y))
            else:
                got = inv(y1)
                if abs(y0 - zero_y) > 0.06:
                    c.add("fail", eid, "bar base %s != zero line %s" % (y0, zero_y))
            if _rel_ok(got, want, 2e-3):
                n_ok += 1
                c.add("pass", eid, "geometry %s == data %s" % (round(got, 4), want))
            else:
                n_fail += 1
                c.add("fail", eid, "geometry inverts to %s but data-value is %s"
                      % (round(got, 4), want))
        # box plots: quartile edges and the median line
        for eid, el in els.items():
            if not eid.startswith(pid + "-box-") or el["_tag"] != "rect":
                continue
            q1v = _num(el.get("data-q1"))
            q3v = _num(el.get("data-q3"))
            y_top = _f(el, "y")
            y_bot = _f(el, "y") + _f(el, "height", 0)
            if q3v is not None and y_top is not None:
                got = inv(y_top)
                if _rel_ok(got, q3v, 2e-3):
                    n_ok += 1
                    c.add("pass", eid, "box top inverts to %s == q3 %s"
                          % (round(got, 4), q3v))
                else:
                    n_fail += 1
                    c.add("fail", eid, "box top inverts to %s != q3 %s"
                          % (round(got, 4), q3v))
            if q1v is not None and y_bot is not None:
                got = inv(y_bot)
                if q1v == q3v:
                    # A zero-IQR box is drawn with a 0.5 px visibility minimum,
                    # so its bottom edge is a rendering aid rather than a data
                    # position; the top edge above already pins q1 == q3.
                    n_ok += 1
                    c.add("pass", eid, "box degenerate (q1 == q3 == %s): bottom "
                          "edge is the visibility minimum, top edge pins the value"
                          % (q1v))
                elif _rel_ok(got, q1v, 2e-3):
                    n_ok += 1
                    c.add("pass", eid, "box bottom inverts to %s == q1 %s"
                          % (round(got, 4), q1v))
                else:
                    n_fail += 1
                    c.add("fail", eid, "box bottom inverts to %s != q1 %s"
                          % (round(got, 4), q1v))
        for eid, el in els.items():
            if not eid.startswith(pid + "-boxmed-") or el["_tag"] != "line":
                continue
            want = _num(el.get("data-value"))
            if want is None:
                continue
            got = inv(_f(el, "y1"))
            if _rel_ok(got, want, 2e-3):
                n_ok += 1
                c.add("pass", eid, "median line inverts to %s == data %s"
                      % (round(got, 4), want))
            else:
                n_fail += 1
                c.add("fail", eid, "median line inverts to %s != data %s"
                      % (round(got, 4), want))
        # points (line/scatter)
        for eid, el in els.items():
            if not eid.startswith(pid + "-pt-") or el["_tag"] != "circle":
                continue
            want = _num(el.get("data-value"))
            if want is None:
                rows = dm_by_svg.get(eid, [])
                want = _num(rows[0].get("y")) if rows else None
            got = inv(_f(el, "cy"))
            if want is None:
                continue
            if _rel_ok(got, want, 2e-3):
                n_ok += 1
                c.add("pass", eid, "cy inverts to %s == data %s" % (round(got, 4), want))
            else:
                n_fail += 1
                c.add("fail", eid, "cy inverts to %s but data-value is %s"
                      % (round(got, 4), want))
        # line runs: every vertex must equal one drawn value of its series
        series_vals = {}
        for eid, el in els.items():
            if eid.startswith(pid + "-pt-") and el["_tag"] == "circle":
                v = _num(el.get("data-value"))
                if v is not None:
                    series_vals.setdefault(el.get("data-series"), []).append(v)
        for eid, el in els.items():
            if not eid.startswith(pid + "-line-") or el["_tag"] != "polyline":
                continue
            pts = [p.split(",") for p in (el.get("points") or "").split()]
            for px, py in pts:
                v = inv(float(py))
                ok = any(_rel_ok(v, sv, 2e-3) for sv in series_vals.get(el.get("data-series"), []))
                if ok:
                    n_ok += 1
                else:
                    n_fail += 1
                    c.add("fail", eid, "vertex y=%s inverts to %s, not a drawn value of series %s"
                          % (py, round(v, 4), el.get("data-series")))
    if n_fail == 0 and n_ok:
        c.add("pass", "(summary)", "%d mark geometries invert to their data-values" % n_ok)
    checks.append(c)

    # ---- 3. error bars ----------------------------------------------------
    c = Check("error_bars_readback")
    for pid in sorted(chart_pids):
        meta = by_pid[pid]
        sc_fit = fit_yscale(els, pid,
                                is_log=bool(meta.get("geo", {}).get("log")))
        if sc_fit is None:
            continue
        inv = sc_fit["inv"]
        for row in datamaps or []:
            if row.get("chart") != pid:
                continue
            lo_v = _num(row.get("lo"))
            hi_v = _num(row.get("hi"))
            err = _num(row.get("err"))
            if err is None and lo_v is None and hi_v is None:
                continue
            if not row.get("drawn"):
                continue
            v = _num(row.get("y"))
            if lo_v is not None or hi_v is not None:
                # reported interval endpoints override the +/-err bar
                top = hi_v if hi_v is not None else v
                bot = lo_v if lo_v is not None else v
                kind_label = "interval"
            elif v is None or err is None:
                continue
            elif row.get("err_kind") == "range":
                top, bot = v + err, v
                kind_label = row.get("err_kind")
            else:
                top, bot = v + err, v - err
                kind_label = row.get("err_kind")
            # find candidate error bars at the mark's x
            xmark = None
            mel = els.get(row.get("svg_id") or "")
            if mel is not None:
                if mel["_tag"] == "rect":
                    xmark = _f(mel, "x") + _f(mel, "width", _f(mel, "w", 0)) / 2
                elif mel["_tag"] == "circle":
                    xmark = _f(mel, "cx")
            cands = []
            for eid, el in els.items():
                if not eid.startswith(pid + "-eb-") or not eid.endswith(("-top", "-bot")):
                    continue
                stem = eid.rsplit("-", 1)[0]
                xmid = (_f(el, "x1", 0) + _f(el, "x2", 0)) / 2
                if xmark is not None and abs(xmid - xmark) > 0.6:
                    continue
                cands.append((stem, el))
            stems = sorted({s for s, _ in cands})
            hit = False
            for stem in stems:
                et = els.get(stem + "-top")
                eb = els.get(stem + "-bot")
                if et is None or eb is None:
                    continue
                gt, gb = inv(_f(et, "y1")), inv(_f(eb, "y1"))
                if _rel_ok(gt, top, 5e-3) and _rel_ok(gb, bot, 5e-3):
                    hit = True
                    c.add("pass", stem, "caps %s/%s == %s %s (%s)"
                          % (round(gt, 4), round(gb, 4), v,
                             "+/-%s" % err if kind_label != "interval"
                             else "[%s, %s]" % (bot, top), kind_label))
                    break
            if not hit:
                c.add("fail", pid, "no error bar with caps %s/%s found at mark %s"
                      % (round(top, 4), round(bot, 4), row.get("svg_id")))
    checks.append(c)

    # ---- 4. significance marks --------------------------------------------
    c = Check("significance_marks")
    want_sig = {}
    for row in datamaps or []:
        if row.get("drawn") and row.get("sig"):
            want_sig[str(row["sig"])] = want_sig.get(str(row["sig"]), 0) + 1
    got_sig = {}
    for eid, el in els.items():
        if el["_tag"] == "text" and re.match(r"^[a-z]-sig-\d+$", eid):
            txt = "".join(el.get("_lines") or []).strip()
            got_sig[txt] = got_sig.get(txt, 0) + 1
    if want_sig == got_sig:
        c.add("pass", "(all)", "significance texts %s match datamap" % sorted(want_sig))
    else:
        c.add("fail", "(all)", "sig texts in SVG %s != datamap %s" % (got_sig, want_sig))
    checks.append(c)

    # ---- 4b. sample size consistency ---------------------------------------
    # The rubric asks whether the sample size matches the figure notes.  A
    # chart block may declare `n` (replicates per category); every drawn mark
    # then carries the number of source values behind it in datamap.csv (the
    # `n` column), and this check compares the declaration with the marks.
    c = Check("sample_size_consistency")
    n_by_pid = {}
    for row in datamaps or []:
        if not row.get("drawn"):
            continue
        nv = row.get("n")
        if nv is None or nv == "":
            continue
        try:
            nv = int(nv)
        except (TypeError, ValueError):
            continue
        d = n_by_pid.setdefault(str(row.get("chart") or ""), {})
        d[nv] = d.get(nv, 0) + 1
    claimed = False
    for bid, block in (blocks_by_id or {}).items():
        if not isinstance(block, dict) or "n" not in block:
            continue
        claimed = True
        try:
            claim = int(block.get("n"))
        except (TypeError, ValueError):
            c.add("warn", bid, "declared n %r is not an integer; check skipped"
                  % (block.get("n"),))
            continue
        actual = n_by_pid.get(bid) or {}
        if not actual:
            c.add("warn", bid, "declared n=%d but no drawn mark carries an n"
                  % claim)
            continue
        bad = {k: v for k, v in sorted(actual.items()) if k != claim}
        if bad:
            c.add("warn", bid,
                  "declared n=%d but %d drawn mark(s) carry other sample "
                  "sizes (%s); fix the declared n or the data"
                  % (claim, sum(bad.values()),
                     ", ".join("n=%d x%d" % (k, v) for k, v in bad.items())))
        else:
            c.add("pass", bid, "declared n=%d matches every drawn mark" % claim)
    if not chart_pids:
        c.add("pass", "(none)", "no chart panels; sample sizes not applicable")
    elif not claimed:
        c.add("pass", "(all)",
              "no n declared in the chart blocks; each drawn mark's sample "
              "size is recorded in the datamap.csv `n` column")
    checks.append(c)

    # ---- 5. legend ---------------------------------------------------------
    c = Check("legend_matches_series")
    for pid in sorted(chart_pids):
        if (by_pid.get(pid) or {}).get("type") == "heat":
            c.add("pass", pid, "heat panel: legend is the colour bar")
            continue
        drawn = []
        for row in datamaps or []:
            if row.get("chart") == pid and row.get("drawn") and row.get("series"):
                if row["series"] not in drawn:
                    drawn.append(row["series"])
        leg = []
        for eid, el in els.items():
            if el["_tag"] == "text" and eid.startswith(pid + "-leglabel-"):
                leg.append(el.get("data-series")
                           or _nospace("".join(el.get("_lines") or [])))
        if len(drawn) > 1:
            drawn_cmp = sorted(_nospace(s) for s in drawn)
            if sorted(_nospace(s) for s in leg) == drawn_cmp:
                c.add("pass", pid, "legend labels %s == series" % leg)
            else:
                c.add("fail", pid, "legend %s != series %s"
                      % (leg, drawn_cmp))
        elif leg:
            c.add("warn", pid, "legend present for single series %s" % leg)
        else:
            c.add("pass", pid, "no multi-series legend required")
    checks.append(c)

    # ---- 6. zero-based bars + axis contains data --------------------------
    c6 = Check("zero_based_bars")
    c7 = Check("axis_contains_data")
    for pid in sorted(chart_pids):
        meta = by_pid[pid]
        sc_fit = fit_yscale(els, pid,
                                is_log=bool(meta.get("geo", {}).get("log")))
        zero_y = _f(els.get(pid + "-zeroline"), "y1")
        if zero_y is None:
            zero_y = _f(els.get(pid + "-axis-x"), "y1")
        if meta.get("type") == "bar":
            for eid, el in els.items():
                if not eid.startswith(pid + "-bar-") or el["_tag"] != "rect":
                    continue
                y0, y1 = _f(el, "y"), _f(el, "y") + _f(el, "height", _f(el, "h", 0))
                v = _num(el.get("data-value"))
                if v is None:
                    continue
                base = y1 if v >= 0 else y0
                if zero_y is None or abs(base - zero_y) > 0.06:
                    c6.add("fail", eid, "bar base %s != zero %s" % (base, zero_y))
                else:
                    c6.add("pass", eid, "base at zero")
        if sc_fit is None:
            continue
        ytop = _f(els.get(pid + "-axis-y"), "y1")
        ybot = _f(els.get(pid + "-axis-x"), "y1")
        if ytop is None or ybot is None:
            continue
        lo_v, hi_v = sc_fit["inv"](ybot), sc_fit["inv"](ytop)
        if lo_v > hi_v:
            lo_v, hi_v = hi_v, lo_v
        for eid, el in els.items():
            if not eid.startswith(pid + "-"):
                continue
            if el["_layer"] != "layer-marks" or el.get("data-value") is None:
                continue
            v = _num(el.get("data-value"))
            if v is None:
                continue
            tol = max(1e-6, 2e-3 * max(abs(lo_v), abs(hi_v), abs(v)))
            if lo_v - tol <= v <= hi_v + tol:
                c7.add("pass", eid, "%s inside axis [%s, %s]" % (v, round(lo_v, 3), round(hi_v, 3)))
            else:
                c7.add("fail", eid, "%s outside axis range [%s, %s]"
                       % (v, round(lo_v, 3), round(hi_v, 3)))
    checks += [c6, c7]

    # ---- 8. numbers / units provenance ------------------------------------
    c = Check("numbers_units_provenance")
    for pid in sorted(chart_pids):
        blk = blocks_by_id.get(pid)
        if blk is None:
            continue
        try:
            tref = str(blk.get("data") or "").removeprefix("D:")
            t = resolver.find_table(tref)
        except Exception as e:
            c.add("fail", pid, "table %r not found: %s" % (blk.get("data"), e))
            continue
        ylab = els.get(pid + "-ylabel")
        xlab = els.get(pid + "-xlabel")
        ycol = None
        try:
            ycol = t.col(blk.get("y"))
        except Exception:
            pass
        if ylab is not None:
            txt = "".join(ylab.get("_lines") or [])
            unit = t.unit_of(ycol) if ycol else None
            cbar = els.get(pid + "-cbarlabel")
            cbtxt = "".join(cbar.get("_lines") or []) if cbar is not None else ""
            if unit and unit not in txt and unit not in cbtxt:
                c.add("fail", pid + "-ylabel",
                      "y label %r and colour-bar title %r miss unit %r from header %r"
                      % (txt, cbtxt, unit, ycol))
            else:
                c.add("pass", pid + "-ylabel",
                      "%r keeps unit %r" % (txt or cbtxt, unit))
        if xlab is not None:
            txt = "".join(xlab.get("_lines") or [])
            try:
                xcol = t.col(blk.get("x"))
            except Exception:
                xcol = None
            xunit = t.unit_of(xcol) if xcol else None
            if xunit and xunit not in txt:
                c.add("warn", pid + "-xlabel", "x label %r missing unit %r" % (txt, xunit))
            else:
                c.add("pass", pid + "-xlabel", "%r with unit %r" % (txt, xunit))
        # tick label text vs data-value
        for eid, el in els.items():
            if el["_tag"] != "text" or not eid.startswith(pid + "-yticklabel-"):
                continue
            txt = "".join(el.get("_lines") or []).strip()
            v = _num(el.get("data-value"))
            tv = _num(txt)
            if v is None or tv is None:
                continue
            if abs(tv - v) <= 0.51 + 1e-9:
                c.add("pass", eid, "tick text %r ~ value %s" % (txt, v))
            else:
                c.add("fail", eid, "tick text %r inconsistent with value %s" % (txt, v))
    checks.append(c)

    # ---- 9. layout text fit -------------------------------------------------
    c = Check("layout_text_fit")
    n_bad = 0
    for eid, el in els.items():
        if el["_tag"] != "text":
            continue
        lines = el.get("_lines") or []
        size_px = _f(el, "font-size", 12)
        size_pt = size_px / fonts.PT
        anchor = el.get("text-anchor", "start")
        rot = None
        tr = el.get("transform") or ""
        m = re.match(r"rotate\(([-\d.]+)", tr)
        if m:
            rot = float(m.group(1))
        fake = {"kind": "text", "x": _f(el, "x", 0), "y": _f(el, "y", 0),
                "lines": lines or ["".join(el.itertext()) if False else (lines[0] if lines else "")],
                "size_pt": size_pt, "anchor": anchor, "rotate": rot}
        box = scene.text_bbox(fake)
        if box[0] < -1 or box[1] < -1 or box[2] > W + 1 or box[3] > H + 1:
            n_bad += 1
            c.add("fail", eid, "text %r bbox %s outside figure %sx%s"
                  % ((lines or [""])[0][:24], [round(x, 1) for x in box], W, H))
    if n_bad == 0:
        c.add("pass", "(all)", "all %d text elements inside the figure"
              % sum(1 for e in els.values() if e["_tag"] == "text"))
    checks.append(c)

    # ---- 9b. label occlusion (severe text-on-text overlap) -------------------
    # Warn level, conservative threshold: an axis-aligned bbox overstates the
    # coverage of rotated text, so rotated elements are excluded from pairing
    # instead of guessed at, and only overlaps covering at least half of the
    # smaller label box over a >=2x2 px intersection are reported.
    c = Check("label_occlusion")
    boxes = []
    for eid, el in els.items():
        if el["_tag"] != "text":
            continue
        lines = el.get("_lines") or []
        txt = "".join(lines).strip()
        if not txt:
            continue
        tr = el.get("transform") or ""
        if re.match(r"rotate\(", tr):
            continue
        size_px = _f(el, "font-size", 12)
        fake = {"kind": "text", "x": _f(el, "x", 0), "y": _f(el, "y", 0),
                "lines": lines or [txt], "size_pt": size_px / fonts.PT,
                "anchor": el.get("text-anchor", "start")}
        box = scene.text_bbox(fake)
        w = box[2] - box[0]
        h = box[3] - box[1]
        if w <= 0.5 or h <= 0.5:
            continue
        boxes.append((eid, box, txt[:24], w * h))
    n_occ = 0
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            eid_a, box_a, txt_a, area_a = boxes[i]
            eid_b, box_b, txt_b, area_b = boxes[j]
            ix = min(box_a[2], box_b[2]) - max(box_a[0], box_b[0])
            iy = min(box_a[3], box_b[3]) - max(box_a[1], box_b[1])
            if ix < 2.0 or iy < 2.0:
                continue
            cov = (ix * iy) / min(area_a, area_b)
            if cov < 0.5:
                continue
            n_occ += 1
            if area_a <= area_b:
                occ_eid, occ_txt, by_eid, by_txt = eid_a, txt_a, eid_b, txt_b
            else:
                occ_eid, occ_txt, by_eid, by_txt = eid_b, txt_b, eid_a, txt_a
            c.add("warn", occ_eid, "%r overlaps %r: %.0f%% of the smaller "
                  "bbox is covered" % (occ_txt, by_txt, 100 * cov))
    if n_occ == 0:
        c.add("pass", "(all)", "no severe text-on-text occlusion among "
              "%d upright labels" % len(boxes))
    checks.append(c)

    # ---- 10. export facts + print size + contrast ---------------------------
    c = Check("export_facts")
    ef = export_facts or {}
    want = set(formats) if formats else {"svg", "png", "pdf"}
    if not ef and want & {"png", "pdf"}:
        c.add("warn", "(all)", "no export facts supplied to verify()")
    if not os.path.exists(svg_path):
        c.add("fail", svg_path, "missing")
    else:
        c.add("pass", svg_path, "%d bytes" % os.path.getsize(svg_path))
    png = ef.get("png") or {}
    pdf = ef.get("pdf") or {}
    if "png" not in want:
        c.add("pass", "png", "PNG not requested for this figure")
    elif png:
        if png.get("size_px") and png.get("dpi"):
            c.add("pass", png.get("path", "png"), "%s px @ %d dpi (%.1f mm wide)"
                  % (png["size_px"], png["dpi"], png.get("width_mm", 0)))
        else:
            c.add("fail", "png", "missing size/dpi facts")
    elif not ef:
        pass
    else:
        c.add("fail", "png", "no PNG export facts")
    if "pdf" not in want:
        c.add("pass", "pdf", "PDF not requested for this figure")
    elif pdf:
        if pdf.get("pages") == 1 and pdf.get("size_pt"):
            c.add("pass", pdf.get("path", "pdf"), "1 page %s pt, fonts %s"
                  % (pdf["size_pt"], pdf.get("fonts_embedded")))
        else:
            c.add("fail", "pdf", "unexpected page/font facts %s" % pdf)
    elif not ef:
        pass
    else:
        c.add("fail", "pdf", "no PDF export facts")
    checks.append(c)

    c = Check("fonts_and_contrast")
    cjk_text = []
    for eid, el in els.items():
        if el["_tag"] != "text":
            continue
        txt = "".join(el.get("_lines") or [])
        if fonts.contains_cjk(txt):
            cjk_text.append(eid)
    if cjk_text:
        f = fonts.discover()
        cjk_sys = f.get("cjk")
        if cjk_sys:
            det = "%d CJK texts, system CJK font %s" % (
                len(cjk_text), fonts.cjk_family_name(cjk_sys))
            if f.get("cjk_validated") is False:
                det += " (glyph coverage unverified)"
            c.add("pass", "(cjk)", det)
        else:
            bad, ok_parts = [], []
            for kind in ("png", "tiff", "pdf"):
                if kind not in want:
                    continue
                ff = ef.get(kind)
                if not ff:
                    continue
                src = ff.get("cjk_source")
                if src in ("system", "pymupdf_builtin"):
                    ok_parts.append("%s via %s" % (kind, src))
                else:
                    bad.append("%s (%s)" % (kind, src or "unknown"))
            if bad:
                c.add("warn", "(cjk)",
                      "%d CJK texts but no CJK font on this system and %s "
                      "cannot render CJK glyphs; install fonts-noto-cjk (or "
                      "drop a CJK TTF/OTF/TTC into /usr/share/fonts) and "
                      "rerun" % (len(cjk_text), ", ".join(bad)))
            elif ok_parts:
                c.add("pass", "(cjk)",
                      "%d CJK texts; %s; SVG ships a cross-platform CJK "
                      "font stack" % (len(cjk_text), ", ".join(ok_parts)))
            else:
                c.add("warn", "(cjk)",
                      "%d CJK texts but no CJK font found and no export "
                      "facts to verify; the SVG carries a cross-platform "
                      "CJK stack, raster/PDF glyph coverage depends on the "
                      "export environment" % len(cjk_text))
    else:
        c.add("pass", "(fonts)", "no CJK text in figure")
    # contrast of text against white bg
    bad = 0
    for eid, el in els.items():
        if el["_tag"] != "text":
            continue
        fill = el.get("fill", "#111111")
        try:
            ratio = scene.contrast(fill, "#ffffff")
        except Exception:
            continue
        if ratio < 3.0:
            bad += 1
            c.add("fail", eid, "text fill %s contrast %.2f < 3.0 on white" % (fill, ratio))
    if bad == 0:
        c.add("pass", "(contrast)", "all text fills >= 3.0:1 on white")
    checks.append(c)

    # ---- 11b. diagram grounding: nodes + typed edges re-derived -------------
    c = Check("diagram_grounding")
    import diagram
    node_labels = {}
    edge_els = []
    for eid, el in els.items():
        if el.get("data-role") == "node-label":
            nid = el.get("data-node")
            if nid:
                node_labels[nid] = "".join(el.get("_lines") or []).strip()
        elif el.get("data-role") == "edge" and el["_tag"] == "line":
            edge_els.append(eid)
    if not node_labels and not edge_els:
        c.add("pass", "(none)", "no diagram elements in this SVG")
    else:
        for eid, el in sorted(els.items()):
            if el.get("data-role") != "node-label":
                continue
            src = el.get("data-src")
            lab = "".join(el.get("_lines") or []).strip()
            if not src:
                c.add("warn", eid, "node label %r carries no data-src "
                       "(generic or ungrounded wording, flagged at build)"
                       % lab)
                continue
            try:
                info = resolver.resolve(src)
            except Exception as e:
                c.add("fail", eid, "anchor %s does not resolve: %s" % (src, e))
                continue
            hay = diagram._norm(
                info.get("text", "") if info.get("kind") == "text"
                else "".join(str(v) for v in info.get("values", []) or []))
            if diagram._norm(lab) in hay:
                c.add("pass", eid, "label %r occurs in %s" % (lab, src))
            else:
                c.add("warn", eid, "label %r not found in cited source %s; "
                      "drawn and flagged at build" % (lab, src))
        for eid in sorted(edge_els):
            el = els[eid]
            src = el.get("data-src")
            kind = (el.get("data-kind") or "").strip()
            a, b = el.get("data-from"), el.get("data-to")
            if not src:
                c.add("warn", eid, "edge %s->%s carries no data-src (generic "
                       "or ungrounded wording); flagged at build" % (a, b))
                continue
            try:
                info = resolver.resolve(src)
            except Exception as e:
                c.add("fail", eid, "anchor %s does not resolve: %s" % (src, e))
                continue
            page = info.get("text", "") if info.get("kind") == "text" \
                else "".join(str(v) for v in info.get("values", []) or [])
            status, detail = diagram._edge_grounding(
                kind, node_labels.get(a, ""), node_labels.get(b, ""), page)
            if status in ("miss", "weak"):
                c.add("warn", eid, "edge %s->%s kind %r: %s; drawn and "
                      "flagged at build" % (a, b, kind or "-", detail))
            else:
                c.add("pass", eid, "edge %s->%s: %s" % (a, b, detail))
            kids = [k for k in els if k.startswith(eid + "-")]
            roles = [els[k].get("data-role") for k in kids]
            if kind == "inhibits":
                ok = "tbar" in roles and "arrowhead" not in roles
            elif kind == "binds":
                ok = roles.count("endtick") >= 2 and "arrowhead" not in roles
            elif kind == "phosphorylates":
                ok = "phospho-badge" in roles and \
                    ("arrowhead" in roles or el.get("data-arrow") == "0")
            elif el.get("data-arrow") == "0":
                ok = True
            elif kind in diagram.ARROW_KINDS:
                ok = "arrowhead" in roles
                if kind == "indirect" and ok:
                    ok = bool(el.get("stroke-dasharray"))
            else:
                ok = "arrowhead" in roles
            c.add("pass" if ok else "fail", eid + "-geom",
                  "edge geometry matches kind %r" % (kind or "plain") if ok
                  else "edge geometry inconsistent with kind %r (roles %s)"
                  % (kind or "plain", sorted({r for r in roles if r})))
    checks.append(c)

    # ---- 12. deterministic rebuild ------------------------------------------
    c = Check("deterministic_rebuild")
    if rebuilt_svg is None:
        c.add("warn", "(all)", "no rebuild comparison supplied")
    else:
        same = rebuilt_svg == open(svg_path, "r", encoding="utf-8").read()
        c.add("pass" if same else "fail", "(all)",
              "rebuild from same spec is byte-identical" if same
              else "rebuild differs from shipped SVG")
    checks.append(c)

    # Chart-geometry checks are not applicable when the figure has no chart
    # panels (diagram-only); record that explicitly so an empty check never
    # reads as an unobserved warning.  On a chart figure an empty check means
    # something went wrong, so it keeps warning - except where the subject is
    # legitimately absent (no error bars declared, no bar panels).
    _NA_DIAGRAM_ONLY = {
        "source_grounding": "no chart marks with data-src to ground",
        "data_mapping_readback": "no chart panels in this figure",
        "error_bars_readback": "no chart panels; error bars not applicable",
        "legend_matches_series": "no chart panels; legend not applicable",
        "zero_based_bars": "no chart panels; no bars to check",
        "axis_contains_data": "no chart panels in this figure",
        "numbers_units_provenance": "no chart panels with axis labels",
    }
    if not chart_pids:
        for ck in checks:
            if not ck.rows and ck.name in _NA_DIAGRAM_ONLY:
                ck.add("pass", "(none)", _NA_DIAGRAM_ONLY[ck.name])
    else:
        for ck in checks:
            if ck.rows:
                continue
            if ck.name == "error_bars_readback":
                declared = False
                for row in datamaps or []:
                    for key in ("err", "lo", "hi"):
                        v = row.get(key)
                        if v is not None and str(v).strip() != "":
                            declared = True
                if not declared:
                    ck.add("pass", "(none)",
                           "no error bars declared in the datamap")
            elif (ck.name == "zero_based_bars"
                  and not any((by_pid.get(p) or {}).get("type") == "bar"
                              for p in chart_pids)):
                ck.add("pass", "(none)", "no bar panels in this figure")

    # ---- aggregate -----------------------------------------------------------
    fails = sum(1 for ck in checks for r in ck.out()["rows"] if r["status"] == "fail")
    warns = sum(1 for ck in checks for r in ck.out()["rows"] if r["status"] == "warn")
    total = sum(len(ck.out()["rows"]) for ck in checks)
    rep["counts"] = {"checks": len(checks), "rows": total, "fail": fails, "warn": warns}
    if fails:
        rep["status"] = "failed"
    elif warns:
        rep["status"] = "partial"
    else:
        rep["status"] = "success"
    rep["checks"] = [ck.out() for ck in checks]
    return rep


def _block_for(eid, by_pid, blocks_by_id):
    pid = eid.split("-")[0]
    return blocks_by_id.get(pid)
