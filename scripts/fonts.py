"""Font discovery and text measurement for sciplot.

Finds Latin and CJK font files on the system (fc-list, then well-known
directories) and measures text with PIL so layout and fit checks use real
glyph metrics. CJK candidates are checked for actual glyph coverage with
fontTools before being accepted, so Latin-only lookalikes are never picked
as a Chinese font. Everything degrades gracefully: if no TTF is found we
fall back to PIL's default bitmap font, estimated CJK metrics keep layout
working, and the SVG carries a cross-platform CJK font stack so viewers can
fall back per glyph. The limitation is recorded, never hidden.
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
        "NotoSansCJKsc-Regular.ttf", "NotoSansCJKsc-Medium.otf",
        "NotoSansCJKsc-Bold.otf", "NotoSansSC-Regular.otf",
        "NotoSerifCJKsc-Regular.otf", "SourceHanSansCN-Regular.otf",
        "SourceHanSansSC-Regular.otf", "wqy-microhei.ttc", "wqy-microhei.ttf",
        "wqy-zenhei.ttc", "msyh.ttc", "msyh.ttf", "msyhl.ttc",
        "simhei.ttf", "SimSun.ttc", "simsun.ttc", "STHeiti Medium.ttc",
        "PingFang.ttc", "Hiragino Sans GB.ttc", "Arial Unicode.ttf",
        "DroidSansFallback.ttf", "DroidSansFallbackFull.ttf",
        "UMing.ttc", "ukai.ttc",
    ],
}

# CJK-exclusive filename stems for fuzzy discovery, lowercased. Deliberately
# narrow: a generic stem such as "noto" would match Latin-only NotoSans
# files, so bare "noto" never counts as a CJK candidate.
_CJK_STEMS = (
    "notosanscjk", "notoserifcjk", "notosanssc", "notoserifsc",
    "sourcehan", "wqy", "msyh", "simhei", "simsun", "pingfang",
    "hiragino", "droidsansfallback", "arialunicode", "stheiti",
    "uming", "ukai",
)

# Probe codepoints for the glyph-coverage check: 中 表 字.
_CJK_PROBES = (0x4E2D, 0x8868, 0x5B57)

# Cross-platform CJK families, always present in the SVG font stack so
# browsers and viewers fall back per glyph on any machine.
_CROSS_PLATFORM_CJK = (
    "Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Micro Hei",
    "PingFang SC", "Microsoft YaHei", "SimHei", "Droid Sans Fallback",
)

# Pretty family names for well-known CJK files, used when the name table
# cannot be read (fontTools missing or the file unreadable).
_CJK_PRETTY = {
    "wqy-microhei.ttc": "WenQuanYi Micro Hei",
    "wqy-microhei.ttf": "WenQuanYi Micro Hei",
    "wqy-zenhei.ttc": "WenQuanYi Zen Hei",
    "msyh.ttc": "Microsoft YaHei",
    "msyh.ttf": "Microsoft YaHei",
    "msyhl.ttc": "Microsoft YaHei Light",
    "simhei.ttf": "SimHei",
    "simsun.ttc": "SimSun",
    "simsun.ttf": "SimSun",
    "pingfang.ttc": "PingFang SC",
    "hiragino sans gb.ttc": "Hiragino Sans GB",
    "arial unicode.ttf": "Arial Unicode MS",
    "uming.ttc": "UMing",
    "ukai.ttc": "UKai",
}

_SEARCH_DIRS = [
    "/usr/share/fonts", "/usr/local/share/fonts", "/opt/fonts",
    "/root/.fonts", "/root/.local/share/fonts",
    "/usr/lib/node_modules",  # some containers bundle fonts in npm packages
]

_cache: dict = {}
_cjk_cov_cache: dict = {}


def _fc_parse(stdout: str) -> list:
    """Parse fc-list output lines into [(family, style, path)]."""
    rows = []
    for line in stdout.splitlines():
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


def _fc_list() -> list:
    """Return [(family, style, path)] from fc-list if available."""
    try:
        out = subprocess.run(
            ["fc-list", ":", "file", "family", "style"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode != 0:
            return []
        return _fc_parse(out.stdout)
    except Exception:
        return []


def _fc_list_cjk() -> list:
    """Return [(family, style, path)] for fonts fontconfig reports as
    covering Chinese, if fc-list is available."""
    try:
        out = subprocess.run(
            ["fc-list", ":lang=zh", "file", "family", "style"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode != 0:
            return []
        return _fc_parse(out.stdout)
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


def _cjk_coverage(path):
    """True when the font file provably carries common CJK glyphs, False
    when it provably lacks them, None when this cannot be determined
    (fontTools missing or the file unreadable)."""
    if path in _cjk_cov_cache:
        return _cjk_cov_cache[path]
    cov = None
    try:
        from fontTools.ttLib import TTFont
        kw = {"lazy": True}
        if os.path.basename(path).lower().endswith((".ttc", ".otc")):
            kw["fontNumber"] = 0
        tt = TTFont(path, **kw)
        try:
            cmap = tt.getBestCmap() or {}
            cov = any(ch in cmap for ch in _CJK_PROBES)
        finally:
            try:
                tt.close()
            except Exception:
                pass
    except Exception:
        cov = None
    _cjk_cov_cache[path] = cov
    return cov


def cjk_family_name(path) -> str:
    """Human-readable family name of a CJK font file (name table when
    readable, pretty filename map otherwise)."""
    try:
        from fontTools.ttLib import TTFont
        kw = {"lazy": True}
        if os.path.basename(path).lower().endswith((".ttc", ".otc")):
            kw["fontNumber"] = 0
        tt = TTFont(path, **kw)
        try:
            nt = tt.get("name")
            if nt is not None:
                for nid in (16, 1):
                    try:
                        v = nt.getDebugName(nid)
                    except Exception:
                        v = None
                    if v:
                        return v
        finally:
            try:
                tt.close()
            except Exception:
                pass
    except Exception:
        pass
    lb = os.path.basename(path).lower()
    if lb in _CJK_PRETTY:
        return _CJK_PRETTY[lb]
    if lb.startswith("droidsansfallback"):
        return "Droid Sans Fallback"
    stem = os.path.splitext(os.path.basename(path))[0]
    return stem.replace("-", " ").replace("_", " ")


def discover(force: bool = False) -> dict:
    """Return {'regular': path|None, 'bold':..., 'italic':..., 'cjk':...,
    'cjk_validated': True|False|None, 'source':...}.

    CJK preference order: fc-list :lang=zh rows, exact candidate filenames
    on disk, CJK-exclusive fuzzy stems, then the legacy generic fc-list
    heuristic. Every candidate is checked for glyph coverage first; a font
    proven to lack CJK glyphs is skipped. Latin selection is unchanged."""
    if _cache and not force:
        return _cache["fonts"]
    fonts = {k: None for k in _CANDIDATES}
    fonts["source"] = "none"
    fonts["cjk_validated"] = None
    rows = _fc_list()
    zh_rows = _fc_list_cjk()
    if rows or zh_rows:
        fonts["source"] = "fc-list"
    # Latin keys from fc-list (rules unchanged; the cjk key has its own
    # coverage-checked chain below).
    if rows:
        for fam, style, path in rows:
            fl = (fam + " " + style).lower()
            for key, cands in _CANDIDATES.items():
                if key == "cjk" or fonts[key]:
                    continue
                want = key if key != "bolditalic" else "bolditalic"
                if want in fl and ("sans" in fl or "arial" in fl or "helvetica" in fl or "verdana" in fl or "tahoma" in fl or "dejavu" in fl or "liberation" in fl or "noto" in fl):
                    fonts[key] = path
    disk = _walk_dirs()
    by_base = {}
    for _f, _s, p in disk:
        by_base.setdefault(os.path.basename(p).lower(), p)

    def take_cjk(path):
        cov = _cjk_coverage(path)
        if cov is False:
            return False
        fonts["cjk"] = path
        fonts["cjk_validated"] = cov
        return True

    # CJK 1: fontconfig's own Chinese coverage.
    for fam, style, path in zh_rows:
        if fonts["cjk"]:
            break
        take_cjk(path)
    # CJK 2: exact candidate filenames on disk.
    if not fonts["cjk"]:
        for c in _CANDIDATES["cjk"]:
            p = by_base.get(c.lower())
            if p and take_cjk(p):
                break
    # CJK 3: CJK-exclusive fuzzy stems, deterministic order.
    if not fonts["cjk"]:
        for base in sorted(by_base):
            if any(stem in base for stem in _CJK_STEMS):
                if take_cjk(by_base[base]):
                    break
    # CJK 4: legacy generic fc-list heuristic, coverage-checked.
    if not fonts["cjk"] and rows:
        cands = _CANDIDATES["cjk"]
        for fam, style, path in rows:
            fl = (fam + " " + style).lower()
            base = os.path.basename(path).lower()
            if any(c.lower() in base for c in cands) or "cjk" in fl \
               or "noto sans sc" in fl or "wenquanyi" in fl or "hei" in fl \
               or "song" in fl or "ming" in fl:
                if take_cjk(path):
                    break
    # Latin keys: known filenames on disk, then the legacy fuzzy match.
    if disk:
        if fonts["source"] == "none":
            fonts["source"] = "dirs"
        for key, cands in _CANDIDATES.items():
            if key == "cjk" or fonts[key]:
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
    if not rows and not disk and not zh_rows:
        fonts["source"] = "pil-default"
    _cache["fonts"] = fonts
    return fonts


def cjk_report() -> dict:
    """{'font', 'family', 'validated', 'source'} for the discovered CJK
    font (or Nones when the system has none)."""
    f = discover()
    p = f.get("cjk")
    return {"font": p,
            "family": cjk_family_name(p) if p else None,
            "validated": f.get("cjk_validated"),
            "source": f.get("source")}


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
    if contains_cjk(text) and not discover().get("cjk"):
        # No CJK font on this system: PIL cannot measure real CJK glyphs,
        # so estimate. CJK characters are full-width (1 em each); Latin
        # runs are measured with PIL when a Latin font is available.
        em = size_pt * PT

        def run_w(run, run_cjk):
            if not run:
                return 0.0
            if run_cjk:
                return len(run) * em
            lp = pick_for_text(run, weight, italic)
            if lp:
                try:
                    fnt = _pil_font(lp, max(int(round(size_pt * PT * ss)), 4))
                    if fnt is not None:
                        return fnt.getlength(run) / ss
                except Exception:
                    pass
            return len(run) * em * 0.55

        w = 0.0
        run = ""
        run_cjk = None
        for ch in text:
            c = bool(_CJK_RE.match(ch))
            if run and c != run_cjk:
                w += run_w(run, run_cjk)
                run = ""
            run_cjk = c
            run += ch
        w += run_w(run, run_cjk)
        return (w, em * 1.2, em * 0.9)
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
    """font-family attribute value with sensible fallbacks.

    The shipped SVG is opened in whatever viewer the reader uses, so the
    stack always carries the cross-platform CJK families: per-glyph fallback
    then renders Chinese labels even on machines with no CJK font at all."""
    f = discover()
    fams = []
    p = f.get("regular")
    if p:
        base = os.path.basename(p)
        stem = os.path.splitext(base)[0]
        pretty = {
            "DejaVuSans": "DejaVu Sans", "LiberationSans-Regular": "Liberation Sans",
            "Arial": "Arial", "arial": "Arial", "Helvetica": "Helvetica",
            "NotoSans-Regular": "Noto Sans", "FreeSans": "FreeSans",
        }.get(stem, stem.replace("-", " ").replace("_", " "))
        fams.append(pretty)
    if f.get("cjk"):
        fams.append(cjk_family_name(f["cjk"]))
    fams += list(_CROSS_PLATFORM_CJK)
    fams += ["Helvetica", "Arial", "sans-serif"]
    seen, out = set(), []
    for x in fams:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return ", ".join(("'" + x + "'") if (" " in x) else x for x in out)
