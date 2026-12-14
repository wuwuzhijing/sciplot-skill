#!/usr/bin/env python3
"""sciplot - create and edit publication-ready scientific data figures.

Single entry point for the whole pipeline.  Typical invocation by an agent:

    python3 sciplot.py inspect            # what does the case ask for?
    python3 sciplot.py probe              # environment: libraries, fonts, dirs
    python3 sciplot.py prepare            # inspect + flagged draft in one shot
    python3 sciplot.py draft              # flagged fallback figure (insurance)
    python3 sciplot.py make --spec spec.json
    python3 sciplot.py cites kinase       # find T: anchors in text sources

Environment (override with --input/--work/--out):
    SCI_INPUT  case materials dir      (default /input)
    SCI_WORK   scratch dir             (default /app/work/sciplot)
    SCI_OUT    artifact dir            (default /app/output)
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import auto
import dataio
import fonts
import layout
import report
import render
import scene
import svgedit
import verify
import versions
from layout import Issues, build_figure, make_style, style_names


def env_dirs(args):
    inp = args.input or os.environ.get("SCI_INPUT") or "/input"
    work = args.work or os.environ.get("SCI_WORK") or os.path.join(
        os.environ.get("SCI_WORKROOT", "/app/work"), "sciplot")
    out = args.out or os.environ.get("SCI_OUT") or "/app/output"
    return inp, work, out


def load_case(inp):
    p = os.path.join(inp, "case.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {}


def open_sources(inp, work):
    tables = dataio.index_tables(inp)
    texts = dataio.index_text_sources(inp)
    resolver = dataio.AnchorResolver(tables, texts, inp)
    return tables, texts, resolver


# ------------------------------------------------------------------ commands

def cmd_inspect(args):
    inp, work, out = env_dirs(args)
    case = load_case(inp)
    print("== case ==")
    print(json.dumps({k: case.get(k) for k in
                      ("case_id", "id", "title", "output_contract")
                      if k in case}, indent=2, ensure_ascii=False))
    for fn in ("task.md", "workorder.md", "WORKORDER.md"):
        p = os.path.join(inp, fn)
        if os.path.exists(p):
            txt = open(p, encoding="utf-8").read()
            print("== %s (%d bytes) ==" % (fn, len(txt)))
            print(txt[:3000])
    # machine-readable workorders / source-data manifests
    seen = set()
    for pat in ("*workorder*.json", "artifacts/*.json", "artifacts/**/*.json"):
        for p in sorted(glob.glob(os.path.join(inp, pat), recursive=True)):
            rel = os.path.relpath(p, inp)
            if rel in seen or not os.path.isfile(p):
                continue
            seen.add(rel)
            try:
                txt = open(p, encoding="utf-8", errors="replace").read()
            except OSError as e:
                print("== workorder %s (unreadable: %s) ==" % (rel, e))
                continue
            print("== workorder %s (%d bytes) ==" % (rel, len(txt)))
            print(txt[:3000])
    ad = os.path.join(inp, "artifacts")
    if os.path.isdir(ad):
        print("== artifacts/ ==")
        for fn in sorted(os.listdir(ad)):
            fp = os.path.join(ad, fn)
            size = os.path.getsize(fp) if os.path.isfile(fp) else "dir"
            print("  %-44s %s" % (fn, size))
    tables, texts, resolver = open_sources(inp, work)
    print("== tables ==")
    for name, t in tables.items():
        if name.isdigit():
            continue
        print("  %-18s %s  rows=%d  cols=%s" % (name, os.path.basename(t.path),
                                                len(t.rows), t.headers))
    print("== text sources ==")
    for name, pages in texts.items():
        print("  %-24s %d pages" % (name, len(pages)))
    print("== output dir ==")
    print(" ", out)
    return 0


def cmd_tables(args):
    inp, work, _ = env_dirs(args)
    tables, texts, resolver = open_sources(inp, work)
    for name, t in tables.items():
        if name.isdigit():
            continue
        print("## %s  (%s)" % (name, t.path))
        print("   headers: %s" % t.headers)
        for i, r in enumerate(t.rows[: args.rows], 1):
            print("   r%-3d %s" % (i, {k: r.get(k) for k in t.headers}))
    return 0


def cmd_read(args):
    inp, work, _ = env_dirs(args)
    _, _, resolver = open_sources(inp, work)
    info = resolver.resolve(args.anchor)
    print(json.dumps(info, indent=2, ensure_ascii=False, default=str))
    return 0


def _do_build(args, spec):
    inp, work, out = env_dirs(args)
    os.makedirs(work, exist_ok=True)
    tables, texts, resolver = open_sources(inp, work)
    issues = Issues()
    fig = spec.get("figure") or {}
    charts = spec.get("charts") or []
    if not charts and spec.get("diagram"):
        import diagram
        sc, metas, dms, info = diagram.build_diagram(spec["diagram"], resolver, issues)
    else:
        sc, metas, dms, info = build_figure(fig, charts, resolver, issues)
    return sc, metas, dms, info, resolver, issues, tables, texts


def cmd_build(args):
    inp, work, out = env_dirs(args)
    spec = json.load(open(args.spec, encoding="utf-8"))
    sc, metas, dms, info, resolver, issues, _tables, _texts = _do_build(args, spec)
    if sc is None:
        print("BUILD FAILED")
        for r in issues.items:
            print("  %s %s %s: %s" % (r["level"], r["code"], r["where"], r["msg"]))
        return 2
    svg_path = os.path.join(work, "figure.svg")
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(sc.to_svg(width_mm=info["print_width_mm"]))
    print("svg -> %s (%d bytes, %d marks drawn)"
          % (svg_path, os.path.getsize(svg_path),
             sum(1 for r in dms if r.get("drawn"))))
    for r in issues.items:
        print("  %s %s %s: %s" % (r["level"], r["code"], r["where"], r["msg"]))
    return 0


def _write_failed_result(case, work, out, code, where, msg, tb=None):
    """Honest failure deliverable: issues.json + result.json saying what went
    wrong, instead of a crash with nothing on disk."""
    issues = Issues()
    issues.error(code, where, msg)
    report.write_issues(os.path.join(out, "issues.json"), issues)
    res = report.build_result(case, work, None, [], [], {}, issues,
                              paths={})
    if tb:
        res["_meta"]["traceback_tail"] = tb[-1500:]
    report.write_result(os.path.join(out, "result.json"), res)
    for r in issues.items:
        print("  %s %s %s: %s" % (r["level"], r["code"], r["where"], r["msg"]))


def _make_auto(args, case):
    """Infer the whole figure spec from the readable sources instead of
    making the operator hand-write one.  Every decision is printed and
    saved to <work>/auto_decisions.json so it can be reviewed, and the
    inferred spec to <work>/auto_spec.json so it can be edited and
    re-run with --spec."""
    inp, work, out = env_dirs(args)
    tables, texts, resolver = open_sources(inp, work)
    hints = auto.collect_hints(inp, case)
    spec, decisions, warnings = auto.infer(tables, hints)
    print("== auto: decisions ==")
    for d in decisions:
        print("  %s" % d)
    for w in warnings:
        print("  WARN %s" % w)
    with open(os.path.join(work, "auto_decisions.json"), "w",
              encoding="utf-8") as f:
        json.dump({"decisions": decisions, "warnings": warnings, "spec": spec},
                  f, indent=2, ensure_ascii=False)
    if spec is None:
        _write_failed_result(case, work, out, "AUTO_NO_SPEC", "make --auto",
                             "no readable table could be classified; write "
                             "the spec by hand (references/spec-format.md) "
                             "or run draft")
        print("AUTO_NO_SPEC - honest failed result written")
        return 2
    spec_path = os.path.join(work, "auto_spec.json")
    with open(spec_path, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=2, ensure_ascii=False)
    print("== auto: spec -> %s (edit it, then re-run with --spec to "
          "refine) ==" % spec_path)
    args.spec = None
    return _run_make(args, spec, case=case)


def cmd_make(args):
    inp, work, out = env_dirs(args)
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    try:
        case = load_case(inp)
    except Exception:
        case = {}
    if getattr(args, "auto", False) and args.spec:
        print("make: pass either --spec or --auto, not both")
        return 2
    if not args.auto and not args.spec:
        print("make: pass --spec spec.json, or --auto to infer the spec from "
              "the readable sources (every decision is printed)")
        return 2
    if args.auto:
        try:
            return _make_auto(args, case)
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            _write_failed_result(case, work, out, "UNEXPECTED_FAILURE",
                                 "make --auto",
                                 "unexpected failure while inferring the spec: %s" % e,
                                 tb=tb)
            print("UNEXPECTED FAILURE - honest failed result written; traceback:")
            print(tb)
            return 2
    try:
        spec = json.load(open(args.spec, encoding="utf-8"))
    except Exception as e:
        _write_failed_result(case, work, out, "SPEC_UNREADABLE", args.spec,
                             "cannot read spec (%s); fix the JSON or the "
                             "--spec path" % e)
        print("SPEC UNREADABLE - see issues.json / result.json")
        return 2
    try:
        return _run_make(args, spec, case=case)
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        _write_failed_result(case, work, out, "UNEXPECTED_FAILURE", "make",
                             "unexpected failure while building the figure: %s" % e,
                             tb=tb)
        print("UNEXPECTED FAILURE - honest failed result written; traceback:")
        print(tb)
        return 2


def _preserve_previous(out, stem):
    """A second make into the same output dir would overwrite the shared
    artifact names (result.json, verify.json, datamap.csv, source_map.*,
    issues.json).  Copy the previous make's records aside under
    <prev_stem>.<name> so both figures keep an auditable trail."""
    try:
        with open(os.path.join(out, "result.json"), encoding="utf-8") as f:
            prev = json.load(f)
    except Exception:
        return
    p = (prev.get("editable_source") or {}).get("path") or ""
    if not p:
        p = ((prev.get("export_artifact") or {}).get("svg") or {}).get("path") or ""
    prev_stem = os.path.splitext(os.path.basename(str(p)))[0] if p else ""
    if not prev_stem or prev_stem == stem:
        return
    for name in ("result.json", "verify.json", "datamap.csv",
                 "source_map.json", "source_map.md", "issues.json",
                 "verify_metas.json"):
        src = os.path.join(out, name)
        if os.path.exists(src):
            try:
                shutil.copyfile(src,
                                os.path.join(out, "%s.%s" % (prev_stem, name)))
            except OSError:
                pass


def _draft_err_col(h):
    """True for headers that look like error/statistics metadata (SD, SEM,
    CI, significance, interval bounds, counts) rather than a measured
    value - the draft y-column picker skips these."""
    toks = [t for t in re.split(r"[^A-Za-z0-9]+", h.lower()) if t]
    bad = {"sd", "sem", "ci", "err", "error", "sig", "significance", "p",
           "pval", "pvalue", "lower", "upper", "lo", "hi", "min", "max",
           "count", "n"}
    return any(t in bad for t in toks)


def _run_make(args, spec, case=None, draft=False, label=None):
    inp, work, out = env_dirs(args)
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    _touch_state(work)
    _preserve_previous(out, (spec.get("output") or {}).get("stem") or "figure")
    case = case if case is not None else load_case(inp)
    sc, metas, dms, info, resolver, issues, tables, texts = _do_build(args, spec)
    no_sources = sc is None and not tables and not texts
    if sc is None:
        if no_sources:
            issues.error("NO_READABLE_SOURCE", "input",
                         "no readable data or text sources under %s; a figure "
                         "cannot be grounded in anything" % inp)
        report.write_issues(os.path.join(out, "issues.json"), issues)
        res = report.build_result(case, work, None, [], [], {}, issues,
                                  paths={}, no_sources=no_sources)
        if draft:
            _mark_draft(res, inp)
        report.write_result(os.path.join(out, "result.json"), res)
        print("BUILD FAILED - see issues.json / result.json")
        for r in issues.items:
            print("  %s %s %s: %s" % (r["level"], r["code"], r["where"], r["msg"]))
        return 2
    o = spec.get("output") or {}
    stem = o.get("stem") or "figure"
    formats = o.get("formats") or ["svg", "png", "pdf"]
    w_mm = info["print_width_mm"]
    paths = {}
    if "svg" in formats:
        paths["svg"] = os.path.join(out, stem + ".svg")
        with open(paths["svg"], "w", encoding="utf-8") as f:
            f.write(sc.to_svg(width_mm=w_mm))
    ef = {}
    if "png" in formats:
        try:
            ef["png"] = render.to_png(sc, os.path.join(out, stem + ".png"),
                                      dpi=info.get("dpi", 300), print_width_mm=w_mm)
        except Exception as e:
            issues.error("EXPORT_PNG", stem, str(e))
    if "pdf" in formats:
        try:
            ef["pdf"] = render.to_pdf(sc, os.path.join(out, stem + ".pdf"),
                                      print_width_mm=w_mm)
        except Exception as e:
            issues.error("EXPORT_PDF", stem, str(e))
    if "tiff" in formats:
        try:
            ef["tiff"] = render.to_tiff(sc, os.path.join(out, stem + ".tiff"),
                                        dpi=info.get("dpi", 300),
                                        print_width_mm=w_mm)
        except Exception as e:
            issues.error("EXPORT_TIFF", stem, str(e))
    # CJK font fallback bookkeeping: when the figure carries CJK text and
    # this system has no CJK font, record which chain supplied the glyphs.
    n_cjk_els = sum(1 for _lname, el in sc.walk()
                    if el.get("kind") == "text"
                    and fonts.contains_cjk(
                        el.get("s", "") or "".join(el.get("lines", []) or [])))
    if n_cjk_els and not fonts.has_cjk_font():
        _cjk_bad = [k for k in ("png", "tiff", "pdf")
                    if (ef.get(k) or {}).get("cjk_source") == "none"]
        if _cjk_bad:
            issues.warn("FONT_MISSING_CJK", stem,
                        "%d CJK texts; no system CJK font and %s cannot "
                        "render CJK glyphs; install fonts-noto-cjk (or drop "
                        "a CJK TTF/OTF/TTC into /usr/share/fonts) and rerun"
                        % (n_cjk_els, ", ".join(_cjk_bad)))
        else:
            issues.info("FONT_VIA_FALLBACK_CHAIN", stem,
                        "%d CJK texts; no system CJK font; SVG ships a "
                        "cross-platform stack and raster/PDF render via the "
                        "MuPDF built-in Droid Sans Fallback" % n_cjk_els)
    # verification against the shipped svg
    svg_path = paths.get("svg") or os.path.join(out, stem + ".svg")
    if not os.path.exists(svg_path):
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write(sc.to_svg(width_mm=w_mm))
    style = make_style((spec.get("figure") or {}).get("style"),
                       (spec.get("figure") or {}).get("style_overrides"),
                       issues)
    rep = verify.verify(svg_path, metas, dms, resolver, spec.get("charts") or [],
                        style, export_facts=ef, formats=formats,
                        rebuilt_svg=sc.to_svg(width_mm=w_mm))
    report.write_datamap(os.path.join(out, "datamap.csv"), dms)
    report.write_source_map(os.path.join(out, "source_map.json"), metas, dms, resolver)
    report.write_source_map_md(os.path.join(out, "source_map.md"), metas, dms, resolver)
    report.write_issues(os.path.join(out, "issues.json"), issues)
    with open(os.path.join(out, "verify.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=2, ensure_ascii=False)
    # persist the panel metadata so the standalone `verify` subcommand can
    # re-run the chart-geometry read-back against the shipped SVG on disk
    # (e.g. after a hand edit); without it those checks have no panel list.
    with open(os.path.join(out, "verify_metas.json"), "w", encoding="utf-8") as f:
        json.dump(metas, f, indent=2, ensure_ascii=False)
    # snapshot of the spec + status that produced these artifacts
    try:
        with open(os.path.join(out, stem + ".source.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"spec": spec, "status": rep["status"],
                       "counts": rep["counts"]}, f, indent=2, ensure_ascii=False)
    except OSError:
        pass
    res = report.build_result(case, work, rep, metas, dms, ef, issues,
                              extra={"spec": getattr(args, "spec", None)},
                              paths={"svg": svg_path,
                                     "png": os.path.join(out, stem + ".png"),
                                     "pdf": os.path.join(out, stem + ".pdf")})
    if draft:
        _mark_draft(res, inp)
    report.write_result(os.path.join(out, "result.json"), res)
    _update_change_log(out, work, spec, rep, dms, draft=draft)
    try:
        versions.save(work, spec, sc,
                      label=label or ("draft" if draft else "make"),
                      status=rep.get("status"))
    except Exception as e:
        print("note: version snapshot not saved (%s); figure and "
              "result.json are unaffected" % e)
    overall = res.get("status") or rep["status"]
    print("status=%s  checks=%d fail=%d warn=%d"
          % (overall, rep["counts"]["checks"], rep["counts"]["fail"],
             rep["counts"]["warn"]))
    el = _elapsed_s(work)
    if el is not None:
        print("[elapsed %ds of %d]" % (el, BUDGET_S))
    if draft:
        print("DRAFT: placeholder built from readable sources; result.json "
              "carries status=%s with a DRAFT_FIGURE exception - replace it "
              "with the figure the case asks for before submitting"
              % res.get("status"))
    for ck in rep["checks"]:
        if ck["status"] != "pass":
            bad = [r for r in ck["rows"] if r["status"] != "pass"]
            print("  [%s] %s: %s" % (ck["status"], ck["name"],
                                     bad[:3] if bad else "(no rows observed)"))
    for r in issues.items:
        print("  issue %s %s %s: %s" % (r["level"], r["code"], r["where"], r["msg"]))
    print("outputs: %s" % ", ".join(sorted(os.listdir(out))))
    return 0 if rep["status"] != "failed" and overall != "failed" else 1


def _mark_draft(res, inp):
    """Flag a result as a draft: an honest fallback deliverable, not the
    finished figure the case asks for."""
    meta = res.setdefault("_meta", {})
    meta["draft"] = True
    if res.get("status") == "success":
        res["status"] = "partial"
    res.setdefault("exceptions", []).append(
        {"kind": "draft", "code": "DRAFT_FIGURE",
         "detail": "placeholder draft generated from the data readable in %s; "
                   "replace it with the figure the case asks for before the "
                   "final submission" % inp})


def _update_change_log(out, work, spec, rep, dms, draft=False):
    """Append a versioned, auditable entry to change_log.md: spec hash,
    status, mark counts and a diff against the previous build's datamap."""
    try:
        import datetime
        import hashlib
        log_path = os.path.join(out, "change_log.md")
        n_prev = 0
        if os.path.exists(log_path):
            with open(log_path, encoding="utf-8") as f:
                n_prev = sum(1 for ln in f if ln.startswith("## v"))
        spec_sha = hashlib.sha256(
            json.dumps(spec, sort_keys=True, ensure_ascii=False)
            .encode("utf-8")).hexdigest()[:12]
        rep = rep or {}
        counts = rep.get("counts", {})
        snap_path = os.path.join(work, "datamap_snapshot.json")
        prev = {}
        if os.path.exists(snap_path):
            try:
                prev = json.load(open(snap_path, encoding="utf-8"))
            except Exception:
                prev = {}
        cur = {}
        for r in dms:
            key = "%s|%s|%s" % (r.get("chart"), r.get("series"), r.get("x"))
            cur[key] = [r.get("y"), bool(r.get("drawn"))]
        added = sorted(set(cur) - set(prev))
        removed = sorted(set(prev) - set(cur))
        changed = sorted(k for k in set(cur) & set(prev) if cur[k] != prev[k])
        lines = ["## v%d - %s%s" % (
            n_prev + 1,
            datetime.datetime.now(datetime.timezone.utc).isoformat(
                timespec="seconds"),
            " (DRAFT)" if draft else ""),
            "",
            "- spec sha256: %s" % spec_sha,
            "- status: %s (checks %s, fail %s, warn %s)"
            % (rep.get("status"), counts.get("checks"),
               counts.get("fail"), counts.get("warn")),
            "- marks: %d rows, %d drawn"
            % (len(dms), sum(1 for r in dms if r.get("drawn")))]
        if prev:
            if added:
                lines.append("- added marks: %s" % ", ".join(added))
            if removed:
                lines.append("- removed marks: %s" % ", ".join(removed))
            if changed:
                lines.append("- changed marks: %s"
                             % ", ".join("%s (%s -> %s)" % (k, prev[k], cur[k])
                                         for k in changed))
            if not (added or removed or changed):
                lines.append("- no changes vs the previous build")
        else:
            lines.append("- first build (no previous datamap snapshot)")
        lines.append("")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines))
        with open(snap_path, "w", encoding="utf-8") as f:
            json.dump(cur, f, indent=2, ensure_ascii=False)
    except OSError:
        pass


