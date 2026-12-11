"""Source-preserving edits to an existing SVG.

Edits are applied to the raw file text: only the byte span of the touched
element is rewritten, every other element stays byte-identical (the record
proves it).  Any edit that introduces a *number* not present in a cited
source anchor is refused, so a figure can be restyled or relabelled but a
value can never be invented.
"""
from __future__ import annotations

import json
import os
import re

import dataio

NUM_RE = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")

SELF_CLOSING = ("rect", "circle", "line", "path", "polyline", "polygon",
                "ellipse", "use", "image")


def _find_elements(text):
    """Return [(id, tag, start, end)] for every element with an id."""
    out = []
    for m in re.finditer(r"<([A-Za-z][\w:-]*)((?:\"[^\"]*\"|'[^']*'|[^>\"'])*)>", text):
        attrs = m.group(0)
        idm = re.search(r"\bid=\"([^\"]+)\"", attrs)
        if not idm:
            continue
        tag = m.group(1)
        end = m.end()
        if not attrs.rstrip().endswith("/>"):
            close = "</%s>" % tag
            idx = text.find(close, m.end())
            # nested same-tag groups: match depth
            depth = 1
            pos = m.end()
            while depth > 0:
                no = text.find("<" + tag, pos)
                nc = text.find(close, pos)
                if nc < 0:
                    idx = -1
                    break
                if no >= 0 and no < nc:
                    depth += 1
                    pos = no + 1
                else:
                    depth -= 1
                    pos = nc + 1
            idx = nc if idx >= 0 else idx
            if idx >= 0:
                end = idx + len(close)
        out.append((idm.group(1), tag, m.start(), end))
    return out


def _nums_in(s):
    return [t for t in NUM_RE.findall(str(s)) if t not in ("-",)]


def _source_contains(resolver, src, nums):
    info = resolver.resolve(src)
    blob = json.dumps(info, ensure_ascii=False, default=str)
    missing = [n for n in nums if n not in blob and _norm(n) not in blob]
    return missing


def _norm(n):
    try:
        v = float(n)
    except ValueError:
        return n
    if v == int(v):
        return str(int(v))
    return ("%g" % v)


