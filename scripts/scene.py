"""Scene model + SVG writer for sciplot.

A Scene is an ordered set of layers holding simple vector elements. Every
element carries an `id`; marks additionally carry `src` (the source anchor
they were drawn from), `value` (the source value), and `series`. The same
scene is written to SVG (editable, layered), rendered to PNG (PIL) and to
vector PDF, so all three exports agree by construction.
"""
from __future__ import annotations

import xml.sax.saxutils as sx

import fonts

# Standard layer order for charts.
CHART_LAYERS = [
    "layer-bg", "layer-panels", "layer-grid", "layer-axes", "layer-marks",
    "layer-errorbars", "layer-significance", "layer-legend", "layer-labels",
    "layer-panel-letters", "layer-title",
]
# Extra layers for diagrams / edits, appended after the chart set when used.
EXTRA_LAYERS = ["layer-group-boxes", "layer-edges", "layer-nodes", "layer-annotations"]

PX_PER_MM = 96.0 / 25.4


def mm_to_px(mm: float) -> float:
    return mm * PX_PER_MM


def px_to_mm(px: float) -> float:
    return px / PX_PER_MM


class Scene:
    def __init__(self, width: float, height: float, bg: str = "#ffffff",
                 title: str = "", desc: str = "", lang: str = "en",
                 layers=None):
        self.width = float(width)
        self.height = float(height)
        self.bg = bg
        self.title = title
        self.desc = desc
        self.lang = lang
        names = list(layers) if layers else list(CHART_LAYERS)
        for l in EXTRA_LAYERS:
            if l not in names:
                names.append(l)
        self.layer_names = names
        self.layers = {n: [] for n in names}
        self._ids = set()

    def layer(self, name: str) -> list:
        if name not in self.layers:
            self.layers[name] = []
            self.layer_names.append(name)
        return self.layers[name]

    def add(self, layer: str, el: dict) -> dict:
        eid = el.get("id")
        if not eid:
            raise ValueError("element without id: %r" % (el.get("kind"),))
        if eid in self._ids:
            raise ValueError("duplicate element id: %s" % eid)
        self._ids.add(eid)
        el["layer"] = layer
        self.layer(layer).append(el)
        return el

    def walk(self):
        for name in self.layer_names:
            for el in self.layers.get(name, []):
                yield name, el

    def to_svg(self, width_mm: float | None = None) -> str:
        w_mm = width_mm if width_mm else px_to_mm(self.width)
        h_mm = w_mm * self.height / self.width
        fam = fonts.svg_family()
        out = []
        out.append(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %.2f %.2f" '
            'width="%.2fmm" height="%.2fmm" font-family="%s">'
            % (self.width, self.height, w_mm, h_mm, sx.escape(fam, {'"': "&quot;"}))
        )
        if self.title or self.desc:
            out.append("<title>%s</title>" % sx.escape(self.title or ""))
            if self.desc:
                out.append("<desc>%s</desc>" % sx.escape(self.desc))
        if self.bg:
            out.append('<rect id="bg" x="0" y="0" width="%.2f" height="%.2f" fill="%s"/>'
                       % (self.width, self.height, self.bg))
        for lname in self.layer_names:
            if lname == "layer-bg":
                continue  # background drawn as the root rect
            els = self.layers.get(lname) or []
            if not els:
                continue
            out.append('<g id="%s">' % lname)
            for el in els:
                out.append(_svg_el(el, 1, fam))
            out.append("</g>")
        out.append("</svg>")
        return "\n".join(out) + "\n"


def _attrs(el: dict) -> dict:
    a = {}
    for k in ("fill", "stroke", "stroke-width", "stroke-dasharray", "opacity",
              "stroke-linecap", "stroke-linejoin"):
        if el.get(k) is not None:
            a[k] = el[k]
    return a


def _data_attrs(el: dict) -> str:
    s = ""
    if el.get("src"):
        s += ' data-src="%s"' % sx.escape(str(el["src"]), {'"': "&quot;"})
    if el.get("value") is not None:
        s += ' data-value="%s"' % sx.escape(str(el["value"]))
    if el.get("series"):
        s += ' data-series="%s"' % sx.escape(str(el["series"]))
    if el.get("role"):
        s += ' data-role="%s"' % sx.escape(str(el["role"]))
    if el.get("computed"):
        s += ' data-computed="true"'
    for k, v in (el.get("data") or {}).items():
        s += ' data-%s="%s"' % (sx.escape(str(k)), sx.escape(str(v), {'"': "&quot;"}))
    return s