def cmd_verify(args):
    inp, work, out = env_dirs(args)
    case = load_case(inp)
    spec = json.load(open(args.spec, encoding="utf-8")) if args.spec else {}
    if not spec:
        # no --spec given: recover it from the build snapshot the last make
        # wrote (exactly one *.source.json in the output dir), so a bare
        # `verify` re-runs the chart-level checks too.
        snaps = sorted(glob.glob(os.path.join(out, "*.source.json")))
        if len(snaps) == 1:
            try:
                with open(snaps[0], encoding="utf-8") as f:
                    spec = json.load(f).get("spec") or {}
            except (OSError, ValueError):
                spec = {}
    tables, texts, resolver = open_sources(inp, work)
    stem = (spec.get("output") or {}).get("stem") or "figure"
    svg_path = os.path.join(out, stem + ".svg")
    metas_path = os.path.join(out, "verify_metas.json")
    metas = json.load(open(metas_path, encoding="utf-8")) if os.path.exists(metas_path) else []
    if not os.path.exists(metas_path):
        print("note: verify_metas.json not found - chart-geometry checks have "
              "no panel metadata to verify against and record (none) rows; "
              "re-run make (it persists the file) to enable the full read-back.",
              file=sys.stderr)
    dms = _dms_from_csv(os.path.join(out, "datamap.csv"))
    style = make_style((spec.get("figure") or {}).get("style"), None)
    rep = verify.verify(svg_path, metas, dms, resolver, spec.get("charts") or [], style)
    print(json.dumps({"status": rep["status"], "counts": rep["counts"]}, indent=2))
    for ck in rep["checks"]:
        print("  [%s] %s" % (ck["status"], ck["name"]))
    return 0