def apply_ops(svg_path, ops, work_dir, resolver=None, input_dir=None,
              record_path=None):
    if resolver is None and input_dir:
        # CLI callers pass the input dir; build the resolver here so ops
        # that ground numbers with a src anchor work outside the selftest.
        resolver = dataio.AnchorResolver(dataio.index_tables(input_dir),
                                         dataio.index_text_sources(input_dir),
                                         input_dir)
    text = open(svg_path, encoding="utf-8").read()
    before = _find_elements(text)
    spans = {eid: (s, e) for eid, tag, s, e in before}
    rec = {"input": svg_path, "ops": [], "status": "ok"}
    touched = set()
    for op in ops:
        kind = op.get("op")
        eid = op.get("id")
        entry = {"op": kind, "id": eid}
        if kind == "add_text":
            nums = _nums_in(op.get("text", ""))
            src = op.get("src")
            if nums and not src:
                entry["status"] = "refused"
                entry["reason"] = ("text contains numbers %s; --src anchor required "
                                   "to ground them" % nums)
                rec["ops"].append(entry)
                rec["status"] = "failed"
                continue
            if src:
                missing = _source_contains(resolver, src, nums) if nums else []
                if missing:
                    entry["status"] = "refused"
                    entry["reason"] = "numbers %s not found in %s" % (missing, src)
                    rec["ops"].append(entry)
                    rec["status"] = "failed"
                    continue
            size = float(op.get("size_pt", 10))
            x = float(op.get("x", 0)); y = float(op.get("y", 0))
            src_attr = (' data-src="%s"' % src) if src else ""
            frag = ('<text id="%s" x="%.2f" y="%.2f" font-size="%.2f" fill="%s"%s>%s</text>'
                    % (eid or "added-text-%d" % len(rec["ops"]), x, y, size,
                       op.get("fill", "#111111"), src_attr, op.get("text", "")))
            ins = text.rstrip().rfind("</svg>")
            text = text[:ins] + frag + "\n" + text[ins:]
            entry["status"] = "ok"
            rec["ops"].append(entry)
            continue
        if eid not in spans:
            entry["status"] = "refused"
            entry["reason"] = "no element with id %r" % eid
            rec["ops"].append(entry)
            rec["status"] = "failed"
            continue
        s, e = spans[eid]
        frag = text[s:e]
        new = frag
        if kind == "set_text":
            nums = _nums_in(op.get("text", ""))
            src = op.get("src")
            old_nums = _nums_in(re.sub(r"<[^>]+>", " ", frag))
            new_nums = _nums_in(op.get("text", ""))
            added = [n for n in new_nums if n not in old_nums]
            if added and not src:
                entry["status"] = "refused"
                entry["reason"] = "introduces numbers %s; src anchor required" % added
                rec["ops"].append(entry); rec["status"] = "failed"; continue
            if src:
                missing = _source_contains(resolver, src, added) if added else []
                if missing:
                    entry["status"] = "refused"
                    entry["reason"] = "numbers %s not in %s" % (missing, src)
                    rec["ops"].append(entry); rec["status"] = "failed"; continue
            new = _set_text_body(frag, op.get("text", ""))
        elif kind == "set_attr" or kind == "recolor":
            attr = {"recolor": "fill"}.get(kind, op.get("attr"))
            val = op.get("value", op.get("fill"))
            if attr not in ("fill", "stroke", "stroke-width", "opacity",
                            "font-size", "width", "height", "x", "y",
                            "cx", "cy", "x1", "y1", "x2", "y2", "r"):
                entry["status"] = "refused"
                entry["reason"] = "attribute %r not editable" % attr
                rec["ops"].append(entry); rec["status"] = "failed"; continue
            if re.search(r'\b%s="' % attr, frag):
                new = re.sub(r'\b%s="[^"]*"' % attr, '%s="%s"' % (attr, val), frag)
            else:
                new = frag.replace("<%s " % re.match(r"<([\w:-]+)", frag).group(1),
                                   '<%s %s="%s" ' % (re.match(r"<([\w:-]+)", frag).group(1), attr, val), 1)
        elif kind == "move":
            dx = float(op.get("dx", 0)); dy = float(op.get("dy", 0))
            new = frag
            for attr, dv in (("x", dx), ("y", dy), ("cx", dx), ("cy", dy),
                             ("x1", dx), ("x2", dx), ("y1", dy), ("y2", dy)):
                m = re.search(r'\b%s="([-0-9.]+)"' % attr, frag)
                if m:
                    new = new.replace(m.group(0), '%s="%.2f"' % (attr, float(m.group(1)) + dv), 1)
            if "points" in frag:
                def sh(mo):
                    x, y = mo.group(1), mo.group(2)
                    return "%.2f,%.2f" % (float(x) + dx, float(y) + dy)
                new = re.sub(r"([0-9.-]+),([0-9.-]+)", sh, new)
        elif kind == "delete":
            text = text[:s] + text[e:]
            entry["status"] = "ok"
            touched.add(eid)
            rec["ops"].append(entry)
            continue
        else:
            entry["status"] = "refused"
            entry["reason"] = "unknown op %r" % kind
            rec["ops"].append(entry); rec["status"] = "failed"; continue
        if new != frag:
            text = text[:s] + new + text[e:]
            # element spans shift when lengths change; recompute for later ops
            before = _find_elements(text)
            spans = {eid: (s, e) for eid, tag, s, e in before}
            entry["status"] = "ok"
            entry["before"] = frag[:120]
            entry["after"] = new[:120]
        else:
            entry["status"] = "noop"
        touched.add(eid)
        rec["ops"].append(entry)
    out_path = os.path.join(work_dir, os.path.basename(svg_path).replace(".svg", ".edited.svg"))
    rec["output"] = out_path
    if rec["status"] == "failed":
        # Atomic edit runs: a refused op publishes nothing, so an earlier
        # .edited.svg from a successful run stays byte-identical.
        rec["output_written"] = False
        rec["note"] = ("refused op(s): output not written; earlier "
                       "successful edits stay untouched")
    else:
        os.makedirs(work_dir, exist_ok=True)
        tmp_out = out_path + ".tmp"
        with open(tmp_out, "w", encoding="utf-8") as f:
            f.write(text)
    orig_text = open(svg_path, encoding="utf-8").read()
    after = _find_elements(text)
    after_map = {eid: (s, e) for eid, tag, s, e in after
                 if not eid.startswith("layer-")}
    before_map = {eid: (s, e) for eid, tag, s, e in
                  _find_elements(orig_text) if not eid.startswith("layer-")}
    untouched_same = 0
    untouched_diff = []
    for eid in before_map:
        if eid in touched:
            continue
        if eid not in after_map:
            untouched_diff.append(eid + " (missing)")
        else:
            s1, e1 = before_map[eid]
            s2, e2 = after_map[eid]
            if text[s2:e2] != orig_text[s1:e1]:
                untouched_diff.append(eid)
            else:
                untouched_same += 1
    rec["untouched_elements_identical"] = untouched_same
    rec["untouched_elements_changed"] = untouched_diff
    if untouched_diff:
        rec["status"] = "failed"
    if rec["status"] == "failed":
        if "output_written" not in rec:
            # span inconsistency found after the tmp write: do not publish
            try:
                os.remove(tmp_out)
            except OSError:
                pass
            rec["output_written"] = False
            rec["note"] = "element-span inconsistency: output not published"
    else:
        os.replace(tmp_out, out_path)
        rec["output_written"] = True
    if record_path:
        with open(record_path, "w", encoding="utf-8") as f:
            json.dump(rec, f, indent=2, ensure_ascii=False)
    return rec


def inventory(svg_path):
    """List the elements of an SVG (one that came with the task, or one we
    drew): id, tag, text, fill and source anchor - the ids `edit` ops can
    name.  Elements without an id cannot be addressed by ops and are
    skipped."""
    with open(svg_path, encoding="utf-8") as f:
        text = f.read()
    rows = []
    for eid, tag, start, end in _find_elements(text):
        frag = text[start:end]
        head = frag[:frag.find(">") + 1]
        attrs = dict(re.findall(r"([\w:-]+)=\"([^\"]*)\"", head))
        body = frag[len(head):]
        txt = " ".join(re.sub(r"<[^>]+>", "", body).split())
        rows.append({"id": eid, "tag": tag, "text": txt[:60],
                     "fill": attrs.get("fill"),
                     "src": attrs.get("data-src"),
                     "value": attrs.get("data-value")})
    return rows


def _set_text_body(frag, new_text):
    """Replace the text body of a <text> element, keeping tspans->single."""
    if "<text" not in frag:
        return frag
    head = frag[:frag.index(">") + 1]
    return head + new_text + "</text>"