def _svg_el(el: dict, indent: int, fam: str) -> str:
    pad = "  " * indent
    k = el["kind"]
    a = _attrs(el)
    astr = "".join(' %s="%s"' % (kk, vv) for kk, vv in a.items())
    da = _data_attrs(el)
    eid = ' id="%s"' % sx.escape(el["id"], {'"': "&quot;"})
    if k == "rect":
        rx = ' rx="%s"' % el["rx"] if el.get("rx") else ""
        return '%s<rect%s%s%s x="%.2f" y="%.2f" width="%.2f" height="%.2f"%s/>' % (
            pad, eid, astr, da, el["x"], el["y"], el["w"], el["h"], rx)
    if k == "line":
        return '%s<line%s%s x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f"/>' % (
            pad, eid, astr + da, el["x1"], el["y1"], el["x2"], el["y2"])
    if k == "polyline":
        pts = " ".join("%.2f,%.2f" % (x, y) for x, y in el["pts"])
        return '%s<polyline%s%s points="%s"/>' % (pad, eid, astr + da, pts)
    if k == "polygon":
        pts = " ".join("%.2f,%.2f" % (x, y) for x, y in el["pts"])
        return '%s<polygon%s%s points="%s"/>' % (pad, eid, astr + da, pts)
    if k == "circle":
        return '%s<circle%s%s cx="%.2f" cy="%.2f" r="%.2f"/>' % (
            pad, eid, astr + da, el["cx"], el["cy"], el["r"])
    if k == "text":
        size_px = el["size_pt"] * fonts.PT
        weight = ' font-weight="bold"' if el.get("weight") == "bold" else ""
        style = ' font-style="italic"' if el.get("italic") else ""
        anchor = ' text-anchor="%s"' % el.get("anchor", "start")
        rot = el.get("rotate")
        transform = ""
        if rot:
            transform = ' transform="rotate(%s %.2f %.2f)"' % (rot, el["x"], el["y"])
        if "fill=" not in astr:
            astr += ' fill="%s"' % sx.escape(el.get("fill", "#111111"))
        common = '%s%s%s%s%s%s font-size="%.2f"' % (
            eid, astr, da, weight, style, transform, size_px)
        lines = el.get("lines") or [el.get("s", "")]
        lh = el.get("lh", 1.25) * size_px
        if len(lines) == 1:
            return '%s<text%s x="%.2f" y="%.2f"%s>%s</text>' % (
                pad, common, el["x"], el["y"], anchor, sx.escape(lines[0]))
        tspans = []
        for i, ln in enumerate(lines):
            dy = '0' if i == 0 else ('%.2f' % (lh * i))
            tspans.append('<tspan x="%.2f" y="%.2f">%s</tspan>' % (
                el["x"], el["y"] + lh * i, sx.escape(ln)))
        return '%s<text%s x="%.2f" y="%.2f"%s>%s</text>' % (
            pad, common, el["x"], el["y"], anchor, "".join(tspans))
    if k == "path":
        return '%s<path%s%s d="%s"/>' % (pad, eid, astr + da, el["d"])
    if k == "group":
        inner = "".join(_svg_el(c, indent + 1, fam) for c in el.get("kids", []))
        return '%s<g%s%s%s>%s</g>' % (pad, eid, astr, da, inner)
    raise ValueError("unknown element kind: %s" % k)


# ---------------------------------------------------------------- geometry

def text_bbox(el: dict) -> tuple:
    """(x0, y0, x1, y1) of a text element in scene px."""
    lines = el.get("lines") or [el.get("s", "")]
    size = el.get("size_pt", 12)
    weight = el.get("weight", "normal")
    italic = el.get("italic", False)
    ws = [fonts.measure(ln, size, weight, italic)[0] for ln in lines]
    w = max(ws) if ws else 0.0
    lh = el.get("lh", 1.25) * size * fonts.PT
    h = lh * max(len(lines) - 1, 0) + size * fonts.PT * 1.15
    anchor = el.get("anchor", "start")
    x = el["x"]
    if anchor == "middle":
        x0 = x - w / 2
    elif anchor == "end":
        x0 = x - w
    else:
        x0 = x
    y0 = el["y"] - size * fonts.PT * 0.9
    box = (x0, y0, x0 + w, y0 + h)
    rot = el.get("rotate")
    if rot:
        import math
        a = math.radians(float(rot))
        cx, cy = el["x"], el["y"]
        pts = []
        for (px, py) in ((box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])):
            dx, dy = px - cx, py - cy
            pts.append((cx + dx * math.cos(a) - dy * math.sin(a),
                        cy + dx * math.sin(a) + dy * math.cos(a)))
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))
    return box


def el_bbox(el: dict) -> tuple | None:
    k = el.get("kind")
    if k == "rect":
        return (el["x"], el["y"], el["x"] + el["w"], el["y"] + el["h"])
    if k == "line":
        return (min(el["x1"], el["x2"]), min(el["y1"], el["y2"]),
                max(el["x1"], el["x2"]), max(el["y1"], el["y2"]))
    if k in ("polyline", "polygon"):
        xs = [p[0] for p in el["pts"]]
        ys = [p[1] for p in el["pts"]]
        return (min(xs), min(ys), max(xs), max(ys))
    if k == "circle":
        return (el["cx"] - el["r"], el["cy"] - el["r"],
                el["cx"] + el["r"], el["cy"] + el["r"])
    if k == "text":
        return text_bbox(el)
    return None


def inter_area(a: tuple, b: tuple) -> float:
    dx = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    dy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return dx * dy


def hex_rgb(h: str, default=(0, 0, 0)):
    h = (h or "").strip()
    if h.startswith("#"):
        h = h[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) == 6:
            try:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
            except ValueError:
                return default
    if h in ("black",):
        return (0, 0, 0)
    if h in ("white",):
        return (255, 255, 255)
    if h in ("red",):
        return (200, 30, 30)
    if h in ("none", "transparent"):
        return default
    return default


def lum(rgb) -> float:
    def ch(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(c1, c2) -> float:
    l1, l2 = lum(hex_rgb(c1)), lum(hex_rgb(c2))
    if l1 < l2:
        l1, l2 = l2, l1
    return (l1 + 0.05) / (l2 + 0.05)