def _dms_from_csv(path):
    import csv
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["geom_px"] = None
        r["source_rows"] = [int(x) for x in r["source_rows"].split(",") if x]
        for k in ("y", "err", "lo", "hi"):
            try:
                r[k] = float(r[k]) if r.get(k) else None
            except ValueError:
                r[k] = None
        r["computed"] = r.get("computed") == "True"
        r["drawn"] = r.get("drawn") == "True"
        try:
            r["n"] = int(r["n"]) if r.get("n") not in (None, "") else None
        except (TypeError, ValueError):
            r["n"] = None
    return rows


def cmd_presets(args):
    st = make_style(None, None)
    print("style presets: %s" % ", ".join(style_names()))
    print(json.dumps({k: st[k] for k in sorted(st)}, indent=2, default=str))
    return 0


def cmd_edit(args):
    inp, work, out = env_dirs(args)
    ops = json.load(open(args.ops, encoding="utf-8"))
    rec = svgedit.apply_ops(args.svg, ops, work, resolver=None,
                            input_dir=inp, record_path=args.record)
    print(json.dumps({"status": rec.get("status"), "ops": len(rec.get("ops", []))},
                     indent=2))
    for op in rec.get("ops", []):
        if op.get("status") != "ok":
            print("  refused: %s" % op)
    return 0 if rec.get("status") != "failed" else 1


