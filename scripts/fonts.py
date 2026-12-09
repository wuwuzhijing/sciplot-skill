"""Font discovery and text measurement for sciplot.

Finds Latin and CJK font files on the system (fc-list, then well-known
directories) and measures text with PIL so layout and fit checks use real
glyph metrics. Everything degrades gracefully: if no TTF is found we fall
back to PIL's default bitmap font and record the limitation.
"""
from __future__ import annotations

import os
import re
import subprocess

_CJK_RE = re.compile(
    "[\u2e80-\u9fff\u3000-\u303f\u3040-\u30ff\u3400-\u4dbf\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]"
)

# Filename candidates, most preferred first, per style.
_CANDIDATES = {
    "regular": [
        "DejaVuSans.ttf", "LiberationSans-Regular.ttf", "Arial.ttf",
        "arial.ttf", "Helvetica.ttf", "NotoSans-Regular.ttf",
        "FreeSans.ttf", "Verdana.ttf", "Tahoma.ttf",
    ],
    "bold": [
        "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "Arial Bold.ttf",
        "arialbd.ttf", "Arialbd.ttf", "NotoSans-Bold.ttf", "FreeSansBold.ttf",
        "Verdana Bold.ttf", "verdanab.ttf",
    ],
    "italic": [
        "DejaVuSans-Oblique.ttf", "LiberationSans-Italic.ttf", "Arial Italic.ttf",
        "ariali.ttf", "Ariali.ttf", "NotoSans-Italic.ttf", "FreeSansOblique.ttf",
    ],
    "bolditalic": [
        "DejaVuSans-BoldOblique.ttf", "LiberationSans-BoldItalic.ttf",
        "Arial Bold Italic.ttf", "arialbi.ttf", "NotoSans-BoldItalic.ttf",
    ],
    "cjk": [
        "NotoSansCJK-Regular.ttc", "NotoSansCJKsc-Regular.otf",
        "NotoSansCJKsc-Regular.ttf", "NotoSansSC-Regular.otf",
        "wqy-microhei.ttc", "wqy-zenhei.ttc", "msyh.ttc", "msyh.ttf",
        "simhei.ttf", "SimSun.ttc", "simsun.ttc", "STHeiti Medium.ttc",
        "PingFang.ttc", "SourceHanSansSC-Regular.otf", "DroidSansFallbackFull.ttf",
    ],
}

_SEARCH_DIRS = [
    "/usr/share/fonts", "/usr/local/share/fonts", "/opt/fonts",
    "/root/.fonts", "/root/.local/share/fonts",
    "/usr/lib/node_modules",  # some containers bundle fonts in npm packages
]

_cache: dict = {}


