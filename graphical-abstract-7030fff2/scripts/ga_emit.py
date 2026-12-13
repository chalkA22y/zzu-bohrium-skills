#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Emitters: drawing primitives (list of `P`) -> SVG / PNG / PDF.

All three formats are generated from the *same* primitive list, so the geometry
is identical across formats. The SVG is the editable deliverable (named layer
groups, text as real `<text>`, per-element provenance attributes); the PNG and
PDF are faithful previews for inspection and print.

Dependencies (all present in the pinned runtime + declared in requirements.txt):
  * SVG  -> standard library only
  * PNG  -> Pillow (`PIL`)
  * PDF  -> reportlab
Missing dependencies are handled by graceful degradation: the caller records a
warning instead of crashing, so a partial result is still usable.
"""

from __future__ import annotations

import html
import math
from typing import Any, Dict, List, Optional, Tuple

from ga_core import P

# canonical layer draw order (back -> front)
LAYER_ORDER = [
    "background", "panels", "entities", "relations", "data",
    "labels", "legend", "title",
]


def has_cjk(s: str) -> bool:
    return any(0x4E00 <= ord(c) <= 0x9FFF or 0x3400 <= ord(c) <= 0x4DBF
               or 0x3000 <= ord(c) <= 0x303F or 0xFF00 <= ord(c) <= 0xFFEF
               or 0xAC00 <= ord(c) <= 0xD7AF for c in s)


# ---------------------------------------------------------------------------
# SVG
# ---------------------------------------------------------------------------

def _esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def _data_attrs(d: Dict[str, Any]) -> str:
    if not d:
        return ""
    parts = [f'data-kind="{_esc(d.get("kind", ""))}"']
    if d.get("source"):
        parts.append(f'data-source="{_esc(d.get("source", ""))}"')
    if d.get("rel_type"):
        parts.append(f'data-rel-type="{_esc(d.get("rel_type"))}"')
    if d.get("from") is not None:
        parts.append(f'data-from="{_esc(d.get("from"))}"')
        parts.append(f'data-to="{_esc(d.get("to"))}"')
    if "series" in d:
        parts.append(f'data-series="{_esc(d.get("series", ""))}"')
    if "value" in d:
        parts.append(f'data-value="{_esc(d.get("value"))}"')
    if d.get("direction"):
        parts.append(f'data-direction="{_esc(d.get("direction"))}"')
    if d.get("label"):
        parts.append(f'data-label="{_esc(d.get("label"))}"')
    return " " + " ".join(parts)


def _fmt_num(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.2f}".rstrip("0").rstrip(".")


def to_svg(prims: List[P], width: float, height: float) -> str:
    W = _fmt_num(width)
    H = _fmt_num(height)
    header = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{W}" height="{H}" viewBox="0 0 {W} {H}">\n'
        f'<!-- Editable graphical abstract. Layers are grouped below; every '
        f'element carries data-kind / data-source for traceability. -->\n'
    )

    by_layer: Dict[str, List[P]] = {}
    for p in prims:
        by_layer.setdefault(p.layer, []).append(p)

    parts: List[str] = [header]
    indent = "  "
    for layer in LAYER_ORDER:
        items = by_layer.get(layer)
        if not items:
            continue
        parts.append(f'{indent}<g id="{_esc(layer)}">\n')
        for p in items:
            parts.append(indent + "  " + _svg_primitive(p) + "\n")
        parts.append(f"{indent}</g>\n")
    parts.append("</svg>\n")
    return "".join(parts)


def _svg_primitive(p: P) -> str:
    da = _data_attrs(p.data)
    pid = f' id="{_esc(p.pid)}"' if p.pid else ""
    if p.kind == "rect":
        fill = p.fill or "none"
        stroke = p.stroke or "none"
        rx = f' rx="{_fmt_num(p.rx)}"' if p.rx else ""
        dash = f' stroke-dasharray="{p.dash}"' if p.dash else ""
        return (f'<rect{pid}{da} x="{_fmt_num(p.x)}" y="{_fmt_num(p.y)}" '
                f'width="{_fmt_num(p.w)}" height="{_fmt_num(p.h)}"{rx} '
                f'fill="{_esc(fill)}" stroke="{_esc(stroke)}" '
                f'stroke-width="{_fmt_num(p.stroke_w)}"{dash}/>')
    if p.kind == "circle":
        fill = p.fill or "none"
        stroke = p.stroke or "none"
        return (f'<circle{pid}{da} cx="{_fmt_num(p.cx)}" cy="{_fmt_num(p.cy)}" '
                f'r="{_fmt_num(p.r)}" fill="{_esc(fill)}" '
                f'stroke="{_esc(stroke)}" stroke-width="{_fmt_num(p.stroke_w)}"/>')
    if p.kind == "arrow":
        line = (f'<line{pid}{da} x1="{_fmt_num(p.x)}" y1="{_fmt_num(p.y)}" '
                f'x2="{_fmt_num(p.x2)}" y2="{_fmt_num(p.y2)}" '
                f'stroke="{_esc(p.stroke)}" stroke-width="{_fmt_num(p.stroke_w)}"')
        if p.dash:
            line += f' stroke-dasharray="{p.dash}"'
        line += "/>"
        (ax1, ay1, ax2, ay2) = _arrowhead(p.x, p.y, p.x2, p.y2, 10.0)
        head = (f'<polygon{pid}{da} points="{_fmt_num(p.x2)},{_fmt_num(p.y2)} '
                f'{_fmt_num(ax1)},{_fmt_num(ay1)} {_fmt_num(ax2)},{_fmt_num(ay2)}" '
                f'fill="{_esc(p.stroke)}"/>')
        return line + head
    if p.kind == "text":
        anchor = {"start": "start", "middle": "middle", "end": "end"}.get(p.anchor, "start")
        weight = "bold" if p.bold else "normal"
        style = "italic" if p.italic else "normal"
        return (f'<text{pid}{da} x="{_fmt_num(p.x)}" y="{_fmt_num(p.y)}" '
                f'font-family="{_esc(p.family)}" font-size="{_fmt_num(p.size)}" '
                f'font-weight="{weight}" font-style="{style}" '
                f'text-anchor="{anchor}" fill="{_esc(p.fill)}">{_esc(p.s)}</text>')
    if p.kind == "line":
        dash = f' stroke-dasharray="{p.dash}"' if p.dash else ""
        return (f'<line{pid}{da} x1="{_fmt_num(p.x)}" y1="{_fmt_num(p.y)}" '
                f'x2="{_fmt_num(p.x2)}" y2="{_fmt_num(p.y2)}" '
                f'stroke="{_esc(p.stroke)}" stroke-width="{_fmt_num(p.stroke_w)}"{dash}/>')
    return ""


def _arrowhead(x1, y1, x2, y2, size):
    ang = math.atan2(y2 - y1, x2 - x1)
    a1 = ang + math.radians(155)
    a2 = ang - math.radians(155)
    return (x2 + size * math.cos(a1), y2 + size * math.sin(a1),
            x2 + size * math.cos(a2), y2 + size * math.sin(a2))


# ---------------------------------------------------------------------------
# Font discovery
# ---------------------------------------------------------------------------

def find_dejavu() -> Optional[str]:
    """Locate DejaVuSans.ttf (bundled with matplotlib, or system path)."""
    import glob
    import os
    candidates = []
    for base in ("/usr/share/fonts", "/usr/local/share/fonts", "/opt"):
        candidates += glob.glob(os.path.join(base, "**", "DejaVuSans.ttf"), recursive=True)
    try:
        import matplotlib
        import matplotlib.font_manager as fm
        mdir = os.path.dirname(matplotlib.__file__)
        candidates += glob.glob(os.path.join(mdir, "mpl-data", "fonts", "ttf", "DejaVuSans.ttf"))
        for f in fm.findSystemFonts(fontext="ttf"):
            if f.endswith("DejaVuSans.ttf") or "DejaVuSans.ttf" in f:
                candidates.append(f)
    except Exception:
        pass
    # Windows fallback
    for base in (r"C:\Windows\Fonts",):
        candidates += glob.glob(os.path.join(base, "DejaVuSans.ttf"))
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


# ---------------------------------------------------------------------------
# PNG (Pillow)
# ---------------------------------------------------------------------------

def to_png(prims: List[P], width: float, height: float, out_path: str,
           font_path: Optional[str] = None, scale: float = 1.0) -> Dict[str, Any]:
    from PIL import Image, ImageDraw, ImageFont

    W, H = int(round(width * scale)), int(round(height * scale))
    img = Image.new("RGB", (W, H), "#FFFFFF")
    d = ImageDraw.Draw(img)

    font_cache: Dict[int, ImageFont.FreeTypeFont] = {}

    def get_font(size: float, bold: bool):
        key = (round(size), bold)
        if key in font_cache:
            return font_cache[key]
        if font_path:
            try:
                f = ImageFont.truetype(font_path, round(size))
            except Exception:
                f = ImageFont.load_default()
        else:
            f = ImageFont.load_default()
        # Pillow truetype has no bold variant unless we give the bold path;
        # emulate bold via stroke for CJK-free latin is skipped -- acceptable.
        font_cache[key] = f
        return f

    warnings: List[str] = []
    for p in prims:
        ps = _png_prim(p, d, get_font, scale, warnings)
        if ps:
            warnings.append(ps)
    img.save(out_path, "PNG")
    return {"width": W, "height": H, "scale": scale, "warnings": warnings}


def _png_prim(p: P, d, get_font, scale, warnings):
    def X(v):
        return v * scale

    if p.kind in ("rect",):
        box = [X(p.x), X(p.y), X(p.x + p.w), X(p.y + p.h)]
        d.rounded_rectangle(box, radius=max(1, int(X(p.rx))),
                            fill=_hex(p.fill), outline=_hex(p.stroke),
                            width=max(1, int(round(p.stroke_w * scale))))
    elif p.kind == "circle":
        d.ellipse([X(p.cx - p.r), X(p.cy - p.r), X(p.cx + p.r), X(p.cy + p.r)],
                  fill=_hex(p.fill), outline=_hex(p.stroke),
                  width=max(1, int(round(p.stroke_w * scale))))
    elif p.kind in ("arrow", "line"):
        if p.dash:
            _dashed_line(d, X(p.x), X(p.y), X(p.x2), X(p.y2),
                         fill=_hex(p.stroke), width=max(1, int(round(p.stroke_w * scale))))
        else:
            d.line([X(p.x), X(p.y), X(p.x2), X(p.y2)], fill=_hex(p.stroke),
                   width=max(1, int(round(p.stroke_w * scale))))
        if p.kind == "arrow":
            (ax1, ay1, ax2, ay2) = _arrowhead_png(p.x, p.y, p.x2, p.y2, 10.0)
            d.polygon([(X(p.x2), X(p.y2)), (X(ax1), X(ay1)), (X(ax2), X(ay2))],
                      fill=_hex(p.stroke))
    elif p.kind == "text":
        if has_cjk(p.s):
            warnings.append(f"CJK text cannot be rendered faithfully in PNG "
                            f"(no CJK font): {p.s[:30]!r}")
        f = get_font(p.size, p.bold)
        anchor = {"start": "ls", "middle": "ms", "end": "rs"}.get(p.anchor, "ls")
        d.text((X(p.x), X(p.y)), p.s, font=f, fill=_hex(p.fill), anchor=anchor)


def _arrowhead_png(x1, y1, x2, y2, size):
    ang = math.atan2(y2 - y1, x2 - x1)
    a1 = ang + math.radians(155)
    a2 = ang - math.radians(155)
    return (x2 + size * math.cos(a1), y2 + size * math.sin(a1),
            x2 + size * math.cos(a2), y2 + size * math.sin(a2))


def _dashed_line(d, x1, y1, x2, y2, fill, width, dash=(6, 4)):
    from PIL import ImageDraw
    total = math.hypot(x2 - x1, y2 - y1)
    if total == 0:
        return
    seg = sum(dash)
    n = int(total // seg)
    ux, uy = (x2 - x1) / total, (y2 - y1) / total
    for i in range(n + 1):
        sx = x1 + ux * i * seg
        sy = y1 + uy * i * seg
        ex = x1 + ux * min((i * seg + dash[0]), total)
        ey = y1 + uy * min((i * seg + dash[0]), total)
        d.line([sx, sy, ex, ey], fill=fill, width=width)


def _hex(color: str):
    if not color or color == "none":
        return None
    c = color.lstrip("#")
    if len(c) == 6:
        return "#" + c
    return color


# ---------------------------------------------------------------------------
# PDF (reportlab)
# ---------------------------------------------------------------------------

def to_pdf(prims: List[P], width: float, height: float, out_path: str,
           font_path: Optional[str] = None) -> Dict[str, Any]:
    from reportlab.pdfgen import canvas as pdf_canvas

    target_w = 960.0  # ~13.3 in landscape slide width
    scale = target_w / width
    page_w = width * scale
    page_h = height * scale

    c = pdf_canvas.Canvas(out_path, pagesize=(page_w, page_h))
    c.setTitle("Graphical Abstract")

    # register a CID font for embedded-free CJK support
    cjk_registered = False

    def _font_for(text: str, bold: bool):
        nonlocal cjk_registered
        if has_cjk(text):
            if not cjk_registered:
                from reportlab.pdfbase import pdfmetrics
                from reportlab.pdfbase.cidfonts import UnicodeCIDFont
                pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
                cjk_registered = True
            return "STSong-Light"
        return "Helvetica-Bold" if bold else "Helvetica"

    warnings: List[str] = []
    for p in prims:
        _pdf_prim(p, c, scale, _font_for, warnings)
    c.showPage()
    c.save()
    return {"page_width": page_w, "page_height": page_h, "scale": scale,
            "warnings": warnings}


def _pdf_prim(p: P, c, scale, _font_for, warnings):
    def X(v):
        return v * scale

    if p.kind == "rect":
        c.setFillColor(_rgb(p.fill)) if p.fill else c.setFillColorRGB(1, 1, 1)
        c.setStrokeColor(_rgb(p.stroke)) if p.stroke else c.setStrokeColor(_rgb("#000000"))
        c.setLineWidth(max(0.2, p.stroke_w * scale))
        if p.dash:
            c.setDash(*(int(x) for x in p.dash.split(",")))
        c.roundRect(X(p.x), X(p.y), X(p.w), X(p.h), max(0.5, X(p.rx)),
                    stroke=1 if p.stroke else 0, fill=1 if p.fill else 0)
        if p.dash:
            c.setDash()
    elif p.kind == "circle":
        c.setFillColor(_rgb(p.fill)) if p.fill else c.setFillColorRGB(1, 1, 1)
        c.setStrokeColor(_rgb(p.stroke)) if p.stroke else c.setStrokeColorRGB(0, 0, 0)
        c.circle(X(p.cx), X(p.cy), X(p.r), stroke=1 if p.stroke else 0,
                 fill=1 if p.fill else 0)
    elif p.kind == "line":
        c.setStrokeColor(_rgb(p.stroke or "#000000"))
        c.setLineWidth(max(0.2, p.stroke_w * scale))
        if p.dash:
            c.setDash(*(int(x) for x in p.dash.split(",")))
        c.line(X(p.x), X(p.y), X(p.x2), X(p.y2))
        if p.dash:
            c.setDash()
    elif p.kind == "arrow":
        c.setStrokeColor(_rgb(p.stroke or "#000000"))
        c.setFillColor(_rgb(p.stroke or "#000000"))
        c.setLineWidth(max(0.2, p.stroke_w * scale))
        if p.dash:
            c.setDash(*(int(x) for x in p.dash.split(",")))
        c.line(X(p.x), X(p.y), X(p.x2), X(p.y2))
        if p.dash:
            c.setDash()
        (ax1, ay1, ax2, ay2) = _arrowhead_png(p.x, p.y, p.x2, p.y2, 10.0)
        path = c.beginPath()
        path.moveTo(X(p.x2), X(p.y2))
        path.lineTo(X(ax1), X(ay1))
        path.lineTo(X(ax2), X(ay2))
        path.close()
        c.drawPath(path, stroke=0, fill=1)
    elif p.kind == "text":
        if has_cjk(p.s):
            warnings.append(f"CJK text rendered with STSong-Light CID font in "
                            f"PDF (approx): {p.s[:30]!r}")
        font = _font_for(p.s, p.bold)
        c.setFont(font, max(1.0, p.size * scale))
        c.setFillColor(_rgb(p.fill or "#1A1A1A"))
        tx = X(p.x)
        from reportlab.pdfbase.pdfmetrics import stringWidth
        tw = stringWidth(p.s, font, max(1.0, p.size * scale))
        if p.anchor == "middle":
            tx -= tw / 2
        elif p.anchor == "end":
            tx -= tw
        c.drawString(tx, X(p.y), p.s)


def _rgb(hex_color: str):
    h = (hex_color or "#000000").lstrip("#")
    if len(h) != 6:
        return (0, 0, 0)
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)