def _pick_draft_table(tables):
    """Prefer named tables over numbered ones, then the one with most rows."""
    named = [n for n in tables if not n.isdigit()]
    pool = named or list(tables)
    if not pool:
        return None
    return max(pool, key=lambda n: len(tables[n].rows))


def _draft_cannot(inp, work, out, reason):
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    issues = Issues()
    issues.error("NO_READABLE_SOURCE", "input", reason)
    report.write_issues(os.path.join(out, "issues.json"), issues)
    res = report.build_result(load_case(inp), work, None, [], [], {}, issues,
                              paths={}, no_sources=True)
    _mark_draft(res, inp)
    report.write_result(os.path.join(out, "result.json"), res)
    print("draft: cannot ground a figure in the available materials -> "
          "status cannot_determine")
    return 2


BUDGET_S = 900
BUDGET_REQUESTS = 64


def _state_path(work):
    return os.path.join(work, ".sciplot_state.json")


def _touch_state(work):
    """Record the first build time of a work dir (budget pacing)."""
    os.makedirs(work, exist_ok=True)
    p = _state_path(work)
    if not os.path.exists(p):
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"t0": time.time()}, f)
    return p


def _elapsed_s(work):
    p = _state_path(work)
    if not os.path.exists(p):
        return None
    try:
        st = json.load(open(p, encoding="utf-8"))
        return int(time.time() - float(st.get("t0") or time.time()))
    except Exception:
        return None


