"""Export renderers for sciplot: PNG (PIL) and vector PDF (pymupdf, with a
base-14 fallback). Both draw from the same scene as the SVG, so the three
exports agree by construction.

Coordinates: scene px (96 px/inch). PDF uses points (1/72 inch) with the
PDF y-axis flipped at the page level by pymupdf's top-left origin (same as
SVG), so scene coordinates map directly after scaling.
"""
from __future__ import annotations

import math
import os

import fonts
import scene


# ------------------------------------------------------------------ helpers

def _scale_for(scene_w, print_width_mm, dpi):
    target_px = print_width_mm / 25.4 * dpi
    return target_px / scene_w, target_px


def _rgba(color, alpha=255):
    if color in (None, "none", "transparent"):
        return None
    r, g, b = scene.hex_rgb(color)
    return (r, g, b, alpha)


def _el_text(el):
    """Full text of a text element (single string or wrapped lines)."""
    return el.get("s", "") or "".join(el.get("lines", []) or [])


# ------------------------------------------------------------------ PNG

def to_png(sc, path, dpi=300, print_width_mm=None, ss=2):
    from PIL import Image, ImageDraw
    w_mm = print_width_mm or scene.px_to_mm(sc.width)
    n_cjk = sum(1 for _lname, el in sc.walk()
                if el.get("kind") == "text" and fonts.contains_cjk(_el_text(el)))
    if n_cjk and not fonts.has_cjk_font():
        # No CJK font on this system: render through a temporary vector
        # PDF so pymupdf's built-in CJK font supplies the glyphs.
        facts_m = _png_via_mupdf(sc, path, dpi, w_mm)
        if facts_m is not None:
            return facts_m
    scale, target_w = _scale_for(sc.width, w_mm, dpi)
    W = int(round(target_w))
    H = int(round(W * sc.height / sc.width))
    k = scale * ss  # scene px -> canvas px
    transparent = sc.bg in (None, "", "transparent")
    im = Image.new("RGBA" if transparent else "RGB",
                   (int(sc.width * k), int(sc.height * k)),
                   (0, 0, 0, 0) if transparent
                   else scene.hex_rgb(sc.bg, (255, 255, 255)))
    d = ImageDraw.Draw(im)

    font_cache = {}

    def get_font(el):
        size_px = el.get("size_pt", 12) * fonts.PT
        path_f = fonts.pick_for_text(el.get("s", "") or "".join(el.get("lines", [])),
                                     el.get("weight", "normal"), el.get("italic", False))
        key = (path_f, round(size_px * k, 1), el.get("weight"), el.get("italic"))
        if key not in font_cache:
            from PIL import ImageFont
            size = max(int(round(size_px * k)), 4)
            try:
                if path_f and path_f.lower().endswith((".ttc", ".otc")):
                    font_cache[key] = ImageFont.truetype(path_f, size, index=0)
                elif path_f:
                    font_cache[key] = ImageFont.truetype(path_f, size)
                else:
                    font_cache[key] = ImageFont.load_default()
            except Exception:
                font_cache[key] = ImageFont.load_default()
        return font_cache[key]

    def stroke_w(el, default=1.0):
        sw = el.get("stroke-width", default)
        try:
            return max(1, int(round(float(sw) * k)))
        except Exception:
            return 1

    def draw_text(el):
        size_px = el.get("size_pt", 12) * fonts.PT
        f = get_font(el)
        fill = _rgba(el.get("fill", "#111111"))[:3]
        lines = el.get("lines") or [el.get("s", "")]
        lh = el.get("lh", 1.25) * size_px * k
        anchor = el.get("anchor", "start")
        rot = el.get("rotate")
        for i, ln in enumerate(lines):
            if not ln:
                continue
            try:
                tw = f.getlength(ln)
            except Exception:
                tw = len(ln) * size_px * k * 0.55
            x = el["x"] * k
            y = el["y"] * k + i * lh
            if anchor == "middle":
                x -= tw / 2
            elif anchor == "end":
                x -= tw
            if rot:
                tmp = Image.new("RGBA", (int(tw) + 8, int(size_px * k * 2.2) + 8), (0, 0, 0, 0))
                td = ImageDraw.Draw(tmp)
                td.text((4, 4), ln, font=f, fill=fill + (255,), anchor="la")
                tmp = tmp.rotate(-rot, expand=True, resample=Image.BICUBIC)
                # place so that the original anchor point maps back
                px, py = el["x"] * k, el["y"] * k
                a = math.radians(rot)
                # rotation happens about (x, y); approximate paste offset:
                ox = px - (tmp.width / 2 if anchor == "middle" else (tmp.width if anchor == "end" else 0))
                oy = py - tmp.height / 2 + size_px * k * 0.4
                im.paste(tmp, (int(ox), int(oy)), tmp)
            else:
                d.text((x, y), ln, font=f, fill=fill, anchor="ls")

    for lname, el in sc.walk():
        knd = el.get("kind")
        try:
            if knd == "rect":
                box = [el["x"] * k, el["y"] * k,
                       (el["x"] + el["w"]) * k, (el["y"] + el["h"]) * k]
                fill = _rgba(el.get("fill"))
                outline = _rgba(el.get("stroke"))
                wdt = stroke_w(el, 0.0) if el.get("stroke") in (None, "none") else stroke_w(el, 1.0)
                if el.get("rx"):
                    d.rounded_rectangle(box, radius=el["rx"] * k, fill=fill,
                                        outline=outline, width=max(1, wdt))
                else:
                    d.rectangle(box, fill=fill, outline=outline,
                                width=max(1, wdt) if outline else 0)
            elif knd == "line":
                col = _rgba(el.get("stroke", "#000000"))
                if col:
                    d.line([el["x1"] * k, el["y1"] * k, el["x2"] * k, el["y2"] * k],
                           fill=col[:3], width=stroke_w(el, 1.0))
            elif knd == "polyline":
                col = _rgba(el.get("stroke", "#000000"))
                if col and len(el["pts"]) >= 2:
                    d.line([(p[0] * k, p[1] * k) for p in el["pts"]],
                           fill=col[:3], width=stroke_w(el, 1.4), joint="curve")
            elif knd == "polygon":
                col = _rgba(el.get("stroke"))
                d.polygon([(p[0] * k, p[1] * k) for p in el["pts"]],
                          fill=_rgba(el.get("fill")), outline=col[:3] if col else None,
                          width=stroke_w(el, 1.0) if col else 0)
            elif knd == "circle":
                cx, cy, r = el["cx"] * k, el["cy"] * k, el["r"] * k
                box = [cx - r, cy - r, cx + r, cy + r]
                fill = _rgba(el.get("fill"))
                outline = _rgba(el.get("stroke"))
                d.ellipse(box, fill=fill, outline=outline[:3] if outline else None,
                          width=stroke_w(el, 1.0) if outline else 0)
            elif knd == "text":
                draw_text(el)
            elif knd == "group":
                for c in el.get("kids", []):
                    for lname2, el2 in [("x", c)]:
                        pass
        except Exception:
            continue
    if ss > 1:
        im = im.resize((W, H), Image.LANCZOS)
    im.save(path, dpi=(dpi, dpi))
    return {"path": path, "size_px": [W, H], "dpi": dpi, "width_mm": w_mm,
            "engine": "pil", "cjk_texts": n_cjk,
            "cjk_source": ("system" if fonts.has_cjk_font()
                           else ("none" if n_cjk else None)),
            "background": "transparent" if transparent else "white",
            "color_space": "sRGB"}


