"""Schematic / mechanism / flow diagrams grounded in cited text.

Every node label should occur in the page of the cited source (optionally
via an explicit quote); a label that cannot be grounded is still drawn, but
is flagged in issues.json, noted in datamap.csv, and marked
data-ungrounded in the SVG without a data-src claim (no false anchor).
Edges cite the sentence they come from (`src`) and declare a relation
`kind` (activates/inhibits/binds/phosphorylates/transports/flows/indirect)
whose relation words should occur on the cited page, preferably in a
sentence naming both endpoints; kinds render differently (arrow, blunt
T-bar, end ticks, P badge, dashed); weakly grounded or unknown kinds are
drawn with the declared glyph (or as a plain connector) and flagged.
Author's own wording says `generic: true` and is flagged.  Group boxes
group node ids.
"""
from __future__ import annotations

import re

import fonts
import scene
from layout import Issues, TEXT_COLOR, MUTED_COLOR

NODE_SHAPES = ("box", "ellipse", "diamond")

# relation words per edge kind; matching is substring on whitespace-stripped,
# lowercased text, so inflections (inhibits/inhibition/suppressed) are caught
RELATION_KINDS = {
    "activates": ["activat", "stimulat", "induc", "promot", "enhanc",
                  "upregulat", "trigger", "increas", "leadto", "cause",
                  "initiat", "augment"],
    "inhibits": ["inhibit", "suppress", "block", "attenuat", "downregulat",
                 "prevent", "antagoniz", "repress", "decreas", "reduc",
                 "impair", "abolish", "negativ", "cease"],
    "binds": ["bind", "interact", "complex", "associat", "dock", "partner"],
    "phosphorylates": ["phosphoryl", "phospho", "kinase"],
    "transports": ["transport", "translocat", "shuttle", "import", "export",
                   "efflux", "influx", "traffick", "carri", "convey"],
    "flows": ["flow", "convert", "produc", "generat", "yield", "releas",
              "secrete", "synthes", "transform"],
    "indirect": ["indirect", "via", "through", "mediate", "consequent",
                 "result", "downstream", "upstream"],
}
KIND_COLORS = {
    "activates": "#3B6EA5", "inhibits": "#C44E52", "binds": "#7F7F7F",
    "phosphorylates": "#DD8452", "transports": "#8E6BB5", "flows": "#55A868",
    "indirect": "#666666",
}
# kinds drawn with an arrowhead; inhibits gets a blunt T-bar, binds end ticks
ARROW_KINDS = ("activates", "phosphorylates", "transports", "flows", "indirect")


def _norm(s):
    return "".join(str(s).split()).lower()


def _sentences(text):
    out, cur = [], ""
    for ch in str(text):
        cur += ch
        if ch in ".;:!?\n":
            if cur.strip():
                out.append(cur)
            cur = ""
    if cur.strip():
        out.append(cur)
    return out


def _kind_stems(kind, hay_norm):
    """Relation-word stems of `kind` occurring in whitespace-stripped text."""
    stems = RELATION_KINDS.get(kind) or []
    hits = [w for w in stems if w in hay_norm]
    if kind == "phosphorylates":
        # "dephosphorylates" is the opposite direction: a hit only counts if
        # some occurrence of the stem is not preceded by "de"
        import re
        hits = [w for w in hits
                if re.search("(?<!de)" + re.escape(w), hay_norm)]
    return hits


def _edge_grounding(kind, label_a, label_b, page_text):
    """Return (status, detail). status: 'sentence' | 'page' | 'weak' | 'miss'.

    'sentence': the kind's relation word occurs in a sentence that also names
    both endpoints (the strongest available word-level evidence).
    'page':     relation word somewhere on the cited page, endpoints too.
    'weak':     endpoints on the page but no relation word for the kind.
    'miss':     not even the endpoints are on the page."""
    hay = _norm(page_text)
    a, b = _norm(label_a), _norm(label_b)
    both_pages = (not a or a in hay) and (not b or b in hay)
    if not both_pages:
        return "miss", "endpoint label(s) absent from cited page"
    if not kind:
        return "page", "no kind declared; endpoints present on page"
    for sent in _sentences(page_text):
        hs = _norm(sent)
        if (not a or a in hs) and (not b or b in hs):
            if _kind_stems(kind, hs):
                return "sentence", "relation word for %r in a sentence naming both endpoints" % kind
    if _kind_stems(kind, hay):
        return "page", "relation word for %r on the cited page (no single sentence names both endpoints)" % kind
    return "weak", "no relation word for %r found on the cited page" % kind


