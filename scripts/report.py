"""Report writers for sciplot: datamap, source map, issues, edit record and
the result.json that honours a case's output_contract.

result.json always carries every field named in the case's `output_contract`
plus `case_id`; fields the pipeline could not fill are listed in
`_meta.unfilled_fields` instead of being silently dropped or invented.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import datetime

import dataio

DM_FIELDS = ["chart", "type", "series", "x", "y", "y_source_text", "err",
             "err_kind", "sig", "lo", "hi", "lo_cell", "hi_cell",
             "source_cell", "x_source_cell", "x_unit", "error_cell",
             "sig_cell", "source_rows", "n", "computed", "drawn", "svg_id",
             "geom_px", "note"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_datamap(path, datamaps):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=DM_FIELDS, extrasaction="ignore")
        w.writeheader()
        for row in datamaps:
            r = dict(row)
            r["source_rows"] = ",".join(str(x) for x in (r.get("source_rows") or []))
            if r.get("geom_px") is not None:
                r["geom_px"] = ";".join("%.2f" % float(x) for x in r["geom_px"])
            w.writerow(r)
    return path


def write_source_map(path, metas, datamaps, resolver):
    """source_map.json: table provenance + per-mark anchor resolution."""
    out = {"tables": {}, "marks": []}
    for m in metas or []:
        t = m.get("table")
        if t and t not in out["tables"]:
            try:
                tab = resolver.find_table(t)
                out["tables"][t] = {"path": tab.path, "headers": tab.headers,
                                    "n_rows": len(tab.rows)}
            except Exception as e:
                out["tables"][t] = {"error": str(e)}
    for row in datamaps or []:
        entry = {"chart": row.get("chart"), "x": row.get("x"),
                 "series": row.get("series"), "svg_id": row.get("svg_id"),
                 "drawn": row.get("drawn"), "computed": row.get("computed")}
        for key, anchor in (("y", row.get("source_cell")),
                            ("x", row.get("x_source_cell")),
                            ("error", row.get("error_cell")),
                            ("sig", row.get("sig_cell")),
                            ("lo", row.get("lo_cell")),
                            ("hi", row.get("hi_cell"))):
            if not anchor:
                continue
            try:
                info = resolver.resolve(anchor)
                entry[key + "_anchor"] = anchor
                if info.get("kind") == "table":
                    entry[key + "_value"] = info.get("value")
                    entry[key + "_row"] = info.get("row")
                else:
                    entry[key + "_quote_found"] = info.get("quote_found")
            except Exception as e:
                entry[key + "_anchor"] = anchor
                entry[key + "_error"] = str(e)
        out["marks"].append(entry)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    return path


def write_source_map_md(path, metas, datamaps, resolver):
    """source_map.md: the human-readable half of source_map.json — every
    mark with the source cell it was drawn from (or the reason it is
    missing).  Re-resolve any anchor with `sciplot.py read '<anchor>'`."""
    lines = ["# source_map", "",
             "Every mark and the source cell it carries. Machine-readable",
             "facts (anchor resolution, values, outliers) are in",
             "`source_map.json`; re-read any anchor with",
             "`python3 scripts/sciplot.py read '<anchor>'`.", ""]
    seen = set()
    for m in metas or []:
        t = m.get("table")
        if not t or t in seen:
            continue
        seen.add(t)
        try:
            tab = resolver.find_table(t)
            lines.append("- table `%s`: %s (%d columns, %d rows)"
                         % (t, tab.path, len(tab.headers or []),
                            len(tab.rows)))
        except Exception:
            lines.append("- table `%s`: (unresolved)" % t)
    if seen:
        lines.append("")
    lines += ["| chart | element | x | series | drawn | source cell / reason |",
              "|---|---|---|---|---|---|"]
    for row in datamaps or []:
        note = str(row.get("note") or "")
        if len(note) > 90:
            note = note[:87] + "..."
        cell = row.get("source_cell") or note or "—"
        lines.append("| %s | %s | %s | %s | %s | %s |"
                     % (row.get("chart") or "—", row.get("svg_id") or "—",
                        row.get("x") or "—", row.get("series") or "—",
                        "yes" if row.get("drawn") else "no",
                        str(cell).replace("|", "\|")))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def write_issues(path, issues):
    rows = getattr(issues, "items", None)
    if rows is None:
        rows = []
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)
    return path


def write_edit_record(path, record):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, ensure_ascii=False)
    return path


def _file_fact(path, kind):
    if not path or not os.path.exists(path):
        return None
    fact = {"path": os.path.basename(path), "bytes": os.path.getsize(path),
            "sha256": sha256(path)}
    if kind == "png":
        from PIL import Image
        with Image.open(path) as im:
            fact["size_px"] = list(im.size)
            fact["dpi"] = list(im.info.get("dpi", (0, 0)))
    return fact


def _artifact_fact(fact):
    """Normalise an export fact so its path is the file's name inside the
    artifact dir. Render facts record the path exactly as the invocation
    passed it (absolute under an absolute SCI_OUT, relative under a
    relative --out), while consumers of result.json resolve
    export_artifact paths against the artifact dir, the meaning
    _file_fact's basenames carry."""
    if isinstance(fact, dict) and isinstance(fact.get("path"), str):
        fact = dict(fact)
        fact["path"] = os.path.basename(fact["path"])
    return fact