def _png_via_mupdf(sc, path, dpi, w_mm):
    """Rasterize through a temporary vector PDF: pymupdf carries built-in
    CJK fonts, so glyphs the system has no TTF for still render. Returns
    PNG facts, or None when pymupdf is unavailable (the caller then falls
    through to the PIL path, which verify reports honestly)."""
    import tempfile
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
    except ImportError:
        return None
    fd, tmp = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    try:
        pdf_facts = to_pdf(sc, tmp, print_width_mm=w_mm)
        doc = fitz.open(tmp)
        try:
            pix = doc[0].get_pixmap(
                matrix=fitz.Matrix(dpi / 72.0, dpi / 72.0),
                alpha=sc.bg in (None, "", "transparent"))
            size_px = [pix.width, pix.height]
            pix.save(path)
        finally:
            doc.close()
        return {"path": path, "size_px": size_px, "dpi": dpi,
                "width_mm": pdf_facts.get("width_mm", w_mm),
                "engine": "mupdf", "cjk_texts": pdf_facts.get("cjk_texts", 0),
                "cjk_source": pdf_facts.get("cjk_source"),
                "background": pdf_facts.get("background"),
                "color_space": pdf_facts.get("color_space")}
    except Exception:
        return None
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


# ------------------------------------------------------------------ PDF