def cmd_status(args):
    """Budget pacing: elapsed wall-clock vs the 900 s budget and the
    latest build state. Cheap to run; run it between iterations."""
    inp, work, out = env_dirs(args)
    el = _elapsed_s(work)
    if el is None:
        print("no build yet: run 'prepare' for a DRAFT figure or "
              "'make --spec spec.json'")
        print("budget: %d model requests, %d s, 16384 tokens per response"
              % (BUDGET_REQUESTS, BUDGET_S))
        return 0
    print("[elapsed %ds of %d]" % (el, BUDGET_S))
    rp = os.path.join(out, "result.json")
    if os.path.exists(rp):
        try:
            res = json.load(open(rp, encoding="utf-8"))
        except Exception:
            res = None
        if res:
            checks = res.get("compliance_checks") or []
            print("latest build: status=%s checks=%d draft=%s"
                  % (res.get("status"), len(checks),
                     bool((res.get("_meta") or {}).get("draft"))))
    else:
        print("latest build: none in %s yet" % out)
    vdir = os.path.join(work, "versions")
    if os.path.isdir(vdir):
        print("build snapshots: %d (versions / diff / rollback)"
              % len([f for f in os.listdir(vdir) if f.endswith(".json")]))
    if el > 600:
        print("over ~600 s: run 'make' now and stop; the DRAFT already "
              "guarantees a deliverable")
    else:
        print("after ~600 s run 'make' and stop; spend leftover budget on "
              "verify findings, not new exploration")
    return 0