def _fc_list() -> list:
    """Return [(family, style, path)] from fc-list if available."""
    try:
        out = subprocess.run(
            ["fc-list", ":", "file", "family", "style"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode != 0:
            return []
        rows = []
        for line in out.stdout.splitlines():
            # format: /path/to/font: Family=DejaVu Sans,Style=Bold,...
            parts = line.split(":")
            if len(parts) < 2:
                continue
            path = parts[0].strip()
            fam = style = ""
            for kv in parts[1].split(","):
                if kv.startswith("family="):
                    fam = kv[7:].strip().strip('"')
                elif kv.startswith("style="):
                    style = kv[6:].strip().strip('"')
            if path and fam:
                rows.append((fam, style, path))
        return rows
    except Exception:
        return []


def _extra_dirs() -> list:
    dirs = list(_SEARCH_DIRS)
    try:
        import matplotlib
        p = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
        if os.path.isdir(p):
            dirs.append(p)
    except Exception:
        pass
    try:
        import plotly  # noqa: F401
    except Exception:
        pass
    return dirs


def _walk_dirs() -> list:
    rows = []
    for d in _extra_dirs():
        if not os.path.isdir(d):
            continue
        for root, _dirs, files in os.walk(d):
            for f in files:
                if f.lower().endswith((".ttf", ".otf", ".ttc", ".otc")):
                    rows.append(("", "", os.path.join(root, f)))
    return rows


def discover(force: bool = False) -> dict:
    """Return {'regular': path|None, 'bold':..., 'italic':..., 'cjk':..., 'source':...}."""
    if _cache and not force:
        return _cache["fonts"]
    fonts = {k: None for k in _CANDIDATES}
    fonts["source"] = "none"
    rows = _fc_list()
    if rows:
        fonts["source"] = "fc-list"
        for fam, style, path in rows:
            fl = (fam + " " + style).lower()
            for key, cands in _CANDIDATES.items():
                if fonts[key]:
                    continue
                base = os.path.basename(path).lower()
                if key == "cjk":
                    if any(c.lower() in base for c in cands) or "cjk" in fl or "noto sans sc" in fl \
                       or "wenquanyi" in fl or "hei" in fl or "song" in fl or "ming" in fl:
                        fonts[key] = path
                else:
                    want = key if key != "bolditalic" else "bolditalic"
                    if want in fl and ("sans" in fl or "arial" in fl or "helvetica" in fl or "verdana" in fl or "tahoma" in fl or "dejavu" in fl or "liberation" in fl or "noto" in fl):
                        fonts[key] = path
    # Second pass: known filenames on disk.
    disk = _walk_dirs()
    by_base = {}
    for _f, _s, p in disk:
        by_base.setdefault(os.path.basename(p).lower(), p)
    if disk:
        fonts["source"] = fonts["source"] if rows else "dirs"
        for key, cands in _CANDIDATES.items():
            if fonts[key]:
                continue
            for c in cands:
                p = by_base.get(c.lower())
                if p:
                    fonts[key] = p
                    break
            if not fonts[key]:
                # fuzzy: any file whose name contains the candidate stem
                for c in cands:
                    stem = os.path.splitext(c)[0].lower()
                    for base, p in by_base.items():
                        if base.startswith(stem[:8]):
                            fonts[key] = p
                            break
                    if fonts[key]:
                        break
    if not rows and not disk:
        fonts["source"] = "pil-default"
    _cache["fonts"] = fonts
    return fonts


def has_cjk_font() -> bool:
    return bool(discover().get("cjk"))


def contains_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


_PIL_FONT_CACHE: dict = {}


def _pil_font(path, size_px, index=0):
    from PIL import ImageFont
    key = (path, size_px, index)
    if key not in _PIL_FONT_CACHE:
        try:
            if path.lower().endswith((".ttc", ".otc")):
                _PIL_FONT_CACHE[key] = ImageFont.truetype(path, size_px, index=index)
            else:
                _PIL_FONT_CACHE[key] = ImageFont.truetype(path, size_px)
        except Exception:
            try:
                _PIL_FONT_CACHE[key] = ImageFont.load_default()
            except Exception:
                _PIL_FONT_CACHE[key] = None
    return _PIL_FONT_CACHE[key]


def pick_for_text(text: str, weight: str = "normal", italic: bool = False) -> str:
    """Choose a font path for a string: CJK font when the text needs it."""
    f = discover()
    if contains_cjk(text) and f.get("cjk"):
        return f["cjk"]
    if weight == "bold" and italic:
        return f.get("bolditalic") or f.get("bold") or f.get("regular") or ""
    if weight == "bold":
        return f.get("bold") or f.get("regular") or ""
    if italic:
        return f.get("italic") or f.get("regular") or ""
    return f.get("regular") or ""


PT = 96.0 / 72.0  # 1 pt in scene px (scene is 96 px/inch)


def measure(text: str, size_pt: float, weight: str = "normal", italic: bool = False,
            ss: int = 4) -> tuple:
    """Measure text; returns (width_px, height_px, ascent_px) in scene units."""
    text = text or ""
    path = pick_for_text(text, weight, italic)
    size_px = max(int(round(size_pt * PT * ss)), 4)
    if path:
        font = _pil_font(path, size_px)
    else:
        from PIL import ImageFont
        font = ImageFont.load_default()
    if font is None:
        return (len(text) * size_pt * PT * 0.6 / ss, size_pt * PT * 1.2 / ss, 0.0)
    try:
        bbox = font.getbbox(text, anchor="ls") if hasattr(font, "getbbox") else None
        w = font.getlength(text) / ss
        if bbox is not None:
            x0, y0, x1, y1 = bbox
            h = (y1 - y0) / ss
            ascent = (-y0) / ss if y0 < 0 else 0.0
            return (w, max(h, size_pt * PT * 0.7 / ss * ss) / 1.0 if False else max(h, 1.0), ascent)
        asc, desc = font.getmetrics()
        return (w, (asc + desc) / ss, asc / ss)
    except Exception:
        # crude fallback: 0.6 em per char
        w = len(text) * size_pt * PT * 0.6
        return (w, size_pt * PT * 1.2, size_pt * PT * 0.8)


def wrap_text(text: str, size_pt: float, max_w_px: float, weight: str = "normal",
              italic: bool = False, max_lines: int = 8) -> list:
    """Greedy word wrap; hard-breaks words wider than max_w_px (CJK safe).

    Returns a list of lines. Text needing more than max_lines lines is
    truncated with an ellipsis on the last line.
    """
    if not text:
        return [""]

    def hard_break(word):
        parts, cur = [], ""
        for ch in word:
            if cur and measure(cur + ch, size_pt, weight, italic)[0] > max_w_px:
                parts.append(cur)
                cur = ch
            else:
                cur += ch
        if cur:
            parts.append(cur)
        return parts or [""]

    lines = []
    for para in str(text).split("\n"):
        words = para.split()
        if not words:
            lines.append("")
            continue
        cur = ""
        for w in words:
            if measure(w, size_pt, weight, italic)[0] > max_w_px:
                if cur:
                    lines.append(cur)
                    cur = ""
                parts = hard_break(w)
                lines.extend(parts[:-1])
                cur = parts[-1]
                continue
            cand = (cur + " " + w) if cur else w
            if measure(cand, size_pt, weight, italic)[0] <= max_w_px:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines - 1] + ["..."]
    return lines


def svg_family() -> str:
    """font-family attribute value with sensible fallbacks."""
    f = discover()
    fams = []
    for key in ("regular",):
        p = f.get(key)
        if p:
            base = os.path.basename(p)
            stem = os.path.splitext(base)[0]
            pretty = {
                "DejaVuSans": "DejaVu Sans", "LiberationSans-Regular": "Liberation Sans",
                "Arial": "Arial", "arial": "Arial", "Helvetica": "Helvetica",
                "NotoSans-Regular": "Noto Sans", "FreeSans": "FreeSans",
            }.get(stem, stem.replace("-", " ").replace("_", " "))
            fams.append(pretty)
    fams += ["Helvetica", "Arial", "sans-serif"]
    if f.get("cjk"):
        cb = os.path.basename(f["cjk"]).lower()
        if "noto" in cb:
            fams.insert(-1, "Noto Sans CJK SC")
        elif "wqy" in cb:
            fams.insert(-1, "WenQuanYi Micro Hei")
        elif "msyh" in cb:
            fams.insert(-1, "Microsoft YaHei")
    seen, out = set(), []
    for x in fams:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return ", ".join(("'" + x + "'") if (" " in x) else x for x in out)