# fast graph DSL: one statement per line (see _parse_graph)
_GRAPH_OP_RES = [
    (re.compile(r"-\[([A-Za-z]+)\]->"), "custom"),
    (re.compile(r"-P->"), "phosphorylates"),
    (re.compile(r"\.\.>"), "indirect"),
    (re.compile(r"-->|->"), "activates"),
    (re.compile(r"-\|"), "inhibits"),
    (re.compile(r"--"), "binds"),
    (re.compile(r"~>"), "transports"),
    (re.compile(r"=>"), "flows"),
]


def _parse_graph(lines, issues):
    """Parse the fast graph DSL into (nodes, edges, groups).

    One statement per line:
      node NAME | LABEL [| @ANCHOR] [| ROW,COL]   explicit node definition
      group LABEL : NAME, NAME, ...               group box
      NAME OP NAME [@ANCHOR]                      relation line

    OP is one of: `->` activates, `-|` inhibits, `--` binds, `-P->`
    phosphorylates, `~>` transports, `=>` flows, `..>` indirect, and
    `-[kind]->` for any supported kind.  Nodes named only in relation lines
    are created with that line's anchor as their src (the cited sentence
    names both endpoints, so the label is grounded there); without an anchor
    they are flagged as the author's own wording at build time.  Unpositioned
    nodes are laid out automatically, three per row, below any explicitly
    positioned ones.  Unparsable lines are reported and skipped; the rest of
    the graph still builds.
    """
    nodes, edges, groups = {}, [], []
    order = []

    def _touch(nid):
        if nid not in nodes:
            nodes[nid] = {"id": nid, "label": nid}
            order.append(nid)

    def _bad(ln, msg):
        issues.error("DIAGRAM_GRAPH_LINE", "line %d" % ln, msg)

    for ln, line in enumerate(lines or [], 1):
        s = str(line).strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("node "):
            parts = [x.strip() for x in s[5:].split("|")]
            if len(parts) < 2 or not parts[0] or " " in parts[0]:
                _bad(ln, "node line needs: node NAME | LABEL [| @ANCHOR] "
                         "[| ROW,COL]  (got %r)" % s)
                continue
            nid = parts[0]
            _touch(nid)
            n = nodes[nid]
            label = parts[1]
            if "@" in label:
                label, anchor = [x.strip() for x in label.split("@", 1)]
                if anchor:
                    n["src"] = anchor
            if label:
                n["label"] = label
            for extra in parts[2:]:
                if extra.startswith("@"):
                    n["src"] = extra[1:].strip()
                elif "," in extra:
                    try:
                        r, c = extra.split(",")
                        n["row"], n["col"] = int(r), int(c)
                    except Exception:
                        _bad(ln, "node position must be ROW,COL integers "
                                 "(got %r)" % extra)
                else:
                    _bad(ln, "unrecognised node field (got %r); fields are "
                             "LABEL, @ANCHOR, ROW,COL" % extra)
            continue
        if s.startswith("group "):
            body = s[6:].strip()
            if ":" not in body:
                _bad(ln, "group line needs: group LABEL : A, B  (got %r)" % s)
                continue
            glabel, members = body.split(":", 1)
            mem = [m.strip() for m in members.split(",") if m.strip()]
            if not glabel.strip() or not mem:
                _bad(ln, "group line needs a label and members (got %r)" % s)
                continue
            for m in mem:
                _touch(m)
            groups.append({"label": glabel.strip(), "members": mem})
            continue
        hit = None
        for rx, kind in _GRAPH_OP_RES:
            m = rx.search(s)
            if m:
                hit = (m, kind)
                break
        if not hit:
            _bad(ln, "unparsable graph line (use NAME -> NAME [@anchor], "
                     "node ... or group ...): %r" % s)
            continue
        m, kind = hit
        if kind == "custom":
            kind = (m.group(1) or "").lower()
        left = s[:m.start()].strip()
        rest = s[m.end():].strip()
        if not left or " " in left:
            _bad(ln, "left node name must be a single token (got %r)" % s)
            continue
        anchor = None
        if " @" in rest:
            rest, anchor = [x.strip() for x in rest.split(" @", 1)]
            anchor = anchor or None
        toks = rest.split()
        if not toks:
            _bad(ln, "relation line needs a right node name (got %r)" % s)
            continue
        if len(toks) > 1:
            _bad(ln, "unexpected text after the right node name (got %r); "
                     "edge labels need a JSON spec" % s)
            continue
        tgt = toks[0]
        _touch(left)
        _touch(tgt)
        edge = {"from": left, "to": tgt, "kind": kind or ""}
        if anchor:
            edge["src"] = anchor
            for end in (left, tgt):
                n = nodes[end]
                if n.get("label") == end and "src" not in n:
                    n["src"] = anchor
        edges.append(edge)
    explicit_rows = [int(n["row"]) for n in nodes.values() if "row" in n]
    base = (max(explicit_rows) + 1) if explicit_rows else 0
    auto = [nid for nid in order if "row" not in nodes[nid]]
    for i, nid in enumerate(auto):
        nodes[nid]["row"] = base + i // 3
        nodes[nid]["col"] = i % 3
    return [nodes[nid] for nid in order], edges, groups