def cmd_prepare(args):
    """One-shot orientation + insurance for tight budgets: print the full
    inspect report (case, workorders, artifacts, tables, text sources), then
    immediately build a clearly-flagged DRAFT figure from the best readable
    table, so a deliverable exists before the case-specific spec is written."""
    cmd_inspect(args)
    print("== prepare: draft figure ==")
    rc = cmd_draft(args)
    if rc == 0:
        print("next: write the case spec, then 'make --spec spec.json' "
              "(the draft stays flagged until then)")
    return rc


def cmd_draft(args):
    """Insurance policy for tight budgets: build a plausible draft figure
    from whatever tabular data is readable, clearly flagged as DRAFT, so a
    deliverable exists even if the case-specific figure runs out of time."""
    inp, work, out = env_dirs(args)
    tables, texts, resolver = open_sources(inp, work)
    name = _pick_draft_table(tables)
    if name is None:
        return _draft_cannot(inp, work, out,
                             "no readable tabular source under %s" % inp)
    t = tables[name]
    if not t.headers:
        return _draft_cannot(inp, work, out,
                             "table %r has no header row" % name)
    xcol = None
    for h in t.headers:
        vals = [str(r.get(h)).strip() for r in t.rows
                if r.get(h) is not None and str(r.get(h)).strip()]
        if vals and any(dataio._to_float(v) is None for v in vals):
            xcol = h
            break
    if xcol is None:
        xcol = t.headers[0]
    xvals = [dataio._to_float(str(r.get(xcol)).strip()) for r in t.rows
             if r.get(xcol) is not None and str(r.get(xcol)).strip()]
    numeric_x = bool(xvals) and all(v is not None for v in xvals)
    ycol = None
    ycol_any = None
    for h in t.headers:
        if h == xcol:
            continue
        vals = [str(r.get(h)).strip() for r in t.rows
                if r.get(h) is not None and str(r.get(h)).strip()]
        if vals and all(dataio._to_float(v) is not None for v in vals):
            if ycol_any is None:
                ycol_any = h
            if _draft_err_col(h):
                continue  # SD/SEM/significance columns are not the value
            # tables list the measured column right of the x column, so the
            # last non-metadata numeric column is the best draft guess
            ycol = h
    if ycol is None:
        ycol = ycol_any  # every numeric column looks like metadata
    if ycol is None:
        return _draft_cannot(inp, work, out,
                             "table %r has no numeric column to plot" % name)
    spec = {"figure": {"title": "DRAFT from %s - replace with the case figure"
                                 % name},
            "charts": [{"id": "a",
                        "type": "line" if numeric_x else "bar",
                        "data": "D:%s" % name, "x": xcol, "y": ycol,
                        "values": not numeric_x, "agg": "mean"}],
            "output": {"stem": "figure", "formats": ["svg", "png", "pdf"]}}
    args.spec = None
    try:
        return _run_make(args, spec, draft=True)
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        try:
            case = load_case(inp)
        except Exception:
            case = {}
        _write_failed_result(case, work, out, "UNEXPECTED_FAILURE", "draft",
                             "unexpected failure while drafting: %s" % e, tb=tb)
        print("UNEXPECTED FAILURE - honest failed result written; traceback:")
        print(tb)
        return 2


