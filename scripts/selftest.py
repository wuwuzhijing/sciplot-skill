"""Built-in regression self-test: `python3 sciplot.py selftest`.

Runs the whole pipeline on throwaway fixtures (no case materials needed) and
checks the invariants the challenge cares about: data-to-mark mapping,
read-back verification, rejection paths, honest missing-cell handling,
deterministic rebuild and source-preserving edits.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import tempfile

import dataio
import diagram
import fonts
import layout
import render
import report
import scene
import svgedit
import verify

RESULTS = []


def _check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))


def run(work):
    os.makedirs(work, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="sciplot-selftest-", dir=work)
    # ---- fixtures ---------------------------------------------------------
    csv1 = os.path.join(tmp, "viability.csv")
    with open(csv1, "w", encoding="utf-8") as f:
        f.write("Compound,Viability (%),Cell line,SD,Sig\n")
        f.write("Ctrl,100,WT,4,\nTrt1,83.2,WT,4.1,**\nTrt2,61.5,MT,5.2,ns\n")
    csv2 = os.path.join(tmp, "dose.csv")
    with open(csv2, "w", encoding="utf-8") as f:
        f.write("Dose,Response,Sample\n")
        f.write("0,2.1,A\n0,1.8,B\n10,10.4,A\n10,11.0,B\n30,20.3,A\n30,21.1,B\n")
    csv3 = os.path.join(tmp, "heat.csv")
    with open(csv3, "w", encoding="utf-8") as f:
        f.write("Gene,WT,MT,KN\n")
        f.write("g1,1.2,0.4,0.9\n")
        f.write("g2,,0.7,1.1\n")
        f.write("g3,-0.8,-0.3,\n")
    txt = os.path.join(tmp, "note.txt")
    with open(txt, "w", encoding="utf-8") as f:
        f.write("The kinase phosphorylates the receptor and blocks apoptosis.\n")
    tables = dataio.index_tables(tmp)
    texts = dataio.index_text_sources(tmp)
    res = dataio.AnchorResolver(tables, texts, tmp)
    style = layout.make_style(None, None)

    # ---- 1. grouped bar + SD column + sig + values -------------------------
    issues = layout.Issues()
    blocks = [{"id": "a", "type": "bar", "data": "D:viability", "x": "Compound",
               "y": "Viability (%)", "error": "SD", "sig": "Sig", "values": True}]
    sc, metas, dms, info = layout.build_figure({"width_mm": 120}, blocks, res, issues)
    p = os.path.join(tmp, "t1.svg")
    open(p, "w", encoding="utf-8").write(sc.to_svg(width_mm=info["print_width_mm"]))
    pf = render.to_png(sc, os.path.join(tmp, "t1.png"), dpi=300,
                       print_width_mm=info["print_width_mm"])
    vf = render.to_pdf(sc, os.path.join(tmp, "t1.pdf"),
                       print_width_mm=info["print_width_mm"])
    rep = verify.verify(p, metas, dms, res, blocks, style,
                        export_facts={"png": pf, "pdf": vf},
                        rebuilt_svg=sc.to_svg(width_mm=info["print_width_mm"]))
    _check("bar: verify success", rep["status"] == "success", str(rep["counts"]))
    _check("bar: 3 marks drawn", sum(1 for r in dms if r["drawn"]) == 3)
    _check("bar: err kind sd from column",
           all(r["err_kind"] == "sd" for r in dms if r["drawn"]))

    # ---- 2. line with sample means + sem -----------------------------------
    issues2 = layout.Issues()
    blocks2 = [{"id": "b", "type": "line", "data": "D:dose", "x": "Dose",
                "y": "Response", "sample": "Sample", "agg": "mean",
                "error": "sem"}]
    sc2, m2, d2, i2 = layout.build_figure({"width_mm": 120}, blocks2, res, issues2)
    p2 = os.path.join(tmp, "t2.svg")
    open(p2, "w", encoding="utf-8").write(sc2.to_svg(width_mm=i2["print_width_mm"]))
    pf2 = render.to_png(sc2, os.path.join(tmp, "t2.png"), dpi=300,
                        print_width_mm=i2["print_width_mm"])
    vf2 = render.to_pdf(sc2, os.path.join(tmp, "t2.pdf"),
                        print_width_mm=i2["print_width_mm"])
    rep2 = verify.verify(p2, m2, d2, res, blocks2, style,
                         export_facts={"png": pf2, "pdf": vf2},
                         rebuilt_svg=sc2.to_svg(width_mm=i2["print_width_mm"]))
    _check("line: verify success", rep2["status"] == "success", str(rep2["counts"]))
    _check("line: sem computed", d2[0]["err_kind"] == "sem" and d2[0]["computed"])

    # ---- 3. duplicate categories without agg -> rejected, not drawn --------
    issues3 = layout.Issues()
    blocks3 = [{"id": "c", "type": "bar", "data": "D:dose", "x": "Dose", "y": "Response"}]
    sc3, m3, d3, i3 = layout.build_figure({"width_mm": 120}, blocks3, res, issues3)
    _check("dup: rejected with guidance",
           sc3 is None and any(r["code"] == "CHART_BLOCK_REJECTED"
                               for r in issues3.items))

    # ---- 4. wide heat with missing cells ------------------------------------
    issues4 = layout.Issues()
    blocks4 = [{"id": "h", "type": "heat", "data": "D:heat", "x": "Gene",
                "wide_y": "WT,MT,KN"}]
    sc4, m4, d4, i4 = layout.build_figure({"width_mm": 120}, blocks4, res, issues4)
    p4 = os.path.join(tmp, "t4.svg")
    open(p4, "w", encoding="utf-8").write(sc4.to_svg(width_mm=i4["print_width_mm"]))
    pf4 = render.to_png(sc4, os.path.join(tmp, "t4.png"), dpi=300,
                        print_width_mm=i4["print_width_mm"])
    vf4 = render.to_pdf(sc4, os.path.join(tmp, "t4.pdf"),
                        print_width_mm=i4["print_width_mm"])
    rep4 = verify.verify(p4, m4, d4, res, blocks4, style,
                         export_facts={"png": pf4, "pdf": vf4},
                         rebuilt_svg=sc4.to_svg(width_mm=i4["print_width_mm"]))
    _check("heat: verify success", rep4["status"] == "success", str(rep4["counts"]))
    _check("heat: missing cell reported", any(not r["drawn"] for r in d4))

    # ---- 5. CJK labels: honest font warning, never silent -------------------
    issues5 = layout.Issues()
    blocks5 = [{"id": "k", "type": "bar", "data": "D:viability", "x": "Compound",
                "y": "Viability (%)"}]
    sc5, m5, d5, i5 = layout.build_figure({"width_mm": 120, "lang": "zh"},
                                          blocks5, res, issues5)
    sc5.add("layer-labels", {"kind": "text", "id": "k-cjk", "x": 10, "y": 10,
                             "s": "细胞活力", "size_pt": 9, "fill": "#111111",
                             "anchor": "start"})
    p5 = os.path.join(tmp, "t5.svg")
    open(p5, "w", encoding="utf-8").write(sc5.to_svg(width_mm=i5["print_width_mm"]))
    rep5 = verify.verify(p5, m5, d5, res, blocks5, style)
    cjk_rows = [r for ck in rep5["checks"] if ck["name"] == "fonts_and_contrast"
                for r in ck["rows"] if "CJK" in r["detail"] or "CJK" in str(r)]
    if layout.fonts.has_cjk_font() if hasattr(layout, "fonts") else True:
        pass
    import fonts as _fonts
    if _fonts.has_cjk_font():
        _check("cjk: font available -> pass", rep5["status"] in ("success", "partial"))
    else:
        _check("cjk: no font -> warn not silent",
               any("CJK" in r["detail"] for ck in rep5["checks"]
                   if ck["name"] == "fonts_and_contrast" for r in ck["rows"]),
               "verify should warn about missing CJK font")

    # ---- 6. diagram grounding flags ungrounded labels (drawn, never refused)
    dspec = {"nodes": [
        {"id": "n1", "label": "kinase", "row": 0, "col": 0,
         "src": "T:note.txt#p1"},
        {"id": "n2", "label": "elephant", "row": 0, "col": 1,
         "src": "T:note.txt#p1"},
        {"id": "n3", "label": "apoptosis", "row": 1, "col": 0,
         "src": "T:note.txt#p1"},
    ], "edges": [{"from": "n1", "to": "n3"}]}
    iss6 = layout.Issues()
    sc6, m6, d6, i6 = diagram.build_diagram(dspec, res, iss6)
    drawn = [r["x"] for r in d6 if r["drawn"]]
    codes6 = {r["code"] for r in iss6.items}
    _check("diagram: grounded labels drawn", "n1" in drawn and "n3" in drawn,
           str(drawn))
    _check("diagram: ungrounded label drawn + flagged",
           "n2" in drawn and "DIAGRAM_LABEL_UNGROUNDED" in codes6,
           str((drawn, sorted(codes6))))

    # ---- 7. source-preserving edit ------------------------------------------
    svg_in = os.path.join(tmp, "t1.svg")
    ops = [{"op": "recolor", "id": "a-bar-1", "fill": "#CC3311"},
           {"op": "set_text", "id": "a-vl-Trt1None", "text": "83.3"},  # invented
           {"op": "set_text", "id": "a-vl-Trt1None", "text": "83.20",
            "src": "D:viability#r2cViability (%)"},
           {"op": "set_text", "id": "a-xticklabel-0", "text": "Control"}]
    rec = svgedit.apply_ops(svg_in, ops, tmp, resolver=res)
    _check("edit: allowed ops ok",
           sum(1 for o in rec["ops"] if o["status"] == "ok") >= 2)
    _check("edit: invented number refused",
           any(o.get("status") == "refused" and o["id"] == "a-vl-Trt1None"
               for o in rec["ops"]))
    _check("edit: grounded relabel allowed",
           any(o.get("status") == "ok" and o.get("id") == "a-vl-Trt1None"
               and o.get("op") == "set_text"
               for o in rec["ops"]))
    _check("edit: untouched elements identical",
           rec["untouched_elements_identical"] > 0
           and not rec["untouched_elements_changed"],
           str(rec["untouched_elements_identical"]))

    # atomic edit runs + provenance for added text (v1.8.2)
    we = os.path.join(tmp, "we")
    os.makedirs(we, exist_ok=True)
    recg = svgedit.apply_ops(
        svg_in, [{"op": "recolor", "id": "a-bar-1", "fill": "#CC3311"}],
        we, resolver=res)
    good_bytes = open(recg["output"], "rb").read()
    recb = svgedit.apply_ops(
        svg_in, [{"op": "set_text", "id": "a-vl-Trt1None", "text": "99.9"}],
        we, resolver=res)
    _check("edit-atomic: good run publishes output",
           recg.get("output_written") is True
           and os.path.exists(recg["output"]), str(recg.get("output")))
    _check("edit-atomic: refused run writes nothing, earlier output untouched",
           recb["status"] == "failed" and recb.get("output_written") is False
           and open(recg["output"], "rb").read() == good_bytes,
           str(recb.get("note")))
    recadd = svgedit.apply_ops(
        svg_in, [{"op": "add_text", "id": "t-note", "x": 20, "y": 200,
                  "text": "viability 83.2%",
                  "src": "D:viability#r2cViability (%)"}],
        tmp, resolver=res)
    add_svg = open(recadd["output"], encoding="utf-8").read()
    _check("edit-add: add_text writes its data-src anchor",
           recadd["status"] == "ok"
           and 'data-src="D:viability#r2cViability (%)"' in add_svg,
           "data-src in output: %s" % ('data-src=' in add_svg))

    # ---- 8. result.json honours contract ------------------------------------
    case = {"case_id": "selftest", "output_contract":
            ["case_id", "status", "editable_source", "export_artifact",
             "content_map", "compliance_checks", "exceptions"]}
    outdir = os.path.join(tmp, "out")
    os.makedirs(outdir, exist_ok=True)
    repf = verify.verify(p, metas, dms, res, blocks, style,
                         rebuilt_svg=sc.to_svg(width_mm=info["print_width_mm"]),
                         export_facts={"png": pf, "pdf": vf})
    r = report.build_result(case, tmp, repf, metas, dms, {"png": pf, "pdf": vf},
                            issues, paths={"svg": p, "png": os.path.join(tmp, "t1.png"),
                                           "pdf": os.path.join(tmp, "t1.pdf")})
    rp = report.write_result(os.path.join(outdir, "result.json"), r)
    loaded = json.load(open(rp, encoding="utf-8"))
    _check("result: contract fields present",
           all(k in loaded for k in case["output_contract"])
           and loaded["case_id"] == "selftest")
    _check("result: status success", loaded["status"] == "success",
           loaded["status"])
    _check("result: export paths are artifact-dir names",
           loaded["export_artifact"]["svg"]["path"] == "t1.svg"
           and loaded["export_artifact"]["png"]["path"] == "t1.png"
           and loaded["export_artifact"]["pdf"]["path"] == "t1.pdf",
           json.dumps(loaded["export_artifact"], ensure_ascii=False)[:220])

    # ---- 9. source-reported missing codes ---------------------------------
    st_csv = os.path.join(tmp, "stations.csv")
    with open(st_csv, "w", encoding="utf-8") as f:
        f.write("Station,Month,Flow\n")
        f.write("S1,Jan,12.5\nS1,Feb,ND\nS1,Mar,14.1\n")
        f.write("S2,Jan,9.8\nS2,Feb,10.2\nS2,Mar,ND\n")
    st_txt = os.path.join(tmp, "codes.txt")
    with open(st_txt, "w", encoding="utf-8") as f:
        f.write("ND means not measured at that station.\n")
    tables9 = dataio.index_tables(tmp)
    texts9 = dataio.index_text_sources(tmp)
    res9 = dataio.AnchorResolver(tables9, texts9, tmp)
    issues9 = layout.Issues()
    blocks9 = [{"id": "m", "type": "line", "data": "D:stations", "x": "Month",
                "y": "Flow", "series": "Station", "missing_codes": "ND",
                "missing_source": 'T:codes.txt#p1:"ND means not measured"'}]
    sc9, m9, d9, i9 = layout.build_figure({"width_mm": 120}, blocks9, res9,
                                          issues9)
    _check("missing-codes: figure builds", sc9 is not None)
    undrawn9 = [r for r in d9 if not r.get("drawn")]
    _check("missing-codes: 2 marks undrawn", len(undrawn9) == 2,
           str(len(undrawn9)))
    _check("missing-codes: reason names the code",
           all("missing code" in (r.get("note") or "") for r in undrawn9),
           str([r.get("note") for r in undrawn9]))

    # ---- 10-13. CLI-level behaviours (subprocess) --------------------------
    import subprocess
    import sys as _sys
    sci = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sciplot.py")
    cli_env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

    def _cli(args_list, inp, wk, outd):
        return subprocess.run(
            [_sys.executable, sci, "--input", inp, "--work", wk, "--out",
             outd] + args_list,
            capture_output=True, text=True, timeout=300, env=cli_env)

    # 10. empty input -> cannot_determine, never a fabricated figure
    in10 = os.path.join(tmp, "empty_in")
    os.makedirs(in10, exist_ok=True)
    spec10 = os.path.join(tmp, "spec10.json")
    with open(spec10, "w", encoding="utf-8") as f:
        json.dump({"charts": [{"id": "a", "type": "bar", "data": "D:nope",
                               "x": "A", "y": "B"}],
                   "output": {"stem": "figure", "formats": ["svg"]}}, f)
    r10 = _cli(["make", "--spec", spec10], in10,
               os.path.join(tmp, "wk10"), os.path.join(tmp, "out10"))
    st10 = None
    try:
        with open(os.path.join(tmp, "out10", "result.json"),
                  encoding="utf-8") as f:
            st10 = json.load(f).get("status")
    except Exception:
        pass
    _check("cli: no source -> cannot_determine", st10 == "cannot_determine",
           "rc=%s status=%s out=%s" % (r10.returncode, st10,
                                       r10.stdout[-200:]))

    # 11. draft: flagged insurance figure from readable data
    in11 = os.path.join(tmp, "draft_in")
    os.makedirs(in11, exist_ok=True)
    shutil.copy(csv1, os.path.join(in11, "viability.csv"))
    out11 = os.path.join(tmp, "out11")
    r11 = _cli(["draft"], in11, os.path.join(tmp, "wk11"), out11)
    ok11 = (r11.returncode in (0, 1)
            and os.path.exists(os.path.join(out11, "figure.svg"))
            and os.path.exists(os.path.join(out11, "figure.png")))
    draft11 = False
    try:
        with open(os.path.join(out11, "result.json"), encoding="utf-8") as f:
            draft11 = json.load(f).get("_meta", {}).get("draft") is True
    except Exception:
        pass
    _check("cli: draft produces flagged figure", ok11 and draft11,
           "rc=%s draft=%s out=%s" % (r11.returncode, draft11,
                                      r11.stdout[-300:]))

    # 12. probe + cites
    shutil.copy(txt, os.path.join(in11, "note.txt"))
    r12 = _cli(["probe"], in11, os.path.join(tmp, "wk11"), out11)
    r12b = _cli(["cites", "kinase"], in11, os.path.join(tmp, "wk11"), out11)
    _check("cli: probe + cites",
           r12.returncode == 0 and "python" in r12.stdout.lower()
           and r12b.returncode == 0 and "T:note" in r12b.stdout,
           "probe rc=%s cites rc=%s" % (r12.returncode, r12b.returncode))

    # 13. change log accumulates across builds
    spec13 = os.path.join(tmp, "spec13.json")
    with open(spec13, "w", encoding="utf-8") as f:
        json.dump({"charts": [{"id": "a", "type": "bar", "data": "D:viability",
                               "x": "Compound", "y": "Viability (%)",
                               "error": "SD", "sig": "Sig"}],
                   "output": {"stem": "figure", "formats": ["svg"]}}, f)
    _cli(["make", "--spec", spec13], in11, os.path.join(tmp, "wk11"), out11)
    nver = 0
    try:
        with open(os.path.join(out11, "change_log.md"), encoding="utf-8") as f:
            nver = sum(1 for ln in f if ln.startswith("## v"))
    except Exception:
        pass
    _check("cli: change log accumulates", nver >= 2, str(nver))

    # ---- 14. box plot: quartiles, whiskers, outlier, readback --------------
    box_csv = os.path.join(tmp, "box.csv")
    with open(box_csv, "w", encoding="utf-8") as f:
        f.write("Group,Value\n")
        f.write("A,10\nA,11\nA,12\nA,100\n")
        f.write("B,20\nB,21\nB,22\nB,23\n")
    tables14 = dataio.index_tables(tmp)
    res14 = dataio.AnchorResolver(tables14, texts9, tmp)
    issues14 = layout.Issues()
    blocks14 = [{"id": "bx", "type": "box", "data": "D:box", "x": "Group",
                 "y": "Value"}]
    sc14, m14, d14, i14 = layout.build_figure({"width_mm": 120}, blocks14,
                                              res14, issues14)
    _check("box: figure builds", sc14 is not None,
           str([r["msg"] for r in issues14.items]))
    box_rows = [r for r in d14 if r.get("type") == "box" and r.get("drawn")
                and not (r.get("note") or "").startswith("outlier beyond")]
    by_x14 = {r["x"]: r for r in box_rows}
    _check("box: medians A=11.5 B=21.5",
           sc14 is not None and len(box_rows) == 2
           and abs(by_x14.get("A", {}).get("y", 0) - 11.5) < 1e-9
           and abs(by_x14.get("B", {}).get("y", 0) - 21.5) < 1e-9,
           str([(r["x"], r["y"]) for r in box_rows]))
    out14 = [r for r in d14
             if (r.get("note") or "").startswith("outlier beyond")]
    _check("box: 100 flagged as outlier", len(out14) == 1
           and abs(out14[0]["y"] - 100.0) < 1e-9,
           str([(r["x"], r["y"]) for r in out14]))
    p14 = os.path.join(tmp, "t14.svg")
    open(p14, "w", encoding="utf-8").write(
        sc14.to_svg(width_mm=i14["print_width_mm"]))
    pf14 = render.to_png(sc14, os.path.join(tmp, "t14.png"), dpi=300,
                         print_width_mm=i14["print_width_mm"])
    vf14 = render.to_pdf(sc14, os.path.join(tmp, "t14.pdf"),
                         print_width_mm=i14["print_width_mm"])
    rep14 = verify.verify(p14, m14, d14, res14, blocks14, style,
                          export_facts={"png": pf14, "pdf": vf14},
                          rebuilt_svg=sc14.to_svg(width_mm=i14["print_width_mm"]))
    _check("box: verify success", rep14["status"] == "success",
           str(rep14["counts"]))

    # ---- 15. multi-sheet xlsx: every sheet indexed --------------------------
    try:
        import openpyxl
        wb = openpyxl.Workbook()
        ws1 = wb.active
        ws1.title = "meta"
        ws1.append(["Field", "Value"])
        ws1.append(["assay", "MTT"])
        ws2 = wb.create_sheet("data")
        ws2.append(["Dose", "Response"])
        ws2.append([1, 2.5])
        ws2.append([2, 4.5])
        wb.save(os.path.join(tmp, "book.xlsx"))
        tables15 = dataio.index_tables(tmp)
        has_meta = any(t.headers == ["Field", "Value"] for t in tables15.values())
        has_data = any(t.headers == ["Dose", "Response"] for t in tables15.values())
        _check("xlsx: all sheets indexed", has_meta and has_data,
               str(sorted(tables15)))
    except ImportError:
        _check("xlsx: all sheets indexed", True,
               "openpyxl unavailable here; sheet indexing not exercised")

    # ---- 16. typed diagram edges: kind + src grounding ----------------------
    dspec16 = {"nodes": [
        {"id": "k", "label": "kinase", "row": 0, "col": 0,
         "src": "T:note.txt#p1"},
        {"id": "r", "label": "receptor", "row": 0, "col": 1,
         "src": "T:note.txt#p1"},
    ], "edges": [
        {"from": "k", "to": "r", "kind": "phosphorylates",
         "src": "T:note.txt#p1"},
        {"from": "k", "to": "r", "kind": "transports",
         "src": "T:note.txt#p1"},
        {"from": "k", "to": "r"},
        {"from": "k", "to": "r", "kind": "activates", "generic": True},
    ]}
    iss16 = layout.Issues()
    sc16, m16, d16, i16 = diagram.build_diagram(dspec16, res, iss16)
    edges16 = [r for r in d16 if r["type"] == "edge"]
    drawn16 = [r for r in edges16 if r["drawn"]]
    codes16 = {r["code"] for r in iss16.items}
    _check("diagram16: sentence-grounded kind drawn",
           len(drawn16) == 4 and drawn16[0]["svg_id"] == "dg-edge-0",
           str([(r["x"], r["drawn"]) for r in edges16]))
    _check("diagram16: kind mismatch drawn + flagged",
           "DIAGRAM_RELATION_MISMATCH" in codes16
           and edges16[1]["drawn"], str(sorted(codes16)))
    _check("diagram16: src-less edge drawn + flagged",
           "DIAGRAM_EDGE_UNGROUNDED" in codes16 and edges16[2]["drawn"],
           str(sorted(codes16)))
    _check("diagram16: generic edge drawn + warned",
           edges16[3]["drawn"] and "DIAGRAM_EDGE_GENERIC" in codes16,
           str(sorted(codes16)))
    p16 = os.path.join(tmp, "t16.svg")
    open(p16, "w", encoding="utf-8").write(
        sc16.to_svg(width_mm=i16["print_width_mm"]))
    rep16 = verify.verify(p16, m16, d16, res, [], style, formats=["svg"],
                          rebuilt_svg=sc16.to_svg(width_mm=i16["print_width_mm"]))
    dg16 = [ck for ck in rep16["checks"] if ck["name"] == "diagram_grounding"]
    _check("diagram16: verify diagram_grounding has no fails",
           bool(dg16)
           and all(r["status"] != "fail" for r in dg16[0]["rows"]),
           str(rep16["counts"]))

    # ---- 17. reported interval endpoints (low/high columns) -----------------
    ci_csv = os.path.join(tmp, "ci.csv")
    with open(ci_csv, "w", encoding="utf-8") as f:
        f.write("Dose,Mean,Lower,Upper\n")
        f.write("1,10,8,12\n2,20,17,23\n3,15,14,16\n")
    tables17 = dataio.index_tables(tmp)
    res17 = dataio.AnchorResolver(tables17, texts, tmp)
    issues17 = layout.Issues()
    blocks17 = [{"id": "ci", "type": "bar", "data": "D:ci", "x": "Dose",
                 "y": "Mean", "low": "Lower", "high": "Upper"}]
    sc17, m17, d17, i17 = layout.build_figure({"width_mm": 120}, blocks17,
                                              res17, issues17)
    _check("interval: figure builds", sc17 is not None,
           str([r["msg"] for r in issues17.items]))
    _check("interval: datamap carries lo/hi + cell anchors",
           bool(d17) and all(r.get("drawn") and r.get("lo") is not None
                             and r.get("hi") is not None
                             and r.get("lo_cell") and r.get("hi_cell")
                             for r in d17),
           str([(r.get("lo"), r.get("hi"), r.get("lo_cell")) for r in d17]))
    p17 = os.path.join(tmp, "t17.svg")
    open(p17, "w", encoding="utf-8").write(
        sc17.to_svg(width_mm=i17["print_width_mm"]))
    pf17 = render.to_png(sc17, os.path.join(tmp, "t17.png"), dpi=300,
                         print_width_mm=i17["print_width_mm"])
    vf17 = render.to_pdf(sc17, os.path.join(tmp, "t17.pdf"),
                         print_width_mm=i17["print_width_mm"])
    rep17 = verify.verify(p17, m17, d17, res17, blocks17, style,
                          export_facts={"png": pf17, "pdf": vf17},
                          rebuilt_svg=sc17.to_svg(width_mm=i17["print_width_mm"]))
    _check("interval: verify success", rep17["status"] == "success",
           str(rep17["counts"]))
    eb17 = [ck for ck in rep17["checks"] if ck["name"] == "error_bars_readback"]
    _check("interval: caps readback = reported endpoints",
           bool(eb17) and eb17[0]["status"] == "pass" and len(eb17[0]["rows"]) == 3
           and all("interval" in r["detail"] for r in eb17[0]["rows"]),
           str(eb17[0]["rows"] if eb17 else None))
    _ra17, els17 = verify.parse_svg(p17)
    ytop17 = verify._f(els17.get("ci-axis-y"), "y1")
    ybot17 = verify._f(els17.get("ci-axis-x"), "y1")
    ys17 = []
    for eid, el in els17.items():
        if eid.startswith("ci-eb-"):
            ys17 += [verify._f(el, "y1"), verify._f(el, "y2")]
    _check("interval: endpoints inside plot area",
           len(ys17) == 18 and ytop17 is not None and ybot17 is not None
           and all(ytop17 - 0.5 <= y <= ybot17 + 0.5 for y in ys17),
           "ytop=%s ybot=%s n=%d" % (ytop17, ybot17, len(ys17)))

    # ---- 18. graph fast DSL -------------------------------------------------
    glines18 = [
        "node k | kinase | @T:note.txt#p1 | 0,0",
        "node r | receptor | @T:note.txt#p1 | 0,1",
        "k -P-> r @T:note.txt#p1",
        "k -| r",
        "group cytoplasm: k, r",
        "x -> y",
        "not a relation !!!",
    ]
    iss18 = layout.Issues()
    dspec18 = {"graph": glines18, "width_px": 560, "height_px": 320}
    sc18, m18, d18, i18 = diagram.build_diagram(dspec18, res, iss18)
    nodes18 = [r for r in d18 if r["type"] == "node"]
    edges18 = [r for r in d18 if r["type"] == "edge"]
    codes18 = {r["code"] for r in iss18.items}
    _check("graph18: nodes + edges all drawn",
           len(nodes18) == 4 and len(edges18) == 3
           and all(r["drawn"] for r in nodes18 + edges18),
           str([(r["type"], r["x"], r["drawn"]) for r in d18]))
    _check("graph18: bad line reported, rest parsed",
           "DIAGRAM_GRAPH_LINE" in codes18, str(sorted(codes18)))
    _check("graph18: relation anchor grounds edge kind",
           edges18[0]["note"].startswith("relation word for 'phosphorylates'")
           and edges18[0]["source_cell"] == "T:note.txt#p1", str(edges18[0]))
    _check("graph18: anchorless edge + auto nodes flagged",
           "DIAGRAM_EDGE_UNGROUNDED" in codes18
           and "DIAGRAM_NODE_UNGROUNDED" in codes18, str(sorted(codes18)))
    p18 = os.path.join(tmp, "t18.svg")
    open(p18, "w", encoding="utf-8").write(
        sc18.to_svg(width_mm=i18["print_width_mm"]))
    rep18 = verify.verify(p18, m18, d18, res, [], style, formats=["svg"],
                          rebuilt_svg=sc18.to_svg(width_mm=i18["print_width_mm"]))
    dg18 = [ck for ck in rep18["checks"] if ck["name"] == "diagram_grounding"]
    _check("graph18: verify diagram_grounding has no fails",
           bool(dg18) and all(r["status"] != "fail" for r in dg18[0]["rows"]),
           str(rep18["counts"]))

    # ---- 19. source_map.md + relation candidates ------------------------------
    sm19 = os.path.join(tmp, "sm19.json")
    report.write_source_map(sm19, m18, d18, res)
    smd19 = os.path.join(tmp, "sm19.md")
    report.write_source_map_md(smd19, m18, d18, res)
    md19 = open(smd19, encoding="utf-8").read()
    _check("sourcemap19: md lists marks + anchors",
           "dg-node-k" in md19 and "T:note.txt#p1" in md19, md19[:200])
    import sciplot
    cands19 = sciplot._relation_candidates(texts)
    _check("rels19: phosphorylates sentence found",
           any("phosphorylates" in c[2] and "kinase" in c[2] for c in cands19),
           str(cands19[:2]))
    cands19q = sciplot._relation_candidates(texts, query="apoptosis")
    _check("rels19: query filter works",
           bool(cands19q) and all("apoptosis" in c[2].lower() for c in cands19q),
           str(cands19q))

    # ---- 20. build versions: snapshot, diff, rollback source -----------------
    import versions as versions_mod
    blocks20 = [{"id": "a", "type": "bar", "data": "D:viability",
                 "x": "Compound", "y": "Viability (%)"}]
    iss20 = layout.Issues()
    scA20, _mA20, _dA20, _iA20 = layout.build_figure({"width_mm": 120},
                                                     blocks20, res, iss20)
    w20 = os.path.join(tmp, "w20")
    idA20 = versions_mod.save(w20, {"charts": blocks20}, scA20,
                              label="make", status="success")
    blocks20b = blocks20 + [{"id": "b", "type": "bar", "data": "D:viability",
                             "x": "Compound", "y": "Viability (%)"}]
    iss20b = layout.Issues()
    scB20, _mB20, _dB20, _iB20 = layout.build_figure({"width_mm": 120},
                                                     blocks20b, res, iss20b)
    idB20 = versions_mod.save(w20, {"charts": blocks20b}, scB20,
                              label="make", status="success")
    _check("versions20: snapshots listed in order",
           versions_mod.list_versions(w20) == [idA20, idB20],
           str(versions_mod.list_versions(w20)))
    dA20 = versions_mod.load(w20, idA20)
    dB20 = versions_mod.load(w20, idB20)
    dd20 = versions_mod.diff_index(dA20["scene_index"],
                                   dB20["scene_index"])
    _check("versions20: diff finds added elements, keeps the rest",
           "b-bar-0" in dd20["added"] and dd20["removed"] == []
           and dd20["unchanged"] == len(dA20["scene_index"]),
           str({k: (len(v) if isinstance(v, list) else v)
                for k, v in dd20.items()}))
    dd20b = versions_mod.diff_index(
        {"x1": {"x": 1, "y": 2}, "x2": {"x": 5, "y": 2}},
        {"x1": {"x": 1, "y": 2}, "x2": {"x": 6, "y": 2}, "x3": {"x": 0}})
    _check("versions20: diff_index added/removed/changed/preserved",
           dd20b["added"] == ["x3"] and dd20b["removed"] == []
           and dd20b["changed"] == ["x2"] and dd20b["unchanged"] == 1
           and abs(dd20b["preserved_fraction"] - 1.0 / 3.0) < 1e-9,
           str(dd20b))
    _check("versions20: saved spec is the rollback source",
           dA20["spec"] == {"charts": blocks20}
           and dB20["scene_index"].get("a-bar-0") is not None,
           str(sorted(dB20["scene_index"])[:5]))

    # ---- 21. audit fixes: workorder excluded, diagram N/A rows, draft
    #          y-column, CLI edit resolver, transports stems -------------------
    in21 = os.path.join(tmp, "in21")
    os.makedirs(os.path.join(in21, "artifacts"), exist_ok=True)
    with open(os.path.join(in21, "viability.csv"), "w", encoding="utf-8") as f:
        f.write("Group,Mean,SD,Sig\nA,10,1,*\nB,20,2,\nC,15,1,\n")
    with open(os.path.join(in21, "artifacts", "figure-workorder.json"), "w",
              encoding="utf-8") as f:
        json.dump({"workorder": "source_value_chart", "kind": "chart"}, f)
    tables21 = dataio.index_tables(in21)
    _check("workorder21: workorder json is not indexed as a table",
           not any("workorder" in n.lower() for n in tables21)
           and "viability" in tables21, str(sorted(tables21)))

    # diagram-only verify records chart checks as explicit N/A passes
    # (diagram_grounding may still warn: the section-18 fixture has
    # deliberately ungrounded edges, and those warnings are honest)
    _chart_checks21 = {"source_grounding", "data_mapping_readback",
                       "error_bars_readback", "legend_matches_series",
                       "zero_based_bars", "axis_contains_data",
                       "numbers_units_provenance"}
    bad21 = [ck["name"] for ck in rep18["checks"]
             if ck["status"] != "pass" and ck["name"] in _chart_checks21]
    none21 = [ck for ck in rep18["checks"]
              if ck["name"] == "source_grounding" and ck["rows"]
              and ck["rows"][0]["where"] == "(none)"]
    _check("diagram21: chart checks are N/A passes, never empty warns",
           not bad21 and bool(none21), "non-pass=%s" % bad21)

    # draft picks the measured column, not SD/Sig metadata
    out21 = os.path.join(tmp, "out21")
    r21 = _cli(["draft"], in21, os.path.join(tmp, "wk21"), out21)
    y21 = None
    try:
        with open(os.path.join(out21, "figure.source.json"),
                  encoding="utf-8") as f:
            y21 = json.load(f)["spec"]["charts"][0]["y"]
    except Exception:
        pass
    _check("draft21: y column skips SD/Sig metadata", y21 == "Mean",
           "y=%r rc=%s" % (y21, r21.returncode))
    _check("draft21: console flags DRAFT", "DRAFT" in r21.stdout,
           r21.stdout[-200:])

    # edit via the CLI path grounds numbers through the input dir
    in21e = os.path.join(tmp, "in21e")
    os.makedirs(in21e, exist_ok=True)
    with open(os.path.join(in21e, "notes.txt"), "w", encoding="utf-8") as f:
        f.write("viability 83.2% at 30 uM\n")
    svg21 = os.path.join(tmp, "t21.svg")
    with open(svg21, "w", encoding="utf-8") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" width="10" '
                'height="10"><text id="t1" x="1" y="5">old</text></svg>')
    ops21 = [{"op": "set_text", "id": "t1",
              "text": "viability 83.2% at 30 uM", "src": "T:notes.txt#p1"},
             {"op": "set_text", "id": "t1",
              "text": "viability 99.9% at 30 uM", "src": "T:notes.txt#p1"}]
    w21 = os.path.join(tmp, "w21")
    os.makedirs(w21, exist_ok=True)
    rec21 = svgedit.apply_ops(svg21, ops21, w21, input_dir=in21e)
    _check("edit21: resolver built from input_dir grounds cited numbers",
           rec21["ops"][0]["status"] == "ok"
           and rec21["ops"][1]["status"] == "refused",
           str([(o["op"], o["status"], o.get("reason")) for o in rec21["ops"]]))

    _check("stems21: transports covers carries/conveys",
           bool(diagram._kind_stems("transports", "protein carries receptor"))
           and bool(diagram._kind_stems("transports",
                                        "chaperone conveys cargo")),
           str(diagram.RELATION_KINDS["transports"]))

    # ---- 22. v1.6.0: line gaps, wrapping, heat orders, x provenance --------
    csv_lg = os.path.join(tmp, "linegap.csv")
    with open(csv_lg, "w", encoding="utf-8") as f:
        f.write("Time (min),WT\n0,1.0\n5,1.5\n10,\n15,2.5\n20,3.0\n")
    csv_w1 = os.path.join(tmp, "wrap1.csv")
    with open(csv_w1, "w", encoding="utf-8") as f:
        f.write("Category,Value\n")
        for nm in ("alpha", "beta", "gamma", "delta"):
            f.write("%s compound with a very long name,%.1f\n" % (nm, len(nm)))
    csv_leg = os.path.join(tmp, "legwrap.csv")
    with open(csv_leg, "w", encoding="utf-8") as f:
        f.write("Dose,Response,Genotype\n")
        f.write("0,1.0,control genotype alpha line\n")
        f.write("0,2.0,mutant genotype beta line long\n")
        f.write("10,3.0,control genotype alpha line\n")
        f.write("10,4.0,mutant genotype beta line long\n")
    tables = dataio.index_tables(tmp)
    res = dataio.AnchorResolver(tables, dataio.index_text_sources(tmp), tmp)

    issues_lg = layout.Issues()
    sc_lg, m_lg, dm_lg, i_lg = layout.build_figure(
        {"width_mm": 120},
        [{"id": "a", "type": "line", "data": "D:linegap", "x": "Time (min)",
          "y": "WT"}],
        res, issues_lg)
    marks_lg = sc_lg.layers.get("layer-marks", [])
    polys = [e for e in marks_lg if e.get("kind") == "polyline"]
    circles = [e for e in marks_lg if e.get("kind") == "circle"]
    run_xs = sorted(p[0] for e in polys for p in e["pts"])
    _check("v16: line splits into separate runs across a missing observation",
           len(polys) == 2 and len(run_xs) == 4 and run_xs[1] < run_xs[2],
           "polys=%d xs=%s" % (len(polys), [round(x, 1) for x in run_xs]))
    _check("v16: missing observation draws no point but stays in the datamap",
           len(circles) == 4
           and any(r.get("drawn") is False and r.get("y") is None for r in dm_lg),
           "circles=%d dm=%s" % (len(circles),
                                 [(r.get("x"), r.get("drawn")) for r in dm_lg]))
    _check("v16: datamap rows carry the x unit",
           all(r.get("x_unit") == "min" for r in dm_lg),
           str([r.get("x_unit") for r in dm_lg]))

    # long category labels: wrap into <=3 lines or rotate, never overflow
    issues_w1 = layout.Issues()
    sc_w1, m_w1, dm_w1, i_w1 = layout.build_figure(
        {"width_mm": 120},
        [{"id": "a", "type": "bar", "data": "D:wrap1", "x": "Category",
          "y": "Value"}],
        res, issues_w1)
    xticks = [e for e in sc_w1.layers.get("layer-axes", [])
              if e.get("id", "").startswith("a-xticklabel-")]
    _check("v16: crowded category labels wrap or rotate to fit",
           len(xticks) == 4
           and all(e.get("lines") or e.get("rotate") for e in xticks),
           "ticks=%d wrapped=%d" % (len(xticks),
                                    sum(1 for e in xticks if e.get("lines"))))

    wl = layout.fonts.wrap_text("Supercalifragilisticexpialidocious", 8, 60,
                                max_lines=8)
    _check("v16: wrap_text hard-breaks overlong words",
           len(wl) >= 2
           and all(layout.fonts.measure(s, 8)[0] <= 60.5 for s in wl),
           str(wl))

    # titles wrap and reserve their height
    issues_t = layout.Issues()
    sc_t, m_t, dm_t, i_t = layout.build_figure(
        {"width_mm": 120,
         "title": "Compound treatment reduces cell viability after 48 hours"},
        [{"id": "a", "type": "bar", "data": "D:wrap1", "x": "Category",
          "y": "Value",
          "title": "Effect of compound treatment on cell viability readout"}],
        res, issues_t)
    ft = [e for e in sc_t.layers.get("layer-title", [])
          if e.get("id") == "figure-title"]
    pt = [e for e in sc_t.layers.get("layer-labels", [])
          if e.get("id") == "a-title"]
    _check("v16: long titles wrap onto multiple lines",
           bool(ft) and bool(pt) and len(ft[0].get("lines") or []) >= 2
           and len(pt[0].get("lines") or []) >= 2,
           "fig=%s panel=%s" % (ft and ft[0].get("lines"),
                                pt and pt[0].get("lines")))
    _check("v16: wrapped panel title reserves space above the plot",
           bool(m_t) and m_t[0]["plot"][1] > m_t[0]["panel"]["y0"] + 30,
           str(m_t and (m_t[0]["panel"], m_t[0]["plot"])))

    # long series names wrap in the legend but keep their full text
    issues_leg = layout.Issues()
    sc_leg, m_leg, dm_leg, i_leg = layout.build_figure(
        {"width_mm": 120, "panel_size": [300, 240]},
        [{"id": "a", "type": "bar", "data": "D:legwrap", "x": "Dose",
          "y": "Response", "series": "Genotype", "agg": "mean"}],
        res, issues_leg)
    leglabs = [e for e in sc_leg.layers.get("layer-legend", [])
               if e.get("id", "").startswith("a-leglabel-")]
    got_leg = {e.get("data", {}).get("series"): (e.get("lines") or [e.get("s")])
               for e in leglabs}
    _check("v16: long legend names wrap without losing text",
           len(leglabs) == 2
           and all(len(w2) >= 2 for w2 in got_leg.values())
           and all("".join("".join(w2).split()) == "".join(name.split())
                   for name, w2 in got_leg.items()),
           str(got_leg))

    # heat: order moves x categories, column_order moves series to the front
    issues_h = layout.Issues()
    cd_h = layout.resolve_chart_block(
        {"id": "h1", "type": "heat", "data": "D:heat", "x": "Gene",
         "y": ["WT", "MT", "KN"], "column_order": ["KN"]}, res, issues_h)
    cd_o = layout.resolve_chart_block(
        {"id": "h2", "type": "heat", "data": "D:heat", "x": "Gene",
         "y": ["WT", "MT", "KN"], "order": ["g3", "g1"]}, res, issues_h)
    _check("v16: heat column_order moves series to the front",
           cd_h["heat"]["s"][0] == "KN"
           and set(cd_h["heat"]["s"]) == {"WT", "MT", "KN"},
           str(cd_h["heat"]["s"]))
    _check("v16: heat order moves x categories to the front",
           cd_o["heat"]["x"][:2] == ["g3", "g1"]
           and cd_o["order"][:2] == ["g3", "g1"],
           str(cd_o["heat"]["x"]))
    # column_order doubles as category order on non-heat charts
    cd_b = layout.resolve_chart_block(
        {"id": "b1", "type": "bar", "data": "D:viability", "x": "Compound",
         "y": "Viability (%)", "column_order": ["Trt2", "Ctrl"]},
        res, issues_h)
    _check("v16: column_order orders categories on bar charts too",
           cd_b["order"][:2] == ["Trt2", "Ctrl"], str(cd_b["order"]))


    # ---- 23. status command + ack: field (v1.7.0) -------------------------
    in23 = os.path.join(tmp, "in23")
    wk23 = os.path.join(tmp, "wk23")
    out23 = os.path.join(tmp, "out23")
    os.makedirs(in23, exist_ok=True)
    shutil.copy(csv1, os.path.join(in23, "viability.csv"))
    r23 = _cli(["status"], in23, wk23, out23)
    _check("v17: status works before any build",
           r23.returncode == 0 and "budget" in r23.stdout, r23.stdout[:200])
    r23b = _cli(["prepare"], in23, wk23, out23)
    _check("v17: prepare succeeds on a plain csv fixture",
           r23b.returncode == 0, (r23b.stdout + r23b.stderr)[-300:])
    r23c = _cli(["status"], in23, wk23, out23)
    _check("v17: status reports elapsed budget after a build",
           r23c.returncode == 0 and "elapsed" in r23c.stdout,
           r23c.stdout[:300])

    issues_ack = layout.Issues()
    cd_ack = layout.resolve_chart_block(
        {"id": "k1", "type": "bar", "data": "D:viability", "x": "Compound",
         "y": "Viability (%)", "ack": "log scale skipped: values all positive"},
        res, issues_ack)
    _check("v17: ack: field records an acknowledged choice",
           any(it["code"] == "ACKNOWLEDGED" for it in issues_ack.items),
           str([(it["code"], it.get("msg")) for it in issues_ack.items]))

    # ---- 24. standalone re-verification of the shipped SVG (v1.7.2) -------
    in24 = os.path.join(tmp, "in24")
    wk24 = os.path.join(tmp, "wk24")
    out24 = os.path.join(tmp, "out24")
    os.makedirs(in24, exist_ok=True)
    shutil.copy(csv1, os.path.join(in24, "viability.csv"))
    spec24 = os.path.join(in24, "spec.json")
    with open(spec24, "w", encoding="utf-8") as f:
        json.dump({"figure": {"width_mm": 90},
                   "charts": [{"id": "a", "type": "bar", "data": "D:viability",
                               "x": "Compound", "y": "Viability (%)"}],
                   "output": {"stem": "figure"}}, f)
    r24 = _cli(["make", "--spec", spec24], in24, wk24, out24)
    _check("v18: make persists verify_metas.json for standalone re-verification",
           r24.returncode == 0
           and os.path.exists(os.path.join(out24, "verify_metas.json")),
           (r24.stdout + r24.stderr)[-300:])
    r24b = _cli(["verify"], in24, wk24, out24)
    _check("v18: standalone verify passes on the shipped figure",
           r24b.returncode == 0 and '"fail": 0' in r24b.stdout
           and "[pass] data_mapping_readback" in r24b.stdout
           and "[pass] numbers_units_provenance" in r24b.stdout,
           (r24b.stdout + r24b.stderr)[-300:])
    svg24 = os.path.join(out24, "figure.svg")
    txt24 = open(svg24, encoding="utf-8").read()
    i24 = txt24.find('-bar-0"')
    j24 = txt24.find('height="', i24) if i24 != -1 else -1
    k24 = txt24.find('"', j24 + len('height="')) if j24 != -1 else -1
    tampered_ok = i24 != -1 and j24 != -1 and k24 > j24
    if tampered_ok:
        with open(svg24, "w", encoding="utf-8") as f:
            f.write(txt24[:j24 + len('height="')] + "999.0" + txt24[k24:])
    r24c = _cli(["verify"], in24, wk24, out24)
    _check("v18: standalone verify fails loudly on tampered bar geometry",
           tampered_ok and '"fail": 0' not in r24c.stdout
           and ("[fail] data_mapping_readback" in r24c.stdout
                or "[fail] zero_based_bars" in r24c.stdout),
           (r24c.stdout + r24c.stderr)[-300:])
    r24d = _cli(["make", "--spec", spec24], in24, wk24, out24)
    r24e = _cli(["verify"], in24, wk24, out24)
    _check("v18: re-make restores a fully re-verifiable figure",
           r24d.returncode == 0 and '"fail": 0' in r24e.stdout
           and "[pass] data_mapping_readback" in r24e.stdout,
           (r24e.stdout + r24e.stderr)[-300:])

    # ---- 25. label occlusion check (v1.7.3) ---------------------------------
    issues25 = layout.Issues()
    blocks25 = [{"id": "o", "type": "bar", "data": "D:viability", "x": "Compound",
                 "y": "Viability (%)"}]
    sc25, m25, d25, i25 = layout.build_figure({"width_mm": 120}, blocks25,
                                              res, issues25)
    # injected well right of the y tick labels so only the pair overlaps
    sc25.add("layer-labels", {"kind": "text", "id": "o-over-a", "x": 200, "y": 30,
                              "s": "Alpha", "size_pt": 10, "fill": "#111111",
                              "anchor": "start"})
    sc25.add("layer-labels", {"kind": "text", "id": "o-over-b", "x": 201, "y": 32,
                              "s": "Alpha long overlapping label", "size_pt": 10,
                              "fill": "#111111", "anchor": "start"})
    p25 = os.path.join(tmp, "t25.svg")
    with open(p25, "w", encoding="utf-8") as f:
        f.write(sc25.to_svg(width_mm=i25["print_width_mm"]))
    rep25 = verify.verify(p25, m25, d25, res, blocks25, style, formats=["svg"])
    ck25 = [ck for ck in rep25["checks"] if ck["name"] == "label_occlusion"]
    warn25 = [r for r in (ck25[0]["rows"] if ck25 else [])
              if r["status"] == "warn"]
    _check("v19: label_occlusion warns on severe text-on-text overlap",
           len(ck25) == 1 and ck25[0]["status"] == "warn" and warn25
           and all(r["where"] in ("o-over-a", "o-over-b") for r in warn25),
           json.dumps(ck25[:1])[:300])
    sc26, m26, d26, i26 = layout.build_figure({"width_mm": 120}, blocks25,
                                              res, layout.Issues())
    sc26.add("layer-labels", {"kind": "text", "id": "o-rot", "x": 200, "y": 30,
                              "s": "Alpha", "size_pt": 10, "fill": "#111111",
                              "anchor": "start", "rotate": -45})
    sc26.add("layer-labels", {"kind": "text", "id": "o-upright", "x": 201, "y": 32,
                              "s": "Alpha long overlapping label", "size_pt": 10,
                              "fill": "#111111", "anchor": "start"})
    p26 = os.path.join(tmp, "t26.svg")
    with open(p26, "w", encoding="utf-8") as f:
        f.write(sc26.to_svg(width_mm=i26["print_width_mm"]))
    rep26 = verify.verify(p26, m26, d26, res, blocks25, style, formats=["svg"])
    ck26 = [ck for ck in rep26["checks"] if ck["name"] == "label_occlusion"]
    _check("v19: rotated labels are excluded from occlusion pairing",
           len(ck26) == 1 and ck26[0]["status"] == "pass",
           json.dumps(ck26[:1])[:300])
    in25 = os.path.join(tmp, "in25")
    wk25 = os.path.join(tmp, "wk25")
    out25 = os.path.join(tmp, "out25")
    os.makedirs(in25, exist_ok=True)
    shutil.copy(csv1, os.path.join(in25, "viability.csv"))
    spec25 = os.path.join(in25, "spec.json")
    with open(spec25, "w", encoding="utf-8") as f:
        json.dump({"figure": {"width_mm": 90},
                   "charts": [{"id": "a", "type": "bar", "data": "D:viability",
                               "x": "Compound", "y": "Viability (%)"}],
                   "output": {"stem": "figure"}}, f)
    r25 = _cli(["make", "--spec", spec25], in25, wk25, out25)
    _check("v19: make reports 16 checks, clean on a normal chart",
           r25.returncode == 0 and "status=success" in r25.stdout
           and "checks=16 fail=0 warn=0" in r25.stdout,
           (r25.stdout + r25.stderr)[-300:])
    r25b = _cli(["verify"], in25, wk25, out25)
    _check("v19: standalone verify reports label_occlusion pass",
           r25b.returncode == 0 and '"fail": 0' in r25b.stdout
           and "[pass] label_occlusion" in r25b.stdout,
           (r25b.stdout + r25b.stderr)[-300:])

    # ---- 26. magnitude anomalies + log domain (v1.7.4) ---------------------
    mag_csv = os.path.join(tmp, "mag.csv")
    with open(mag_csv, "w", encoding="utf-8") as f:
        f.write("Compound,Value\nA,1e-8\nB,1.5\nC,1e8\n")
    in26 = os.path.join(tmp, "in26")
    wk26 = os.path.join(tmp, "wk26")
    out26 = os.path.join(tmp, "out26")
    os.makedirs(in26, exist_ok=True)
    shutil.copy(mag_csv, os.path.join(in26, "mag.csv"))
    spec26 = os.path.join(in26, "spec.json")
    with open(spec26, "w", encoding="utf-8") as f:
        json.dump({"figure": {"width_mm": 90},
                   "charts": [{"id": "x", "type": "bar", "data": "D:mag",
                               "x": "Compound", "y": "Value"}],
                   "output": {"stem": "figure"}}, f)
    r26 = _cli(["make", "--spec", spec26], in26, wk26, out26)
    r26v = _cli(["verify"], in26, wk26, out26)
    clamped26 = 0
    try:
        with open(os.path.join(out26, "figure.svg"), encoding="utf-8") as f:
            clamped26 = f.read().count('data-clamped="1"')
    except OSError:
        pass
    _check("v20: extreme linear bars warn and stay fully re-verifiable",
           r26.returncode == 0 and "status=success" in r26.stdout
           and "issue warn MAGNITUDE_SPAN" in r26.stdout
           and "issue warn SUBPIXEL_BAR" in r26.stdout
           and clamped26 == 2
           and '"fail": 0' in r26v.stdout
           and "[pass] data_mapping_readback" in r26v.stdout
           and "[pass] zero_based_bars" in r26v.stdout,
           (r26.stdout + r26v.stdout)[-400:])
    _check("v20: a normal chart carries no magnitude warnings",
           "MAGNITUDE_SPAN" not in r25.stdout
           and "SUBPIXEL_BAR" not in r25.stdout
           and "status=success" in r25.stdout,
           r25.stdout[-200:])

    log_csv = os.path.join(tmp, "logz.csv")
    with open(log_csv, "w", encoding="utf-8") as f:
        f.write("Time,Value\n1,100\n2,10\n3,0\n4,1\n")
    in26b = os.path.join(tmp, "in26b")
    wk26b = os.path.join(tmp, "wk26b")
    out26b = os.path.join(tmp, "out26b")
    os.makedirs(in26b, exist_ok=True)
    shutil.copy(log_csv, os.path.join(in26b, "logz.csv"))
    spec26b = os.path.join(in26b, "spec.json")
    with open(spec26b, "w", encoding="utf-8") as f:
        json.dump({"figure": {"width_mm": 90},
                   "charts": [{"id": "x", "type": "line", "data": "D:logz",
                               "x": "Time", "y": "Value", "log": True}],
                   "output": {"stem": "figure"}}, f)
    r26b = _cli(["make", "--spec", spec26b], in26b, wk26b, out26b)
    r26bv = _cli(["verify"], in26b, wk26b, out26b)
    dm26 = ""
    try:
        with open(os.path.join(out26b, "datamap.csv"), encoding="utf-8") as f:
            dm26 = f.read()
    except OSError:
        pass
    _check("v20: log axis skips non-positive rows with an honest reason",
           r26b.returncode == 0 and "status=success" in r26b.stdout
           and "issue warn LOG_DOMAIN" in r26b.stdout
           and '"fail": 0' in r26bv.stdout
           and "log axis cannot represent y=0" in dm26,
           (r26b.stdout + r26bv.stdout + dm26)[-400:])

    log2_csv = os.path.join(tmp, "logw.csv")
    with open(log2_csv, "w", encoding="utf-8") as f:
        f.write("Dose,Response\n1,1\n10,10\n100,100\n1000,1000\n")
    in26c = os.path.join(tmp, "in26c")
    wk26c = os.path.join(tmp, "wk26c")
    out26c = os.path.join(tmp, "out26c")
    os.makedirs(in26c, exist_ok=True)
    shutil.copy(log2_csv, os.path.join(in26c, "logw.csv"))
    spec26c = os.path.join(in26c, "spec.json")
    with open(spec26c, "w", encoding="utf-8") as f:
        json.dump({"figure": {"width_mm": 90},
                   "charts": [{"id": "x", "type": "line", "data": "D:logw",
                               "x": "Dose", "y": "Response", "log": True}],
                   "output": {"stem": "figure"}}, f)
    r26c = _cli(["make", "--spec", spec26c], in26c, wk26c, out26c)
    r26cv = _cli(["verify"], in26c, wk26c, out26c)
    _check("v20: wide-range log line builds and re-verifies (regression)",
           r26c.returncode == 0 and "status=success" in r26c.stdout
           and '"fail": 0' in r26cv.stdout
           and "[pass] data_mapping_readback" in r26cv.stdout,
           (r26c.stdout + r26cv.stdout)[-400:])

    log3_csv = os.path.join(tmp, "logn.csv")
    with open(log3_csv, "w", encoding="utf-8") as f:
        f.write("pH,Activity\n6.5,5.2\n6.8,6.1\n7.1,7.4\n7.4,8.2\n")
    in26d = os.path.join(tmp, "in26d")
    wk26d = os.path.join(tmp, "wk26d")
    out26d = os.path.join(tmp, "out26d")
    os.makedirs(in26d, exist_ok=True)
    shutil.copy(log3_csv, os.path.join(in26d, "logn.csv"))
    spec26d = os.path.join(in26d, "spec.json")
    with open(spec26d, "w", encoding="utf-8") as f:
        json.dump({"figure": {"width_mm": 90},
                   "charts": [{"id": "x", "type": "line", "data": "D:logn",
                               "x": "pH", "y": "Activity", "log": True}],
                   "output": {"stem": "figure"}}, f)
    r26d = _cli(["make", "--spec", spec26d], in26d, wk26d, out26d)
    r26dv = _cli(["verify"], in26d, wk26d, out26d)
    _check("v20: narrow-range log axis gets sub-decade ticks and re-verifies",
           r26d.returncode == 0 and "status=success" in r26d.stdout
           and '"fail": 0' in r26dv.stdout
           and "[pass] data_mapping_readback" in r26dv.stdout,
           (r26d.stdout + r26dv.stdout)[-400:])

    # ---- v27: sample sizes, style templates, export-width presets -----------
    csv_rep = os.path.join(tmp, "replicates.csv")
    with open(csv_rep, "w", encoding="utf-8") as f:
        f.write("Gene,Treatment,Value (%)\n")
        f.write("BRCA1,ctrl,10.1\nBRCA1,ctrl,10.4\nBRCA1,ctrl,9.8\n")
        f.write("BRCA1,trt,7.2\nBRCA1,trt,7.5\nBRCA1,trt,6.9\n")
        f.write("TP53,ctrl,12.0\nTP53,ctrl,12.3\nTP53,ctrl,11.8\n")
        f.write("TP53,trt,9.1\nTP53,trt,9.4\nTP53,trt,8.8\n")

    def _rep_blocks():
        return [
            {"id": "a", "type": "box", "data": "D:replicates",
             "x": "Treatment", "y": "Value (%)", "series": "Gene"},
            {"id": "b", "type": "bar", "data": "D:replicates",
             "x": "Treatment", "y": "Value (%)", "series": "Gene",
             "agg": "mean", "error": "sd", "values": True, "n": 3},
        ]

    in_rep = os.path.join(tmp, "in_rep")
    os.makedirs(in_rep, exist_ok=True)
    shutil.copy(csv_rep, os.path.join(in_rep, "replicates.csv"))
    tables_rep = dataio.index_tables(in_rep)
    res_rep = dataio.AnchorResolver(tables_rep, {}, in_rep)
    issues_rep = layout.Issues()
    blocks_rep = _rep_blocks()
    sc_rep, metas_rep, dms_rep, info_rep = layout.build_figure(
        {"width_mm": 170, "columns": 2}, blocks_rep, res_rep, issues_rep)
    _check("v27: box marks report n = replicates behind them",
           dms_rep and all(r.get("n") == 3 for r in dms_rep
                           if r["drawn"] and r["type"] == "box"),
           str([(r["x"], r["series"], r.get("n")) for r in dms_rep
                if r["type"] == "box"]))
    _check("v27: aggregated bars report n = contributing values",
           any(r["drawn"] and r["type"] == "bar" and r.get("n") == 3
               for r in dms_rep),
           str([(r["x"], r.get("n")) for r in dms_rep if r["type"] == "bar"]))
    p_rep = os.path.join(tmp, "t_rep.svg")
    with open(p_rep, "w", encoding="utf-8") as f:
        f.write(sc_rep.to_svg(width_mm=info_rep["print_width_mm"]))
    rep_rep = verify.verify(p_rep, metas_rep, dms_rep, res_rep,
                            blocks_rep, style)
    ss_rep = [c for c in rep_rep["checks"]
              if c["name"] == "sample_size_consistency"]
    _check("v27: declared n=3 matches every drawn mark (pass)",
           ss_rep and ss_rep[0]["status"] == "pass"
           and any("declared n=3 matches" in r["detail"]
                   for r in ss_rep[0]["rows"]),
           str(rep_rep["counts"]))
    blocks_rep_bad = _rep_blocks()
    blocks_rep_bad[1]["n"] = 5
    rep_bad = verify.verify(p_rep, metas_rep, dms_rep, res_rep,
                            blocks_rep_bad, style)
    ss_bad = [c for c in rep_bad["checks"]
              if c["name"] == "sample_size_consistency"]
    _check("v27: declared n=5 against actual n=3 warns and names the chart",
           ss_bad and ss_bad[0]["status"] == "warn"
           and any("declared n=5" in r["detail"] and r["where"] == "b"
                   for r in ss_bad[0]["rows"]),
           str(rep_bad["counts"]))
    rep_none = verify.verify(p_rep, metas_rep, dms_rep, res_rep,
                             _rep_blocks()[:1], style)
    ss_none = [c for c in rep_none["checks"]
               if c["name"] == "sample_size_consistency"]
    _check("v27: no declared n records an informative pass row",
           ss_none and ss_none[0]["status"] == "pass"
           and any("datamap.csv" in r["detail"] for r in ss_none[0]["rows"]),
           str(rep_none["counts"]))

    def _sp_blocks():
        return [{"id": "a", "type": "bar", "data": "D:viability",
                 "x": "Compound", "y": "Viability (%)"}]

    issues_sp = layout.Issues()
    _, _, _, info_sp = layout.build_figure({"size_preset": "double-column"},
                                           _sp_blocks(), res, issues_sp)
    _check("v27: size_preset double-column sets the 180 mm print width",
           abs(info_sp["print_width_mm"] - 180.0) < 1e-9,
           str(info_sp["print_width_mm"]))
    issues_sp2 = layout.Issues()
    _, _, _, info_sp2 = layout.build_figure({"size_preset": "huge"},
                                            _sp_blocks(), res, issues_sp2)
    _check("v27: unknown size_preset warns and keeps the px-derived width",
           any(i["code"] == "SIZE_PRESET_UNKNOWN" for i in issues_sp2.items)
           and abs(info_sp2["print_width_mm"] - scene.px_to_mm(360.0)) < 1e-9,
           str(info_sp2["print_width_mm"]))
    issues_sp3 = layout.Issues()
    _, _, _, info_sp3 = layout.build_figure(
        {"size_preset": "slide", "width_mm": 100}, _sp_blocks(), res,
        issues_sp3)
    _check("v27: explicit width_mm wins over size_preset",
           abs(info_sp3["print_width_mm"] - 100.0) < 1e-9
           and not issues_sp3.items,
           str(info_sp3["print_width_mm"]))

    st_tpl = layout.make_style("thesis-print", None)
    _check("v27: styles/thesis-print.json template overrides defaults",
           st_tpl["grid"] is True and st_tpl["tick_pt"] == 7.5
           and st_tpl["palette"][0] == "#0072B2",
           str({k: st_tpl[k] for k in ("grid", "tick_pt")}))
    issues_st = layout.Issues()
    st_unk = layout.make_style("no-such-template", None, issues_st)
    _check("v27: unknown style name warns and falls back to the default",
           any(i["code"] == "STYLE_UNKNOWN" for i in issues_st.items)
           and st_unk == layout.make_style(None, None),
           "")
    st_slide = layout.make_style("slides-wide", {"tick_pt": 11.0}, None)
    _check("v27: style_overrides still win over a template",
           st_slide["tick_pt"] == 11.0 and st_slide["axis_lw"] == 1.8,
           str({k: st_slide[k] for k in ("tick_pt", "axis_lw")}))

    spec_rep = os.path.join(in_rep, "spec.json")
    with open(spec_rep, "w", encoding="utf-8") as f:
        json.dump({"figure": {"width_mm": 170, "columns": 2},
                   "charts": _rep_blocks(),
                   "output": {"stem": "figure"}}, f)
    wk_rep = os.path.join(tmp, "wk_rep")
    out_rep = os.path.join(tmp, "out_rep")
    r_rep_cli = _cli(["make", "--spec", spec_rep], in_rep, wk_rep, out_rep)
    dm_hdr = []
    dm_path = os.path.join(out_rep, "datamap.csv")
    if os.path.exists(dm_path):
        with open(dm_path, newline="", encoding="utf-8") as f:
            dm_hdr = next(csv.reader(f))
    _check("v27: make ships the n column and passes the full check list",
           r_rep_cli.returncode == 0 and "status=success" in r_rep_cli.stdout
           and "checks=16 fail=0 warn=0" in r_rep_cli.stdout
           and "n" in dm_hdr,
           (r_rep_cli.stdout + r_rep_cli.stderr)[-400:])

    # ---- 28. CJK font fallback chain (v1.8.1) ------------------------------
    fam28 = fonts.svg_family()
    _check("v28: SVG font stack carries cross-platform CJK families",
           all(x in fam28 for x in ("Noto Sans CJK SC", "Source Han Sans SC",
                                    "WenQuanYi Micro Hei", "PingFang SC",
                                    "Microsoft YaHei", "SimHei")),
           fam28)

    # A junk font directory: Latin-only lookalikes must never be chosen as
    # the CJK font (the old fuzzy stem match could).
    junk28 = os.path.join(tmp, "junkfonts28")
    os.makedirs(junk28, exist_ok=True)
    for jn in ("NotoSans-Regular.ttf", "NotoSansCJKsc-Regular.otf"):
        with open(os.path.join(junk28, jn), "wb") as f:
            f.write(b"junk bytes, not a real font\x00\x01\x02\x03" * 8)
    _sv28 = (fonts._SEARCH_DIRS, fonts._fc_list, fonts._fc_list_cjk,
             fonts._extra_dirs)
    try:
        fonts._SEARCH_DIRS = [junk28]
        fonts._extra_dirs = lambda: [junk28]
        fonts._fc_list = lambda: []
        fonts._fc_list_cjk = lambda: []
        fonts._cache.clear()
        d28 = fonts.discover(force=True)
        c28 = d28.get("cjk")
        _check("v28: Latin lookalike never chosen as the CJK font",
               c28 is None
               or os.path.basename(c28) == "NotoSansCJKsc-Regular.otf",
               str(c28))

        # Hidden fonts: with pymupdf present, PDF/PNG must still render
        # CJK through its built-in font.
        fonts._SEARCH_DIRS = [os.path.join(tmp, "no-such-fonts-28")]
        fonts._extra_dirs = lambda: [os.path.join(tmp, "no-such-fonts-28")]
        fonts._cache.clear()
        try:
            import pymupdf as fitz28
        except ImportError:
            try:
                import fitz as fitz28
            except ImportError:
                fitz28 = None
        if fitz28 is not None:
            sc28 = scene.Scene(400, 200)
            sc28.add("layer-labels",
                     {"kind": "text", "id": "k28", "x": 10, "y": 100,
                      "s": "细胞活力", "size_pt": 12, "fill": "#111111",
                      "anchor": "start"})
            p28 = os.path.join(tmp, "t28.pdf")
            f28 = render.to_pdf(sc28, p28)
            _check("v28: CJK PDF draws through the pymupdf built-in font",
                   f28.get("cjk_source") == "pymupdf_builtin"
                   and f28.get("cjk_missing") is False,
                   str(f28))
            doc28 = fitz28.open(p28)
            txt28 = doc28[0].get_text()
            fnts28 = str(doc28[0].get_fonts())
            pix28 = doc28[0].get_pixmap(dpi=150)
            doc28.close()
            _check("v28: built-in CJK glyphs survive PDF text extraction",
                   "细胞活力" in txt28 and "Droid" in fnts28,
                   "text=%r fonts=%s" % (txt28[:40], fnts28[:80]))
            _s28 = pix28.samples
            _ink28 = sum(1 for i in range(0, len(_s28), pix28.n)
                         if _s28[i:i + 3] != b"\xff\xff\xff")
            _check("v28: built-in CJK rasterizes to real ink", _ink28 > 0,
                   "ink pixels: %d" % _ink28)
            p28n = os.path.join(tmp, "t28.png")
            f28n = render.to_png(sc28, p28n)
            _check("v28: CJK PNG renders through the MuPDF rasterizer",
                   f28n.get("cjk_source") == "pymupdf_builtin"
                   and os.path.getsize(p28n) > 0,
                   str(f28n))

            # Regression: rotated CJK labels must survive the PDF text path
            # and stay centred on the element anchor (SVG rotate semantics).
            sc28r = scene.Scene(400, 200)
            sc28r.add("layer-labels",
                      {"kind": "text", "id": "k28r", "x": 200, "y": 100,
                       "s": "旋转标签", "size_pt": 12, "fill": "#111111",
                       "anchor": "middle", "rotate": -90})
            p28r = os.path.join(tmp, "t28rot.pdf")
            f28r = render.to_pdf(sc28r, p28r)
            doc28r = fitz28.open(p28r)
            txt28r = doc28r[0].get_text()
            linfo28r = [(tuple(l["dir"]), l["bbox"])
                        for b in doc28r[0].get_text("dict")["blocks"]
                        for l in b.get("lines", [])]
            doc28r.close()
            s28r = f28r["size_pt"][0] / 400.0
            ok28r = any(d == (0.0, -1.0)
                        and abs((bb[1] + bb[3]) / 2.0 - 100.0 * s28r) < 4.0
                        for d, bb in linfo28r)
            _check("v28: rotated CJK label stays in the PDF",
                   f28r.get("cjk_missing") is False
                   and "旋转标签" in "".join(txt28r.split())
                   and ok28r,
                   "text=%r lines=%s" % (txt28r[:40], linfo28r))
        else:
            _check("v28: CJK PDF draws through the pymupdf built-in font",
                   True, "skipped: pymupdf unavailable")
            _check("v28: built-in CJK glyphs survive PDF text extraction",
                   True, "skipped: pymupdf unavailable")
            _check("v28: built-in CJK rasterizes to real ink",
                   True, "skipped: pymupdf unavailable")
            _check("v28: CJK PNG renders through the MuPDF rasterizer",
                   True, "skipped: pymupdf unavailable")
            _check("v28: rotated CJK label stays in the PDF",
                   True, "skipped: pymupdf unavailable")
    finally:
        (fonts._SEARCH_DIRS, fonts._fc_list, fonts._fc_list_cjk,
         fonts._extra_dirs) = _sv28
        fonts._cache.clear()

    # CLI end-to-end with Chinese labels: success via the fallback chain.
    in28 = os.path.join(tmp, "in28")
    os.makedirs(in28, exist_ok=True)
    with open(os.path.join(in28, "cjk.csv"), "w", encoding="utf-8") as f:
        f.write("类别,活力(%),组\n")
        f.write("对照组,88.5,A\n")
        f.write("处理组,64.2,B\n")
    spec28 = os.path.join(tmp, "spec28.json")
    with open(spec28, "w", encoding="utf-8") as f:
        json.dump({"figure": {"width_mm": 120},
                   "charts": [{"id": "a", "type": "bar", "data": "D:cjk",
                               "x": "类别", "y": "活力(%)"}],
                   "output": {"stem": "figure",
                              "formats": ["svg", "png", "pdf"]}}, f)
    wk28 = os.path.join(tmp, "wk28")
    out28 = os.path.join(tmp, "out28")
    r28 = _cli(["make", "--spec", spec28], in28, wk28, out28)
    res28 = {}
    try:
        with open(os.path.join(out28, "result.json"), encoding="utf-8") as f:
            res28 = json.load(f)
    except Exception:
        pass
    _check("v28: CLI builds the CJK figure to success via the fallback chain",
           r28.returncode == 0 and res28.get("status") == "success"
           and os.path.exists(os.path.join(out28, "figure.png")),
           (r28.stdout + r28.stderr)[-400:])

    # v1.8.2: CJK categories with value labels must not collide
    spec28v = os.path.join(tmp, "spec28v.json")
    with open(spec28v, "w", encoding="utf-8") as f:
        json.dump({"figure": {"width_mm": 120, "title": "图3. 化合物活力比较"},
                   "charts": [{"id": "a", "type": "bar", "data": "D:cjk",
                               "x": "类别", "y": "活力(%)", "values": True,
                               "title": "按组别分组的活力"}],
                   "output": {"stem": "figure",
                              "formats": ["svg", "png", "pdf"]}}, f)
    wk28v = os.path.join(tmp, "wk28v")
    out28v = os.path.join(tmp, "out28v")
    r28v = _cli(["make", "--spec", spec28v], in28, wk28v, out28v)
    _check("v29: CJK categories with value labels build to success",
           r28v.returncode == 0 and "status=success" in r28v.stdout,
           (r28v.stdout + r28v.stderr)[-300:])
    svg28v = ""
    p28v = os.path.join(out28v, "figure.svg")
    if os.path.exists(p28v):
        with open(p28v, encoding="utf-8") as f:
            svg28v = f.read()
    _check("v29: CJK value-label ids stay distinct",
           svg28v.count('id="a-vl-') == 2
           and 'id="a-vl-对照组None"' in svg28v
           and 'id="a-vl-处理组None"' in svg28v,
           "vl ids: %d" % svg28v.count('id="a-vl-'))

    # Same run with pymupdf stubbed out: honest partial, never a crash.
    stub28 = os.path.join(tmp, "stub28")
    os.makedirs(stub28, exist_ok=True)
    for sn in ("pymupdf.py", "fitz.py"):
        with open(os.path.join(stub28, sn), "wb") as f:
            f.write(b'raise ImportError("stub: pymupdf unavailable")\n')
    env28 = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                 PYTHONPATH=stub28 + os.pathsep
                 + os.environ.get("PYTHONPATH", ""))
    wk28b = os.path.join(tmp, "wk28b")
    out28b = os.path.join(tmp, "out28b")
    r28b = subprocess.run(
        [_sys.executable, sci, "--input", in28, "--work", wk28b,
         "--out", out28b, "make", "--spec", spec28],
        capture_output=True, text=True, timeout=300, env=env28)
    res28b = {}
    try:
        with open(os.path.join(out28b, "result.json"), encoding="utf-8") as f:
            res28b = json.load(f)
    except Exception:
        pass
    codes28b = set()
    try:
        with open(os.path.join(out28b, "issues.json"), encoding="utf-8") as f:
            codes28b = {i.get("code") for i in json.load(f)}
    except Exception:
        pass
    need_fmc = fonts.discover().get("cjk") is None
    # The PDF export is missing -> the pre-existing export_facts check
    # fails -> status failed (the same honest outcome any figure gets
    # without pymupdf). What matters: the run completes, records the
    # errors, still ships the PNG, and never crashes.
    _check("v28: without pymupdf the CJK run fails honestly, never crashes",
           res28b.get("status") == "failed"
           and "EXPORT_PDF" in codes28b
           and os.path.exists(os.path.join(out28b, "figure.png"))
           and (("FONT_MISSING_CJK" in codes28b) == need_fmc),
           str((res28b.get("status"), sorted(codes28b),
                (r28b.stdout + r28b.stderr)[-300:])))

    # measure() estimates full-width CJK metrics without a CJK font.
    if fonts.discover().get("cjk") is None:
        w28f = fonts.measure("中文ab", 12)[0]
        em28f = 12 * fonts.PT
        _check("v28: measure() estimates CJK width without a CJK font",
               2 * em28f <= w28f <= 4 * em28f,
               "%.1f px for '中文ab' at 12pt (em=%.1f px)" % (w28f, em28f))
    else:
        _check("v28: measure() estimates CJK width without a CJK font",
               True, "skipped: this system has a CJK font")

    # ---- v30: partial last row of a multi-panel grid -----------------------
    # A leftover panel must not leave an empty cell: with a single leftover
    # panel the last row spans the full grid width, and a partially filled
    # row of 2+ panels is centred.  Full rows keep the legacy geometry.
    issues30 = layout.Issues()
    blocks30 = [{"id": "a", "type": "bar", "data": "D:viability", "x": "Compound",
                 "y": "Viability (%)"},
                {"id": "b", "type": "line", "data": "D:dose", "x": "Dose",
                 "y": "Response", "sample": "Sample", "agg": "mean"},
                {"id": "c", "type": "heat", "data": "D:heat", "x": "Gene",
                 "wide_y": "WT,MT,KN"}]
    sc30, m30, _, i30 = layout.build_figure({"width_mm": 120, "columns": 2,
                                             "last_row": "span"},
                                            blocks30, res, issues30)
    pw30 = m30[0]["panel"]["w"]
    gap30 = m30[1]["panel"]["x0"] - m30[0]["panel"]["x0"] - pw30
    grid_w30 = 2 * pw30 + gap30
    last30 = m30[-1]["panel"]
    _check("v30: lone leftover panel spans the full grid width",
           abs(last30["w"] - grid_w30) < 1e-9
           and abs(last30["x0"] - m30[0]["panel"]["x0"]) < 1e-9,
           str(last30))
    issues30b = layout.Issues()
    blocks30b = blocks30 + [{"id": "d", "type": "bar", "data": "D:viability",
                             "x": "Compound", "y": "Viability (%)"},
                            {"id": "e", "type": "bar", "data": "D:viability",
                             "x": "Compound", "y": "Viability (%)"}]
    sc30b, m30b, _, i30b = layout.build_figure({"width_mm": 120, "columns": 3,
                                                "last_row": "centre"},
                                               blocks30b, res, issues30b)
    pw30b = m30b[0]["panel"]["w"]
    gap30b = m30b[1]["panel"]["x0"] - m30b[0]["panel"]["x0"] - pw30b
    grid_w30b = 3 * pw30b + 2 * gap30b
    row_w30b = 2 * pw30b + gap30b
    want30 = m30b[0]["panel"]["x0"] + (grid_w30b - row_w30b) / 2.0
    _check("v30: partially filled 2-panel row is centred",
           abs(m30b[3]["panel"]["x0"] - want30) < 1e-9
           and abs(m30b[4]["panel"]["x0"]
                   - (want30 + pw30b + gap30b)) < 1e-9,
           str([m["panel"]["x0"] for m in m30b]))

    # ---- v31: PDF export must rasterize filled marks -----------------------
    # Regression: an unsupported draw_rect keyword used to raise inside the
    # per-element try/except and silently drop every filled rectangle from
    # the PDF while the PNG/SVG paths stayed correct.
    issues31 = layout.Issues()
    blocks31 = [{"id": "a", "type": "bar", "data": "D:viability", "x": "Compound",
                 "y": "Viability (%)"}]
    sc31, m31, d31, i31 = layout.build_figure({"width_mm": 120}, blocks31, res, issues31)
    p31 = os.path.join(tmp, "t31.pdf")
    try:
        f31 = render.to_pdf(sc31, p31, print_width_mm=i31["print_width_mm"])
    except RuntimeError:
        f31 = None
    _check("v31: to_pdf reports zero draw errors on a normal figure",
           f31 is not None and f31.get("draw_errors") == 0,
           str(f31 and f31.get("draw_errors")))
    bar31 = next((r for r in d31 if r.get("drawn") and r.get("geom_px")), None)
    if bar31 is not None and f31 is not None:
        import pymupdf as fitz31
        w_pt31 = i31["print_width_mm"] * 72.0 / 25.4
        s31 = w_pt31 / sc31.width
        k31 = 150.0 / 72.0
        gx, gy, gw, gh = bar31["geom_px"]
        cx = int((gx + gw / 2.0) * s31 * k31)
        cy = int((gy + gh / 2.0) * s31 * k31)
        doc31 = fitz31.open(p31)
        pix31 = doc31[0].get_pixmap(dpi=150)
        i31px = (cy * pix31.width + cx) * pix31.n
        got31 = tuple(pix31.samples[i31px:i31px + 3])
        hex31 = layout.PALETTE[0].lstrip("#")
        exp31 = tuple(int(hex31[j:j + 2], 16) for j in (0, 2, 4))
        _check("v31: PDF bars rasterize with their fill colour",
               all(abs(got31[j] - exp31[j]) <= 6 for j in range(3)),
               "got %s want %s" % (got31, exp31))
    else:
        _check("v31: PDF bars rasterize with their fill colour", False,
               "no drawn bar with geom")

    # ---- v32: opt-in transparent background export -------------------------
    from PIL import Image as _Im32
    sc32, _, _, i32 = layout.build_figure(
        {"width_mm": 120, "background": "transparent"}, blocks31, res, issues31)
    svg32 = sc32.to_svg(width_mm=i32["print_width_mm"])
    p32 = os.path.join(tmp, "t32.png")
    f32 = render.to_png(sc32, p32, dpi=150)
    px32 = _Im32.open(p32).getpixel((0, 0))
    _check("v32: transparent background drops the bg rect and yields alpha PNG",
           sc32.bg is None and 'id="bg"' not in svg32
           and f32.get("background") == "transparent"
           and f32.get("color_space") == "sRGB"
           and px32[3] == 0,
           "bg=%r alpha=%r facts=%s" % (sc32.bg, px32,
                                        f32.get("background")))
    sc32w, _, _, i32w = layout.build_figure({"width_mm": 120}, blocks31,
                                            res, issues31)
    p32w = os.path.join(tmp, "t32w.png")
    f32w = render.to_png(sc32w, p32w, dpi=150)
    px32w = _Im32.open(p32w).getpixel((0, 0))
    _check("v32: default background stays opaque white",
           sc32w.bg == "#ffffff" and f32w.get("background") == "white"
           and tuple(px32w)[:3] == (255, 255, 255),
           str(px32w))

    # ---- v33: last_row default keeps the legacy grid; centre keeps a
    # lone leftover panel at its natural width (1.8.6 regression) -----------
    issues33 = layout.Issues()
    sc33, m33, _, i33 = layout.build_figure({"width_mm": 120, "columns": 2},
                                            blocks30, res, issues33)
    pw33 = m33[0]["panel"]["w"]
    gap33 = m33[1]["panel"]["x0"] - m33[0]["panel"]["x0"] - pw33
    grid_w33 = 2 * pw33 + gap33
    last33 = m33[-1]["panel"]
    _check("v33: default last row keeps the legacy left-aligned grid",
           abs(last33["w"] - pw33) < 1e-9
           and abs(last33["x0"] - m33[0]["panel"]["x0"]) < 1e-9,
           str(last33))
    sc33b, m33b, _, i33b = layout.build_figure(
        {"width_mm": 120, "columns": 2, "last_row": "centre"},
        blocks30, res, issues33)
    last33b = m33b[-1]["panel"]
    _check("v33: centre keeps a lone leftover panel at natural width, centred",
           abs(last33b["w"] - pw33) < 1e-9
           and abs(last33b["x0"]
                   - (m33b[0]["panel"]["x0"] + (grid_w33 - pw33) / 2.0)) < 1e-9,
           str(last33b))

    # ---- v34: make --auto infers the spec from readable sources ------------
    import auto as auto34

    def _t34(name, headers, rows):
        return dataio.Table(name, "<test>", headers, rows, "csv")

    tb34 = _t34("viab", ["Compound", "Viability (%)", "SD", "Sig"],
                [{"Compound": "Ctrl", "Viability (%)": "100", "SD": "4",
                  "Sig": ""},
                 {"Compound": "Trt1", "Viability (%)": "83.2", "SD": "4.1",
                  "Sig": "**"}])
    f34, _, _ = auto34._classify(tb34, "viab", {})
    _check("v34: auto bar picks precomputed error column and text sig",
           f34 and f34.get("type") == "bar" and f34.get("error") == "SD"
           and f34.get("sig") == "Sig" and f34.get("values") is True,
           str(f34))

    th34 = _t34("heat", ["Gene", "WT", "MT", "KN"],
                [{"Gene": "g1", "WT": "1.2", "MT": "0.4", "KN": "0.9"},
                 {"Gene": "g2", "WT": "", "MT": "0.7", "KN": "1.1"},
                 {"Gene": "g3", "WT": "-0.8", "MT": "-0.3", "KN": ""}])
    f34h, _, _ = auto34._classify(th34, "heat", {})
    _check("v34: auto heat from wide matrix with blanks",
           f34h and f34h.get("type") == "heat"
           and f34h.get("wide_y") == "WT,MT,KN", str(f34h))

    tx34 = _t34("expr", ["Gene", "Treatment", "Value (%)"],
                [{"Gene": g, "Treatment": tr, "Value (%)": v}
                 for g, tr, v in
                 [("A", "ctrl", "10"), ("A", "ctrl", "11"), ("A", "ctrl", "9"),
                  ("A", "trt", "7"), ("A", "trt", "8"), ("A", "trt", "6"),
                  ("B", "ctrl", "12"), ("B", "ctrl", "13"), ("B", "ctrl", "11"),
                  ("B", "trt", "5"), ("B", "trt", "6"), ("B", "trt", "4")]])
    f34x, _, _ = auto34._classify(tx34, "expr", {})
    _check("v34: auto box from replicates with series and per-group n",
           f34x and f34x.get("type") == "box"
           and f34x.get("series") == "Treatment" and f34x.get("n") == 3,
           str(f34x))

    td34 = _t34("dose", ["Dose", "Response", "Sample"],
                [{"Dose": "0", "Response": "2.1", "Sample": "A"},
                 {"Dose": "0", "Response": "1.8", "Sample": "B"},
                 {"Dose": "10", "Response": "10.4", "Sample": "A"},
                 {"Dose": "10", "Response": "11.0", "Sample": "B"}])
    f34d, _, _ = auto34._classify(td34, "dose", {})
    _check("v34: auto line from dose column, replicates aggregated",
           f34d and f34d.get("type") == "line" and f34d.get("x") == "Dose"
           and f34d.get("agg") == "mean" and f34d.get("error") == "sd",
           str(f34d))

    spec34, _, warn34 = auto34.infer({"viab": tb34, "heat": th34,
                                      "expr": tx34, "dose": td34}, {})
    _check("v34: infer builds multi-panel spec with 2 columns",
           spec34 and len(spec34["charts"]) == 4
           and spec34["figure"]["columns"] == 2
           and spec34["output"]["formats"] == ["svg", "png", "pdf"],
           str(warn34))
    spec34n, _, warn34n = auto34.infer({}, {})
    _check("v34: infer returns None spec with AUTO_NO_SPEC warning",
           spec34n is None and any("AUTO_NO_SPEC" in w for w in warn34n),
           str(warn34n))

    in34 = os.path.join(tmp, "auto_in")
    os.makedirs(in34, exist_ok=True)
    for fn in ("viability.csv", "dose.csv", "heat.csv"):
        shutil.copyfile(os.path.join(tmp, fn), os.path.join(in34, fn))
    wk34 = os.path.join(tmp, "wk34")
    out34 = os.path.join(tmp, "out34")
    r34 = _cli(["make", "--auto"], in34, wk34, out34)
    st34 = None
    try:
        with open(os.path.join(out34, "result.json"), encoding="utf-8") as f:
            st34 = json.load(f).get("status")
    except Exception:
        pass
    _check("v34: make --auto end-to-end success",
           r34.returncode == 0 and st34 == "success"
           and os.path.exists(os.path.join(wk34, "auto_spec.json"))
           and os.path.exists(os.path.join(wk34, "auto_decisions.json")),
           "rc=%s status=%s out=%s" % (r34.returncode, st34,
                                       r34.stdout[-200:]))

    in34b = os.path.join(tmp, "auto_in_txt")
    os.makedirs(in34b, exist_ok=True)
    with open(os.path.join(in34b, "note.txt"), "w", encoding="utf-8") as f:
        f.write("A note without any tabular data.\n")
    r34b = _cli(["make", "--auto"], in34b, os.path.join(tmp, "wk34b"),
                os.path.join(tmp, "out34b"))
    st34b = None
    try:
        with open(os.path.join(tmp, "out34b", "result.json"),
                  encoding="utf-8") as f:
            st34b = json.load(f).get("status")
    except Exception:
        pass
    _check("v34: make --auto without tables -> AUTO_NO_SPEC, no figure",
           r34b.returncode == 2 and st34b == "failed"
           and not os.path.exists(os.path.join(tmp, "out34b", "figure.svg")),
           "rc=%s status=%s" % (r34b.returncode, st34b))

    # ---- v35: a dose table is never hijacked into heat by a heatmap mention --
    td35 = _t34("dose", ["Dose", "Response", "Sample"],
                [{"Dose": "0", "Response": "2.1", "Sample": "A"},
                 {"Dose": "0", "Response": "1.8", "Sample": "B"},
                 {"Dose": "10", "Response": "10.4", "Sample": "A"},
                 {"Dose": "10", "Response": "11.0", "Sample": "B"},
                 {"Dose": "30", "Response": "20.3", "Sample": "A"},
                 {"Dose": "30", "Response": "21.1", "Sample": "B"}])
    f35, _, _ = auto34._classify(td35, "dose", {"want_heat": True})
    _check("v35: heatmap workorder does not hijack a dose table into heat",
           f35 and f35.get("type") == "line" and f35.get("x") == "Dose",
           str(f35))

    # ---- v35: percent-suffixed values are numbers (unit travels in header) --
    _check("v35: percent-suffixed values parse as numbers",
           dataio._to_float("83.2%") == 83.2 and dataio._to_float("100 %") == 100.0
           and dataio._to_float("50%") == 50.0 and dataio._to_float("-") is None
           and dataio._to_float("abc%") is None,
           "pct parse")
    tp35 = _t34("viab", ["Compound", "Viability (%)", "SD"],
                [{"Compound": "Ctrl", "Viability (%)": "100%", "SD": "4"},
                 {"Compound": "Trt1", "Viability (%)": "83.2%", "SD": "4.1"},
                 {"Compound": "Trt2", "Viability (%)": "61.5%", "SD": "5.2"}])
    f35p, _, _ = auto34._classify(tp35, "viab", {})
    _check("v35: percent column classifies as bar with precomputed error",
           f35p and f35p.get("type") == "bar" and f35p.get("error") == "SD",
           str(f35p))

    # ---- v36: workorder kind wins, grouped scatter, axis sanity -----------
    tg36 = _t34("cells", ["CellType", "Size", "Expression"],
                [{"CellType": ct, "Size": s, "Expression": e}
                 for ct, s, e in
                 [("T", "5.2", "100"), ("T", "5.2", "80"), ("T", "6.3", "120"),
                  ("T", "3.9", "70"), ("B", "4.8", "95"), ("B", "5.5", "110"),
                  ("B", "4.2", "60"), ("B", "5.5", "130")]])
    f36, _, _ = auto34._classify(tg36, "cells", {"want_scatter": True})
    _check("v36: grouped scatter from workorder + categorical grouping",
           f36 and f36.get("type") == "scatter" and f36.get("x") == "Size"
           and f36.get("y") == "Expression" and f36.get("series") == "CellType",
           str(f36))

    in36 = os.path.join(tmp, "auto_scatter")
    os.makedirs(in36, exist_ok=True)
    with open(os.path.join(in36, "cells.csv"), "w", encoding="utf-8") as f:
        f.write("CellType,Size,Expression\n")
        for ct, s, e in [("T", "5.2", "100"), ("T", "5.2", "80"),
                         ("T", "6.3", "120"), ("T", "3.9", "70"),
                         ("B", "4.8", "95"), ("B", "5.5", "110"),
                         ("B", "4.2", "60"), ("B", "5.5", "130")]:
            f.write("%s,%s,%s\n" % (ct, s, e))
    with open(os.path.join(in36, "task.md"), "w", encoding="utf-8") as f:
        f.write("Draw a scatter plot of Expression versus Size for each cell "
                "type.\n")
    out36 = os.path.join(tmp, "out36")
    r36 = _cli(["make", "--auto"], in36, os.path.join(tmp, "wk36"), out36)
    svg36 = ""
    try:
        with open(os.path.join(out36, "figure.svg"), encoding="utf-8") as f:
            svg36 = f.read()
    except Exception:
        pass
    import re as _re36
    pt_ids = _re36.findall(r'id="([^"]*-pt-[^"]*)"', svg36)
    st36 = None
    try:
        with open(os.path.join(out36, "result.json"), encoding="utf-8") as f:
            st36 = json.load(f).get("status")
    except Exception:
        pass
    _check("v36: grouped scatter e2e draws 8 unique-id points and verifies",
           r36.returncode == 0 and st36 == "success" and len(pt_ids) == 8
           and len(set(pt_ids)) == 8,
           "rc=%s status=%s pts=%s uniq=%s" % (r36.returncode, st36,
                                                len(pt_ids), len(set(pt_ids))))

    tb36 = _t34("viab", ["Compound", "Viability (%)"],
                [{"Compound": c, "Viability (%)": v}
                 for c, v in [("Ctrl", "100"), ("Ctrl", "98"), ("Ctrl", "102"),
                              ("Ctrl", "99"), ("Trt", "80"), ("Trt", "78"),
                              ("Trt", "82"), ("Trt", "79")]])
    f36b, _, _ = auto34._classify(tb36, "viab", {"want_bar": True})
    _check("v36: explicit bar request beats the box read at 4 replicates",
           f36b and f36b.get("type") == "bar" and f36b.get("agg") == "mean"
           and f36b.get("error") == "sd", str(f36b))
    f36c, _, _ = auto34._classify(tb36, "viab", {})
    _check("v36: without a request 4 replicates still read as box",
           f36c and f36c.get("type") == "box", str(f36c))

    tw36 = _t34("course", ["Gene", "Time 0", "Time 6", "Time 24"],
                [{"Gene": "g%d" % i, "Time 0": str(round(1 + i * 0.37, 2)),
                  "Time 6": str(round(2 + i * 0.11, 2)),
                  "Time 24": str(round(0.5 + i * 0.23, 2))} for i in range(8)])
    f36d, _, _ = auto34._classify(tw36, "course", {})
    _check("v36: time-headed wide matrix of measurements stays a heat matrix",
           f36d and f36d.get("type") == "heat"
           and f36d.get("wide_y") == "Time 0,Time 6,Time 24", str(f36d))

    td36 = _t34("dose1", ["Dose", "Response"],
                [{"Dose": "0", "Response": "2.1"},
                 {"Dose": "10", "Response": "10.4"},
                 {"Dose": "30", "Response": "20.3"},
                 {"Dose": "100", "Response": "31.0"}])
    f36e, _, _ = auto34._classify(td36, "dose1", {})
    _check("v36: single-rep coarse dose ladder still reads as line",
           f36e and f36e.get("type") == "line" and f36e.get("x") == "Dose",
           str(f36e))
    f36f, _, _ = auto34._classify(td36, "dose1", {"want_scatter": True})
    _check("v36: scatter request wins over the line read on a dose axis",
           f36f and f36f.get("type") == "scatter"
           and f36f.get("x") == "Dose", str(f36f))

    t36 = _t34("m", ["X", "Y", "Z"],
               [{"X": str(0.5 + i), "Y": str(i * 2), "Z": str(i * 3)}
                for i in range(6)])
    f36g, _, w36g = auto34._classify(t36, "m", {"want_scatter": True})
    _check("v36: three numeric columns scatter the first two with a warning",
           f36g and f36g.get("type") == "scatter"
           and f36g.get("x") == "X" and f36g.get("y") == "Y"
           and any("3 numeric columns" in w for w in w36g), str(f36g))

    t36b = _t34("s", ["Group", "Value"],
                [{"Group": "a", "Value": "1"}, {"Group": "b", "Value": "2"},
                 {"Group": "c", "Value": "3"}])
    f36h, _, w36h = auto34._classify(t36b, "s", {"want_box": True})
    _check("v36: box request without replicates warns and draws a bar",
           f36h and f36h.get("type") == "bar"
           and any("a box needs replicates" in w for w in w36h), str(f36h))

    # ---- v38: result.json indexes the six completeness checkpoints ---------
    rep38 = report.build_result({"case_id": "t1"}, tmp, verify_rep=rep,
                                metas=metas, datamaps=dms,
                                export_facts={"png": pf, "pdf": vf},
                                paths={"svg": p,
                                       "png": os.path.join(tmp, "t1.png"),
                                       "pdf": os.path.join(tmp, "t1.pdf")})
    comp38 = rep38.get("completeness") or []
    names38 = [c.get("checkpoint") for c in comp38]
    _check("v38: result carries the six completeness checkpoints",
           names38 == ["scientific_entities", "spatial_relations",
                       "data_encoding", "legend_annotation",
                       "editable_source", "export_formats"], str(names38))
    _check("v38: every completeness entry cites run evidence and is covered",
           all(c.get("evidence") and c.get("covered") for c in comp38),
           str(comp38))

    # ---- v37: heat y axis labels the series dimension, never "value" -------
    # A heat panel's y axis carries the series names (WT / MT / KN), so a
    # default label of "value" mislabels the axis.  Without y_label the axis
    # stays unlabelled and the value scale (with its unit) lives on the
    # colour bar; y_label names the axis when the case has a real dimension
    # name for it.
    issues37 = layout.Issues()
    blocks37 = [{"id": "h", "type": "heat", "data": "D:heat", "x": "Gene",
                 "wide_y": "WT,MT,KN"}]
    sc37, m37, d37, i37 = layout.build_figure({"width_mm": 120}, blocks37,
                                              res, issues37)
    lab37 = [e for e in sc37.layer("layer-labels") if e.get("id") == "h-ylabel"]
    cbar37 = [e for e in sc37.layer("layer-labels")
              if e.get("id") == "h-cbarlabel"]
    _check("v37: wide heat without y_label draws no y-axis label",
           not lab37, str(lab37))
    _check("v37: wide heat colour-bar title stays 'value'",
           bool(cbar37) and cbar37[0].get("s") == "value", str(cbar37))
    blocks37b = [dict(blocks37[0], y_label="Genotype")]
    sc37b, m37b, d37b, i37b = layout.build_figure({"width_mm": 120}, blocks37b,
                                                  res, layout.Issues())
    lab37b = [e for e in sc37b.layer("layer-labels")
              if e.get("id") == "h-ylabel"]
    _check("v37: y_label names the heat series axis",
           bool(lab37b) and lab37b[0].get("s") == "Genotype", str(lab37b))
    csv37 = os.path.join(tmp, "longheat.csv")
    with open(csv37, "w", encoding="utf-8") as f:
        f.write("Gene,Line,Value (%)\n")
        f.write("g1,WT,1.2\ng1,MT,0.4\ng2,WT,\ng2,MT,0.7\n")
    res37 = dataio.AnchorResolver(dataio.index_tables(tmp),
                                  dataio.index_text_sources(tmp), tmp)
    blocks37c = [{"id": "h", "type": "heat", "data": "D:longheat", "x": "Gene",
                  "series": "Line", "y": "Value (%)", "y_label": "Genotype"}]
    sc37c, m37c, d37c, i37c = layout.build_figure({"width_mm": 120}, blocks37c,
                                                  res37, layout.Issues())
    cbar37c = [e for e in sc37c.layer("layer-labels")
               if e.get("id") == "h-cbarlabel"]
    _check("v37: long heat colour-bar title keeps the value column and unit",
           bool(cbar37c) and cbar37c[0].get("s") == "Value (%)", str(cbar37c))
    p37 = os.path.join(tmp, "t37.svg")
    open(p37, "w", encoding="utf-8").write(
        sc37c.to_svg(width_mm=i37c["print_width_mm"]))
    pf37 = render.to_png(sc37c, os.path.join(tmp, "t37.png"), dpi=300,
                         print_width_mm=i37c["print_width_mm"])
    vf37 = render.to_pdf(sc37c, os.path.join(tmp, "t37.pdf"),
                         print_width_mm=i37c["print_width_mm"])
    rep37 = verify.verify(p37, m37c, d37c, res37, blocks37c, style,
                          export_facts={"png": pf37, "pdf": vf37},
                          rebuilt_svg=sc37c.to_svg(width_mm=i37c["print_width_mm"]))
    nup37 = [c for c in rep37["checks"]
             if c["name"] == "numbers_units_provenance"]
    _check("v37: long heat verify passes with the unit on the colour bar",
           rep37["status"] == "success" and bool(nup37)
           and nup37[0]["status"] == "pass", str(rep37["counts"]))

    shutil.rmtree(tmp, ignore_errors=True)
    n_fail = sum(1 for _, ok, _ in RESULTS if not ok)
    for name, ok, detail in RESULTS:
        print("  [%s] %s%s" % ("ok" if ok else "FAIL", name,
                               ("  -- " + detail) if detail and not ok else ""))
    print("selftest: %d/%d passed" % (len(RESULTS) - n_fail, len(RESULTS)))
    return 1 if n_fail else 0