def build_diagram(spec, resolver, issues):
    """Return (scene, metas, datamaps, info) like build_figure."""
    nodes = spec.get("nodes") or []
    edges = spec.get("edges") or []
    groups = spec.get("groups") or []
    if spec.get("graph"):
        gnodes, gedges, ggroups = _parse_graph(spec["graph"], issues)
        have = {str(n.get("id")) for n in nodes}
        nodes = list(nodes) + [n for n in gnodes if n["id"] not in have]
        edges = list(edges) + list(gedges)
        groups = list(groups) + list(ggroups)
    W = float(spec.get("width_px") or 640)
    H = float(spec.get("height_px") or 420)
    sc = scene.Scene(W, H, bg="#ffffff", title=str(spec.get("title") or ""),
                     desc="sciplot diagram", lang=str(spec.get("lang") or "en"))
    metas, dms = [], []
    pos = {}
    rows = max([int(n.get("row", 0)) for n in nodes] + [0])
    cols = max([int(n.get("col", 0)) for n in nodes] + [0])
    cw = (W - 80) / max(cols + 1, 1)
    ch = (H - 90) / max(rows + 1, 1)
    for n in nodes:
        nid = str(n.get("id"))
        src = n.get("src")
        label = str(n.get("label") or "")
        grounded = None
        ungrounded_note = ""
        if src:
            try:
                info = resolver.resolve(src)
                if info.get("kind") == "text":
                    hay = _norm(info.get("text", ""))
                    if n.get("quote"):
                        hay = hay  # quote checked by resolver itself
                    grounded = _norm(label) in hay
                else:
                    grounded = _norm(label) in _norm(
                        "".join(str(v) for v in info.get("values", []) or []))
            except Exception as e:
                issues.error("DIAGRAM_SRC", nid, "anchor %s: %s" % (src, e))
                ungrounded_note = ("cited anchor unresolvable; node drawn "
                                   "without a source claim")
        elif not n.get("generic"):
            issues.warn("DIAGRAM_NODE_UNGROUNDED", nid,
                        "node %r has no src anchor; drawn as the author's own "
                        "wording (cite a source or say generic: true)" % label)
            ungrounded_note = "no src anchor; drawn as the author's own wording"
        if src and grounded is False:
            issues.warn("DIAGRAM_LABEL_UNGROUNDED", nid,
                        "label %r not found in cited source %s; node drawn "
                        "and flagged ungrounded" % (label, src))
            ungrounded_note = "label not grounded in source; drawn and flagged"
        if not src and n.get("generic"):
            issues.warn("DIAGRAM_NODE_GENERIC", nid,
                        "node %r is the author's own wording (generic: true), "
                        "not grounded in a source anchor" % label)
            ungrounded_note = "author's own wording (generic: true)"
        el_src = None if ungrounded_note else src
        extra_data = {"ungrounded": "true"} if ungrounded_note else {}
        r = int(n.get("row", 0)); c = int(n.get("col", 0))
        cx = 40 + c * cw + cw / 2
        cy = 50 + r * ch + ch / 2
        shape = str(n.get("shape") or "box").lower()
        if shape not in NODE_SHAPES:
            shape = "box"
        nw = float(n.get("w") or min(cw * 0.8, 150))
        nh = float(n.get("h") or min(ch * 0.55, 46))
        pos[nid] = (cx, cy, nw, nh)
        lid = "%s-node-%s" % ("dg", nid)
        if shape == "box":
            sc.add("layer-nodes", {"kind": "rect", "id": lid, "x": cx - nw / 2,
                                   "y": cy - nh / 2, "w": nw, "h": nh, "rx": 4,
                                   "fill": n.get("fill", "#EAF1F8"),
                                   "stroke": "#3B6EA5", "stroke-width": 1.1,
                                   "src": el_src, "role": "node",
                                   "data": dict({"node": nid}, **extra_data)})
        elif shape == "ellipse":
            sc.add("layer-nodes", {"kind": "circle", "id": lid, "cx": cx, "cy": cy,
                                   "r": min(nw, nh) / 2, "fill": n.get("fill", "#EAF1F8"),
                                   "stroke": "#3B6EA5", "stroke-width": 1.1,
                                   "src": el_src, "role": "node",
                                   "data": dict({"node": nid}, **extra_data)})
        else:
            pts = [(cx, cy - nh / 2), (cx + nw / 2, cy), (cx, cy + nh / 2),
                   (cx - nw / 2, cy)]
            sc.add("layer-nodes", {"kind": "polygon", "id": lid, "pts": pts,
                                   "fill": n.get("fill", "#EAF1F8"),
                                   "stroke": "#3B6EA5", "stroke-width": 1.1,
                                   "src": el_src, "role": "node",
                                   "data": dict({"node": nid}, **extra_data)})
        sc.add("layer-annotations", {"kind": "text", "id": lid + "-lab",
                                     "x": cx, "y": cy + 3.5, "s": label,
                                     "size_pt": float(n.get("size_pt", 9)),
                                     "fill": TEXT_COLOR, "anchor": "middle",
                                     "src": el_src, "role": "node-label",
                                     "data": dict({"node": nid}, **extra_data)})
        metas.append({"id": nid, "letter": "", "panel": None, "type": "node",
                      "table": None, "geo": {}, "plot": [],
                      "yscale": {"lo": None, "hi": None, "kind": None}})
        dms.append({"chart": "diagram", "type": "node", "series": None, "x": nid,
                    "y": None, "y_source_text": label, "source_cell": src,
                    "drawn": True, "svg_id": lid, "note": ungrounded_note})
    for i, g in enumerate(groups):
        members = [m for m in (g.get("members") or []) if m in pos]
        if not members:
            continue
        xs = [pos[m][0] for m in members]
        ys = [pos[m][1] for m in members]
        x0, x1 = min(xs) - 46, max(xs) + 46
        y0, y1 = min(ys) - 34, max(ys) + 34
        sc.add("layer-group-boxes", {"kind": "rect", "id": "dg-group-%d" % i,
                                     "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0,
                                     "rx": 8, "fill": "none",
                                     "stroke": g.get("stroke", "#999999"),
                                     "stroke-width": 0.9, "role": "group",
                                     "data": {"members": ",".join(members)}})
        if g.get("label"):
            sc.add("layer-group-boxes", {"kind": "text", "id": "dg-group-%d-lab" % i,
                                         "x": x0 + 6, "y": y0 - 3,
                                         "s": str(g["label"]), "size_pt": 8.5,
                                         "fill": MUTED_COLOR, "anchor": "start",
                                         "role": "group-label",
                                         "src": g.get("src"),
                                         "data": {"group": g.get("label")}})
    import math

    labels = {str(n.get("id")): str(n.get("label") or "") for n in nodes}

    def _clip(fx, fy, fw, fh, tx, ty):
        dx, dy = tx - fx, ty - fy
        L = max(math.hypot(dx, dy), 1e-9)
        ux, uy = dx / L, dy / L
        # intersection with rectangle boundary centred at (fx, fy)
        txs = []
        if abs(ux) > 1e-9:
            txs.append((fw / 2) / abs(ux))
        if abs(uy) > 1e-9:
            txs.append((fh / 2) / abs(uy))
        t = min(txs) if txs else L
        t = min(t, L)
        return fx + ux * t, fy + uy * t

    def _dm_edge(i, a, b, e, drawn, svg_id, note):
        dms.append({"chart": "diagram", "type": "edge", "series": None,
                    "x": "%s->%s" % (a, b), "y": None,
                    "y_source_text": e.get("label") or e.get("kind") or "",
                    "source_cell": e.get("src"), "drawn": drawn,
                    "svg_id": svg_id, "note": note})

    for i, e in enumerate(edges):
        a, b = e.get("from"), e.get("to")
        kind = str(e.get("kind") or "").lower().strip()
        if kind and kind not in RELATION_KINDS:
            issues.warn("DIAGRAM_EDGE_KIND", "edge %d" % i,
                        "unknown kind %r (use one of: %s); drawn as a plain "
                        "connector" % (kind, ", ".join(sorted(RELATION_KINDS))))
            kind = ""
        if a not in pos or b not in pos:
            issues.warn("DIAGRAM_EDGE", "edge %d" % i,
                        "endpoint not drawn (%s -> %s)" % (a, b))
            _dm_edge(i, a, b, e, False, None, "endpoint node not drawn")
            continue
        src = e.get("src")
        generic = bool(e.get("generic"))
        page = None
        gstat, gdetail = "generic", "author's own wording (generic: true)"
        label_note = ""
        if src:
            try:
                info = resolver.resolve(src)
                page = info.get("text", "") if info.get("kind") == "text" \
                    else "".join(str(v) for v in info.get("values", []) or [])
            except Exception as exc:
                issues.error("DIAGRAM_SRC", "edge %d" % i,
                             "anchor %s: %s" % (src, exc))
                gstat, gdetail = ("broken", "cited anchor unresolvable; edge "
                                             "drawn without a source claim")
            else:
                gstat, gdetail = _edge_grounding(kind, labels.get(a, ""),
                                                 labels.get(b, ""), page)
                if gstat == "miss":
                    issues.warn("DIAGRAM_EDGE_UNGROUNDED", "edge %d" % i,
                                "%s -> %s: %s; edge drawn and flagged "
                                "ungrounded" % (a, b, gdetail))
                elif kind and gstat == "weak":
                    issues.warn("DIAGRAM_RELATION_MISMATCH", "edge %d" % i,
                                "%s -> %s: %s; edge drawn with the declared "
                                "kind and flagged ungrounded (drop kind: for "
                                "a plain connector, or generic: true to flag "
                                "it as the author's own wording)"
                                % (a, b, gdetail))
                elab = str(e.get("label") or "")
                if elab and _norm(elab) not in _norm(page):
                    issues.warn("DIAGRAM_LABEL_UNGROUNDED", "edge %d" % i,
                                "edge label %r not found in cited source %s; "
                                "edge drawn and flagged ungrounded"
                                % (elab, src))
                    label_note = "edge label not grounded in source"
        elif not generic:
            issues.warn("DIAGRAM_EDGE_UNGROUNDED", "edge %d" % i,
                        "%s -> %s has no src anchor; drawn as the author's "
                        "own wording (cite a source or say generic: true)"
                        % (a, b))
            gstat, gdetail = ("generic", "no src anchor; drawn as the author's "
                                         "own wording")
        else:
            issues.warn("DIAGRAM_EDGE_GENERIC", "edge %d" % i,
                        "edge %s -> %s is the author's own wording "
                        "(generic: true), not grounded in a source anchor"
                        % (a, b))
        ungrounded = gstat in ("miss", "weak", "broken", "generic") or not src
        el_src = None if ungrounded else src
        extra_data = {"ungrounded": "true"} if ungrounded else {}
        (x1, y1, w1, h1), (x2, y2, w2, h2) = pos[a], pos[b]
        sx_, sy_ = _clip(x1, y1, w1, h1, x2, y2)
        ex_, ey_ = _clip(x2, y2, w2, h2, x1, y1)
        color = e.get("stroke") or KIND_COLORS.get(kind) or "#444444"
        base = {"stroke": color, "stroke-width": float(e.get("lw", 1.0)),
                "role": "edge", "src": el_src,
                "data": dict({"from": a, "to": b, "kind": kind or "",
                              "arrow": "1" if e.get("arrow", True) else "0"},
                             **extra_data)}
        if kind == "indirect":
            base["stroke-dasharray"] = "4 3"
        eid = "dg-edge-%d" % i
        sc.add("layer-edges", dict(base, kind="line", id=eid,
                                   x1=sx_, y1=sy_, x2=ex_, y2=ey_))
        ang = math.atan2(ey_ - sy_, ex_ - sx_)
        L = 7.0
        if kind == "inhibits":
            # blunt T-bar at the target end: perpendicular to the line
            px, py = math.cos(ang + math.pi / 2), math.sin(ang + math.pi / 2)
            sc.add("layer-edges", {"kind": "line", "id": "%s-tbar" % eid,
                                   "x1": ex_ - 5.5 * px, "y1": ey_ - 5.5 * py,
                                   "x2": ex_ + 5.5 * px, "y2": ey_ + 5.5 * py,
                                   "stroke": color, "stroke-width": 1.3,
                                   "role": "tbar", "data": {"kind": kind}})
        elif kind == "binds":
            for endx, endy in ((sx_, sy_), (ex_, ey_)):
                px = math.cos(ang + math.pi / 2)
                py = math.sin(ang + math.pi / 2)
                sc.add("layer-edges", {"kind": "line",
                                       "id": "%s-tick-%d" % (eid, 0 if (endx, endy) == (sx_, sy_) else 1),
                                       "x1": endx - 4.5 * px, "y1": endy - 4.5 * py,
                                       "x2": endx + 4.5 * px, "y2": endy + 4.5 * py,
                                       "stroke": color, "stroke-width": 1.2,
                                       "role": "endtick", "data": {"kind": kind}})
        elif e.get("arrow", True) and (kind in ARROW_KINDS or not kind):
            for da in (2.6, -2.6):
                sc.add("layer-edges", {"kind": "line",
                                       "id": "%s-a%d" % (eid, 0 if da > 0 else 1),
                                       "x1": ex_, "y1": ey_,
                                       "x2": ex_ - L * math.cos(ang - da * 0.35),
                                       "y2": ey_ - L * math.sin(ang - da * 0.35),
                                       "stroke": color,
                                       "stroke-width": 1.0, "role": "arrowhead",
                                       "data": {"kind": kind or "activates"}})
        if kind == "phosphorylates":
            bx = sx_ + 0.72 * (ex_ - sx_)
            by = sy_ + 0.72 * (ey_ - sy_)
            sc.add("layer-edges", {"kind": "circle", "id": "%s-pbadge" % eid,
                                   "cx": bx, "cy": by, "r": 5.0,
                                   "fill": "#ffffff", "stroke": color,
                                   "stroke-width": 0.9, "role": "phospho-badge",
                                   "data": {"kind": kind}})
            sc.add("layer-annotations", {"kind": "text", "id": "%s-pbadge-t" % eid,
                                         "x": bx, "y": by + 2.2, "s": "P",
                                         "size_pt": 6.5, "fill": TEXT_COLOR,
                                         "anchor": "middle", "role": "phospho-badge-text",
                                         "data": {"kind": kind}})
        if e.get("label"):
            vertical = abs(x2 - x1) < abs(y2 - y1)
            lx = (x1 + x2) / 2 + (5 if vertical else 0)
            ly = (y1 + y2) / 2 + (-5 if not vertical else 0)
            sc.add("layer-annotations", {"kind": "text", "id": "%s-lab" % eid,
                                         "x": lx, "y": ly,
                                         "s": str(e["label"]), "size_pt": 8,
                                         "fill": MUTED_COLOR, "anchor": "start",
                                         "role": "edge-label", "src": el_src,
                                         "data": dict({"kind": kind or ""},
                                                      **extra_data)})
        note = gdetail
        if label_note:
            note = "%s; %s" % (gdetail, label_note)
        _dm_edge(i, a, b, e, True, eid, note)
    info = {"columns": 1, "rows": 1, "panel_size": [W, H], "style": {},
            "n_charts": len(nodes), "print_width_mm": float(spec.get("width_mm") or 160),
            "dpi": int(spec.get("dpi") or 300), "lang": str(spec.get("lang") or "en")}
    return sc, metas, dms, info