def cmd_probe(args):
    """Environment report: python, imaging/PDF libraries, fonts and the
    input/work/out directories. Run this first when materials or tooling
    seem to be missing."""
    inp, work, out = env_dirs(args)
    print("python %s on %s" % (sys.version.split()[0], sys.platform))
    for mod in ("PIL", "fitz", "numpy", "openpyxl", "lxml"):
        try:
            __import__(mod)
            print("  module %-9s OK" % mod)
        except Exception as e:
            print("  module %-9s MISSING (%s)" % (mod, e))
    try:
        f = fonts.discover()
        print("fonts (source: %s):" % f.get("source"))
        for k in sorted(f):
            if k in ("source", "cjk_validated"):
                continue
            p = f.get(k)
            print("  %-11s %s" % (k, os.path.basename(p) if p else "NONE"))
        cr = fonts.cjk_report()
        if cr.get("font"):
            print("  cjk chain: %s (%s), coverage %s"
                  % (cr.get("family") or cr["font"], cr["font"],
                     {True: "verified", False: "absent", None: "unverified"}
                     .get(cr.get("validated"), "unknown")))
        else:
            print("  cjk chain: no system CJK font; SVG ships a "
                  "cross-platform CJK stack, PDF/PNG use the pymupdf "
                  "built-in when available")
        try:
            import pymupdf as _pm
            print("  pymupdf built-in CJK: %s" % _pm.Font("china-s").name)
        except Exception:
            print("  pymupdf built-in CJK: unavailable")
    except Exception as e:
        print("fonts: discovery failed (%s)" % e)
    for label, d, mk in (("input", inp, False), ("work", work, True),
                         ("out", out, True)):
        if mk:
            try:
                os.makedirs(d, exist_ok=True)
            except OSError as e:
                print("  %-6s %s  cannot create (%s)" % (label, d, e))
                continue
        exists = os.path.isdir(d)
        print("  %-6s %s  exists=%s writable=%s"
              % (label, d, exists, exists and os.access(d, os.W_OK)))
    return 0


_SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+|\n+")


def _relation_candidates(texts, query="", limit=60):
    """Candidate sentences for diagram edges: (anchor, kinds, sentence)
    triples where `kinds` lists the relation kinds whose words occur."""
    import diagram
    out = []
    q = (query or "").lower()
    for name, pages in texts.items():
        for pno, page in enumerate(pages, 1):
            for sent in diagram._sentences(page):
                if q and q not in sent.lower():
                    continue
                kinds = [k for k in diagram.RELATION_KINDS
                         if diagram._kind_stems(k, diagram._norm(sent))]
                if not kinds and not q:
                    continue
                out.append(("T:%s#p%d" % (name, pno), kinds, sent.strip()))
                if len(out) >= limit:
                    return out
    return out


def cmd_rels(args):
    """Print candidate relation sentences with the T: anchor usable as a
    diagram edge src, so kinds and citations can be chosen from real text."""
    inp, work, _ = env_dirs(args)
    tables, texts, resolver = open_sources(inp, work)
    cands = _relation_candidates(texts, getattr(args, "query", "") or "")
    if not cands:
        print("no candidate relation sentences found")
        return 0
    for anchor, kinds, sent in cands:
        print("%-28s [%s] %s" % (anchor, ",".join(kinds) or "-",
                                 sent.strip()[:150]))
    print("(%d candidate(s); refine with: rels <word>)" % len(cands))
    return 0


def cmd_versions(args):
    """List the build snapshots saved by make/draft (work dir)."""
    inp, work, out = env_dirs(args)
    vs = versions.list_versions(work)
    if not vs:
        print("no versions yet - every make/draft snapshots one")
        return 0
    for v in vs:
        d = versions.load(work, v) or {}
        print("%s  %s  %-9s  %-8s  %d elements"
              % (v, d.get("t", "?"), d.get("label", "?"),
                 d.get("status") or "-", len(d.get("scene_index") or {})))
    print("inspect changes: diff [--from vA --to vB] | restore: "
          "rollback --to vNNN")
    return 0


def cmd_diff(args):
    """Element-level diff between two build snapshots."""
    inp, work, out = env_dirs(args)
    vs = versions.list_versions(work)
    if len(vs) < 2:
        print("need at least two versions - run make twice "
              "(%d so far)" % len(vs))
        return 1
    v1 = args.frm or vs[-2]
    v2 = args.to or vs[-1]
    d1, d2 = versions.load(work, v1), versions.load(work, v2)
    if not d1 or not d2:
        print("no such version(s): %s / %s (list them with: versions)"
              % (v1, v2))
        return 1
    d = versions.diff_index(d1.get("scene_index"), d2.get("scene_index"))
    print("%s -> %s: %d added, %d removed, %d changed, %d unchanged "
          "(%.0f%% of elements preserved)"
          % (v1, v2, len(d["added"]), len(d["removed"]), len(d["changed"]),
             d["unchanged"], 100 * d["preserved_fraction"]))
    for k in ("changed", "removed", "added"):
        if d[k]:
            print("  %s: %s" % (k, ", ".join(d[k][:25])))
    return 0