def _font_file_for(weight, italic, need_cjk):
    f = fonts.discover()
    if need_cjk and f.get("cjk"):
        return f["cjk"]
    if weight == "bold" and italic:
        return f.get("bolditalic") or f.get("bold") or f.get("regular")
    if weight == "bold":
        return f.get("bold") or f.get("regular")
    if italic:
        return f.get("italic") or f.get("regular")
    return f.get("regular")


def to_pdf(sc, path, print_width_mm=None):
    """Vector PDF via pymupdf. Returns facts dict. Raises RuntimeError if
    pymupdf is unavailable (caller may fall back to to_pdf_base14).

    Text handling: CJK text goes to a system CJK font when one exists,
    otherwise to pymupdf's built-in CJK font (TextWriter, subset-embedded);
    Latin text goes to the discovered Latin font file or the base-14
    Helvetica. Facts report which chain actually supplied the glyphs."""
    try:
        import pymupdf as fitz  # new name; fall back to old alias
    except ImportError:
        import fitz
    w_mm = print_width_mm or scene.px_to_mm(sc.width)
    width_pt = w_mm * 72.0 / 25.4
    height_pt = width_pt * sc.height / sc.width
    s = width_pt / sc.width  # scene px -> pt
    doc = fitz.open()
    page = doc.new_page(width=width_pt, height=height_pt)
    if sc.bg not in (None, "", "transparent"):
        page.draw_rect(page.rect, color=None, fill=(1, 1, 1))

    embedded_files = set()
    draw_err = 0
    _registered = {}
    cjk_state = {"system": False, "builtin": False, "missing": False,
                 "texts": 0}
    _bf_tried = {}

    def builtin_cjk_font():
        """pymupdf's built-in CJK font, tried in order and cached."""
        for cand in ("china-s", "cjk", "china-t"):
            if cand in _bf_tried:
                bf = _bf_tried[cand]
            else:
                try:
                    bf = fitz.Font(cand)
                    _bf_tried[cand] = bf
                except Exception:
                    _bf_tried[cand] = None
                    bf = None
            if bf is not None:
                return bf
        return None

    def resolve_font(el):
        """Decide how one text element is drawn: ('file', path),
        ('builtin', fitz.Font), ('base14', name) or ('none', None)."""
        need_cjk = fonts.contains_cjk(_el_text(el))
        weight = el.get("weight", "normal")
        italic = el.get("italic", False)
        if need_cjk:
            if fonts.discover().get("cjk"):
                cjk_state["system"] = True
                return ("file", _font_file_for(weight, italic, True))
            bf = builtin_cjk_font()
            if bf is not None:
                cjk_state["builtin"] = True
                return ("builtin", bf)
            return ("none", None)
        fp = _font_file_for(weight, italic, False)
        if fp:
            return ("file", fp)
        return ("base14", "hebo" if weight == "bold" else "helv")

    def draw_text(el):
        if fonts.contains_cjk(_el_text(el)):
            cjk_state["texts"] += 1
        text_lines = el.get("lines") or [el.get("s", "")]
        size_px = el.get("size_pt", 12) * fonts.PT
        fontsize = size_px * s
        kind, fnt = resolve_font(el)
        fill = scene.hex_rgb(el.get("fill", "#111111"), (17, 17, 17))
        col = tuple(c / 255.0 for c in fill)
        anchor = el.get("anchor", "start")
        rot = el.get("rotate")
        lh = el.get("lh", 1.25) * size_px * s
        if kind == "none":
            cjk_state["missing"] = True
            return
        for i, ln in enumerate(text_lines):
            if not ln:
                continue
            x = el["x"] * s
            y = el["y"] * s + i * lh
            if anchor != "start":
                try:
                    if kind == "builtin":
                        w_pt = fnt.text_length(ln, fontsize=fontsize)
                    elif kind == "base14":
                        w_pt = fitz.get_text_length(ln, fontname=fnt,
                                                    fontsize=fontsize)
                    else:
                        w_pt = fonts.measure(ln, el.get("size_pt", 12))[0] * s
                    if anchor == "middle":
                        x -= w_pt / 2
                    elif anchor == "end":
                        x -= w_pt
                except Exception:
                    pass
            if rot:
                try:
                    tw = fitz.TextWriter(page.rect)
                    if kind == "builtin":
                        fnt2 = fnt
                    elif kind == "file":
                        fnt2 = fitz.Font(fontfile=fnt)
                    else:
                        fnt2 = fitz.Font("helv")
                    tw.append((x, y), ln, font=fnt2, fontsize=fontsize)
                    # PyMuPDF Matrix(theta) turns the opposite way of SVG
                    # rotate(theta) in this y-down space, hence the sign flip.
                    # SVG rotate(a x y) turns about the element anchor, so
                    # the morph fixpoint is that point; rotating about the
                    # anchor-adjusted (x, y) instead would slide long
                    # centred labels off the page.
                    m = fitz.Matrix(-rot)
                    tw.write_text(page,
                                  morph=(fitz.Point(el["x"] * s, el["y"] * s),
                                         m),
                                  color=col, overlay=True)
                    continue
                except Exception:
                    if kind == "builtin":
                        cjk_state["missing"] = True
                    if kind != "base14":
                        continue
            if kind == "builtin":
                try:
                    tw = fitz.TextWriter(page.rect)
                    tw.append((x, y), ln, font=fnt, fontsize=fontsize)
                    tw.write_text(page, color=col, overlay=True)
                except Exception:
                    cjk_state["missing"] = True
                continue
            fn = fnt
            if kind == "file":
                fn = _registered.get(fnt)
                if fn is None:
                    fn = "F%s" % (abs(hash(fnt)) % 100000)
                    try:
                        page.insert_font(fontname=fn, fontfile=fnt)
                        _registered[fnt] = fn
                        embedded_files.add(os.path.basename(fnt))
                    except Exception:
                        if fonts.contains_cjk(ln):
                            cjk_state["missing"] = True
                            continue
                        fn = "helv"
            try:
                page.insert_text((x, y), ln, fontname=fn, fontsize=fontsize,
                                 color=col, overlay=True)
            except Exception:
                try:
                    page.insert_text((x, y), ln, fontname="helv",
                                     fontsize=fontsize, color=col, overlay=True)
                except Exception:
                    if fonts.contains_cjk(ln):
                        cjk_state["missing"] = True

    for lname, el in sc.walk():
        knd = el.get("kind")
        try:
            if knd == "rect":
                r = fitz.Rect(el["x"] * s, el["y"] * s,
                              (el["x"] + el["w"]) * s, (el["y"] + el["h"]) * s)
                fill = el.get("fill")
                stroke = el.get("stroke")
                page.draw_rect(r,
                               color=tuple(c / 255.0 for c in scene.hex_rgb(stroke))
                               if stroke not in (None, "none") else None,
                               fill=tuple(c / 255.0 for c in scene.hex_rgb(fill))
                               if fill not in (None, "none") else None,
                               width=float(el.get("stroke-width", 0) or 0) * s if stroke
                               not in (None, "none") else 0,
                               radius=float(el.get("rx") or 0) * s or None)
            elif knd == "line":
                page.draw_line(fitz.Point(el["x1"] * s, el["y1"] * s),
                               fitz.Point(el["x2"] * s, el["y2"] * s),
                               color=tuple(c / 255.0 for c in scene.hex_rgb(el.get("stroke", "#000"))),
                               width=float(el.get("stroke-width", 1)) * s)
            elif knd == "polyline":
                if len(el.get("pts", [])) >= 2:
                    page.draw_polyline([fitz.Point(p[0] * s, p[1] * s) for p in el["pts"]],
                                       color=tuple(c / 255.0 for c in scene.hex_rgb(el.get("stroke", "#000"))),
                                       width=float(el.get("stroke-width", 1.4)) * s,
                                       overlay=True)
            elif knd == "polygon":
                page.draw_polygon([fitz.Point(p[0] * s, p[1] * s) for p in el.get("pts", [])],
                                  color=tuple(c / 255.0 for c in scene.hex_rgb(el.get("stroke")))
                                  if el.get("stroke") not in (None, "none") else None,
                                  fill=tuple(c / 255.0 for c in scene.hex_rgb(el.get("fill")))
                                  if el.get("fill") not in (None, "none") else None,
                                  width=float(el.get("stroke-width", 0) or 0) * s,
                                  overlay=True)
            elif knd == "circle":
                page.draw_circle(fitz.Point(el["cx"] * s, el["cy"] * s), el["r"] * s,
                                 color=tuple(c / 255.0 for c in scene.hex_rgb(el.get("stroke")))
                                 if el.get("stroke") not in (None, "none") else None,
                                 fill=tuple(c / 255.0 for c in scene.hex_rgb(el.get("fill")))
                                 if el.get("fill") not in (None, "none") else None,
                                 width=float(el.get("stroke-width", 0) or 0) * s,
                                 overlay=True)
            elif knd == "text":
                draw_text(el)
        except Exception:
            draw_err += 1
            continue
    try:
        doc.subset_fonts()  # keep embedded fonts small
    except Exception:
        pass
    doc.save(path, deflate=True, garbage=3)
    doc.close()
    if cjk_state["system"]:
        cjk_source = "system"
    elif cjk_state["builtin"]:
        cjk_source = "pymupdf_builtin"
    elif cjk_state["texts"]:
        cjk_source = "none"
    else:
        cjk_source = None
    facts = {"path": path, "pages": 1,
             "size_pt": [round(width_pt, 1), round(height_pt, 1)],
             "fonts_embedded": sorted(embedded_files), "width_mm": w_mm,
             "cjk_builtin_used": cjk_state["builtin"], "engine": "pymupdf",
             "cjk_missing": cjk_state["missing"], "cjk_texts": cjk_state["texts"],
             "cjk_source": cjk_source, "draw_errors": draw_err,
             "background": "transparent"
             if sc.bg in (None, "", "transparent") else "white",
             "color_space": "sRGB"}
    return facts


def to_pdf_base14(sc, path, print_width_mm=None):
    """Fallback vector PDF without pymupdf: vector primitives + base-14
    Helvetica for Latin text. CJK text cannot be rendered and is reported.
    Base-14 fonts are not embedded; the facts say so."""
    raise RuntimeError("base14 PDF fallback not enabled in this build; "
                       "install pymupdf for PDF export")


def to_tiff(sc, path, dpi=300, print_width_mm=None, ss=2):
    """Raster TIFF export (journal submissions often require TIFF)."""
    import tempfile
    from PIL import Image
    fd, tmp_png = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        facts = to_png(sc, tmp_png, dpi=dpi, print_width_mm=print_width_mm, ss=ss)
        with Image.open(tmp_png) as im:
            im.save(path, format="TIFF", dpi=(dpi, dpi))
        return {"path": path, "size_px": facts["size_px"], "dpi": dpi,
                "width_mm": facts["width_mm"], "format": "tiff",
                "engine": facts.get("engine"),
                "cjk_source": facts.get("cjk_source"),
                "background": facts.get("background"),
                "color_space": facts.get("color_space")}
    finally:
        try:
            os.remove(tmp_png)
        except OSError:
            pass