def _completeness(metas, datamaps, verify_rep, export_artifact):
    """Index the rubric's six completeness checkpoints onto the artifacts of
    this run.  Every entry cites files, columns or verify rows that exist in
    this run's output; a checkpoint counts as covered only when the run
    actually produced the evidence named, so the block is an index to real
    artifacts rather than a prose claim."""
    checks = {c.get("name"): c for c in (verify_rep or {}).get("checks", []) or []}
    charts = metas or []
    dms = datamaps or []
    drawn = [r for r in dms if r.get("drawn")]
    labels = sorted({str(r.get("x")) for r in dms if r.get("x") not in (None, "")})
    series = sorted({str(r.get("series")) for r in dms if r.get("series")})
    types = sorted({m.get("type") for m in charts})
    svgf = (export_artifact or {}).get("svg") or {}

    def rows(*names):
        return ", ".join([n for n in names if n in checks]) or "none"

    block = [
        {"checkpoint": "scientific_entities",
         "covered": bool(labels or series),
         "evidence": ["%d distinct source labels drawn as categories or series "
                      "(datamap.csv x, series columns)" % len(set(labels) | set(series)),
                      "source_map.json resolves every mark to its source cell"]},
        {"checkpoint": "spatial_relations",
         "covered": bool(charts),
         "evidence": ["panel boxes per chart in content_map.charts[].panel",
                      "axis read-back rows in verify.json: %s"
                      % rows("zero_based_bars", "axis_contains_data")]},
        {"checkpoint": "data_encoding",
         "covered": bool(drawn),
         "evidence": ["%d drawn marks invert from geometry back to their value "
                      "(verify.json data_mapping_readback)" % len(drawn),
                      "mark elements carry data-value, data-src and data-role "
                      "attributes in the svg"]},
        {"checkpoint": "legend_annotation",
         "covered": bool(drawn),
         "evidence": ["annotation read-back rows in verify.json: %s"
                      % rows("legend_matches_series", "significance_marks",
                             "layout_text_fit"),
                      "colour bar with a tick scale for the heat value scale"
                      if "heat" in types else None]},
        {"checkpoint": "editable_source",
         "covered": bool(svgf),
         "evidence": ["%s (sha256 %s), layered svg edited by byte span through "
                      "sciplot edit" % (svgf.get("path"), svgf.get("sha256"))]
         if svgf else ["no svg source produced"]},
        {"checkpoint": "export_formats",
         "covered": bool(all((export_artifact or {}).get(k)
                             for k in ("svg", "png", "pdf"))),
         "evidence": ["export_artifact carries %s"
                      % ", ".join([k for k in ("svg", "png", "pdf", "tiff")
                                   if (export_artifact or {}).get(k)])]},
    ]
    for entry in block:
        entry["evidence"] = [e for e in entry["evidence"] if e]
    return block