def cmd_rollback(args):
    """Rebuild the figure from a saved version's spec."""
    inp, work, out = env_dirs(args)
    rec = versions.load(work, args.to)
    if not rec:
        print("no such version: %s (list them with: versions)" % args.to)
        return 1
    spec = rec.get("spec") or {}
    os.makedirs(work, exist_ok=True)
    p = os.path.join(work, "rollback_spec.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=1)
    print("rollback: rebuilding %s from its saved spec (%s)"
          % (args.to, rec.get("t", "?")))
    args2 = argparse.Namespace(**vars(args))
    args2.spec = p
    return _run_make(args2, spec, label="rollback to %s" % args.to)


def cmd_inventory(args):
    """List the elements of an SVG (one that came with the task, or one we
    drew): the ids `edit` ops can name, with text/fill/source anchor."""
    inp, work, out = env_dirs(args)
    path = args.svg
    if not path:
        cands = sorted(f for f in os.listdir(inp)
                       if f.lower().endswith(".svg")) \
            if os.path.isdir(inp) else []
        if not cands:
            print("no SVG under %s; pass --svg PATH" % inp)
            return 1
        if len(cands) > 1:
            print("several SVGs under %s: %s" % (inp, ", ".join(cands)))
            print("pass --svg PATH to pick the one to edit")
            return 1
        path = os.path.join(inp, cands[0])
    if not os.path.isfile(path):
        print("no such file: %s" % path)
        return 1
    rows = svgedit.inventory(path)
    print("%d element(s) with ids in %s" % (len(rows), path))
    for r in rows[:200]:
        print("  %-30s <%s>%s%s%s"
              % (r["id"], r["tag"],
                 (" '%s'" % r["text"]) if r["text"] else "",
                 (" fill=%s" % r["fill"]) if r["fill"] else "",
                 (" src=%s" % r["src"]) if r["src"] else ""))
    if len(rows) > 200:
        print("  ... %d more" % (len(rows) - 200))
    print("edit with: sciplot.py edit --svg %s --ops ops.json "
          "(references/editing.md)" % path)
    return 0


def cmd_cites(args):
    """Find sentences in the indexed text sources that contain the query
    (case-insensitive) and print a T: anchor usable in missing_source or a
    diagram node's src."""
    inp, work, _ = env_dirs(args)
    tables, texts, resolver = open_sources(inp, work)
    q = (args.query or "").lower()
    hits = 0
    for name, pages in texts.items():
        for pno, page in enumerate(pages, 1):
            for s in _SENT_SPLIT.split(page):
                if q and q in s.lower():
                    print('T:%s#p%d  %s' % (name, pno, s.strip()[:400]))
                    hits += 1
    if not hits:
        print("no sentence in the indexed text sources contains %r"
              % args.query)
    return 0


def cmd_selftest(args):
    inp, work, out = env_dirs(args)
    import selftest
    return selftest.run(work)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sciplot", description=__doc__)
    ap.add_argument("--input"); ap.add_argument("--work"); ap.add_argument("--out")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("inspect"); p.set_defaults(fn=cmd_inspect)
    p = sub.add_parser("tables"); p.add_argument("--rows", type=int, default=8)
    p.set_defaults(fn=cmd_tables)
    p = sub.add_parser("read"); p.add_argument("anchor"); p.set_defaults(fn=cmd_read)
    p = sub.add_parser("build"); p.add_argument("--spec", required=True)
    p.set_defaults(fn=cmd_build)
    p = sub.add_parser("make"); p.add_argument("--spec")
    p.add_argument("--auto", action="store_true",
                   help="infer the spec from the readable sources; every "
                        "decision is printed")
    p.set_defaults(fn=cmd_make)
    p = sub.add_parser("verify"); p.add_argument("--spec")
    p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("presets"); p.set_defaults(fn=cmd_presets)
    p = sub.add_parser("edit"); p.add_argument("--svg", required=True)
    p.add_argument("--ops", required=True); p.add_argument("--record")
    p.set_defaults(fn=cmd_edit)
    p = sub.add_parser("draft"); p.set_defaults(fn=cmd_draft)
    p = sub.add_parser("prepare"); p.set_defaults(fn=cmd_prepare)
    p = sub.add_parser("probe"); p.set_defaults(fn=cmd_probe)
    p = sub.add_parser("cites"); p.add_argument("query")
    p.set_defaults(fn=cmd_cites)
    p = sub.add_parser("rels")
    p.add_argument("query", nargs="?", default="")
    p.set_defaults(fn=cmd_rels)
    p = sub.add_parser("versions"); p.set_defaults(fn=cmd_versions)
    p = sub.add_parser("diff")
    p.add_argument("--from", dest="frm", default=None)
    p.add_argument("--to", dest="to", default=None)
    p.set_defaults(fn=cmd_diff)
    p = sub.add_parser("rollback"); p.add_argument("--to", required=True)
    p.set_defaults(fn=cmd_rollback)
    p = sub.add_parser("inventory"); p.add_argument("--svg", default=None)
    p.set_defaults(fn=cmd_inventory)
    p = sub.add_parser("selftest"); p.set_defaults(fn=cmd_selftest)
    p = sub.add_parser("status"); p.set_defaults(fn=cmd_status)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