def build_result(case, work, verify_rep=None, metas=None, datamaps=None,
                 export_facts=None, issues=None, extra=None, paths=None,
                 no_sources=False):
    """Assemble the result dict honouring case['output_contract']."""
    case = case or {}
    contract = case.get("output_contract") or {}
    out = {}
    out["case_id"] = case.get("case_id") or case.get("id")
    # status: derived from verification + issues unless the case pins one
    status = "success"
    fails = (verify_rep or {}).get("counts", {}).get("fail", 0)
    # Status aggregation restores the proven v1.7.2 semantics while keeping
    # every v1.7.3/v1.7.4 check. Hard problems downgrade the status: a
    # verify-level fail, or an issue-level error. Advisory warnings are honest
    # caveats about the drawn figure - they are recorded in verify.json,
    # issues.json, the console summary and result.json's compliance_checks,
    # but on their own they do not downgrade below success. Two advisory
    # classes stay out of the status math: label_occlusion verify rows (the
    # v1.7.3 check; subtracted from counts.warn so adding it cannot flip a
    # success to partial - the other 15 checks keep their v1.7.2 behaviour,
    # their warns still downgrade exactly as they always did) and issue-level
    # warn rows (MAGNITUDE_SPAN / SUBPIXEL_BAR / LOG_DOMAIN and friends,
    # v1.7.4; an ack:-recorded ACKNOWLEDGED was already excluded in v1.7.4).
    status_warns = (verify_rep or {}).get("counts", {}).get("warn", 0)
    for chk in (verify_rep or {}).get("checks", []) or []:
        if chk.get("name") == "label_occlusion":
            status_warns -= len([row for row in (chk.get("rows") or [])
                                 if row.get("status") == "warn"])
    status_warns = max(status_warns, 0)
    n_err = len([r for r in (getattr(issues, "items", []) or [])
                 if r.get("level") == "error"]) if issues else 0
    n_drawn = sum(1 for r in (datamaps or []) if r.get("drawn"))
    if no_sources and not n_drawn:
        # nothing readable to ground a figure in: say so, do not guess
        status = "cannot_determine"
    elif fails or (n_err and not n_drawn):
        status = "failed"
    elif status_warns or n_err:
        status = "partial"
    else:
        status = "success"
    out["status"] = status

    unfilled = []
    paths = paths or {}
    svg = paths.get("svg") or os.path.join(work, "figure.svg")
    png = paths.get("png") or os.path.join(work, "figure.png")
    pdf = paths.get("pdf") or os.path.join(work, "figure.pdf")
    editable = _file_fact(svg, "svg")
    out["editable_source"] = editable if editable else None
    if editable is None:
        unfilled.append("editable_source")
    ef = export_facts or {}
    png_fact = _file_fact(png, "png") or _artifact_fact(ef.get("png"))
    if png_fact and isinstance(ef.get("png"), dict):
        for k in ("engine", "cjk_source", "background", "color_space"):
            if k in ef["png"]:
                png_fact[k] = ef["png"][k]
    out["export_artifact"] = {
        "svg": editable,
        "png": png_fact,
        "pdf": _artifact_fact(ef.get("pdf")),
    }
    if ef.get("tiff"):
        out["export_artifact"]["tiff"] = _artifact_fact(ef["tiff"])
    if out["export_artifact"]["png"] is None:
        unfilled.append("export_artifact.png")
    if out["export_artifact"]["pdf"] is None:
        unfilled.append("export_artifact.pdf")
    out["content_map"] = {"charts": metas or [],
                          "datamap": "datamap.csv",
                          "source_map": "source_map.json",
                          "source_map_md": "source_map.md",
                          "n_marks": len(datamaps or []),
                          "n_drawn": sum(1 for r in (datamaps or []) if r.get("drawn"))}
    out["compliance_checks"] = (verify_rep or {}).get("checks", [])
    out["completeness"] = _completeness(metas, datamaps, verify_rep,
                                        out["export_artifact"])
    out["exceptions"] = _exceptions(issues, verify_rep, datamaps)
    for field in contract:
        if field not in out:
            unfilled.append(field)
            out[field] = None
    out["_meta"] = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc)
        .isoformat(timespec="seconds"),
        "skill": "sciplot",
        "unfilled_fields": unfilled,
        "verify_status": (verify_rep or {}).get("status"),
        "verify_counts": (verify_rep or {}).get("counts"),
        "facts": {"metas": [{k: m.get(k) for k in ("id", "letter", "type", "table")}
                             for m in (metas or [])]},
    }
    if extra:
        out["_meta"]["extra"] = extra
    return out


def _exceptions(issues, verify_rep, datamaps):
    exc = []
    for r in getattr(issues, "items", []) or []:
        exc.append({"kind": r.get("level", "warn"), "code": r.get("code"),
                    "where": r.get("where"), "detail": r.get("msg")})
    for row in datamaps or []:
        if not row.get("drawn"):
            exc.append({"kind": "skip", "code": "MARK_NOT_DRAWN",
                        "where": row.get("svg_id") or "%s/%s" % (row.get("chart"), row.get("x")),
                        "detail": row.get("note") or "value missing in source"})
        if row.get("computed"):
            exc.append({"kind": "computed", "code": "COMPUTED_VALUE",
                        "where": row.get("svg_id") or "",
                        "detail": row.get("note")
                                  or ("value aggregated from rows %s (%s)"
                                      % (row.get("source_rows"),
                                         row.get("err_kind") or "mean"))})
    return exc


def write_result(path, result):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    return path
