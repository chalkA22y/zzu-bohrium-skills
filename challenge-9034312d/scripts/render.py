#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""渲染层（render.py）：scene + layout → SVG / PNG / PDF。

三个后端共享同一条 `draw_scene(canvas, ...)` 画图路径，只是 Canvas 实现不同：

- SvgCanvas  —— 分层 <g> + 可编辑 <text> + data-source 追溯属性 + metadata；
              这是**主交付物**（可编辑、矢量、分层）。
- PilCanvas   —— Pillow 直接光栅化（找系统 CJK 字体；没有则如实降级并告警）。
- PdfCanvas   —— reportlab 输出矢量 PDF；中文用 reportlab 内置 STSong-Light CID
              字体（无需字体文件即可正确显示），从根上避免“中文变方框”。

字体策略（诚实降级）：
- SVG 文字永远可编辑，font-family 给 CJK 族栈，查看器侧负责显示；
- PDF 中文由内置 CID 字体保证，不依赖系统字体；
- PNG 中文依赖系统 CJK 字体；找不到时仍然画图（结构完整），但把
  `png_font: missing_cjk` 写进 metrics，调用方据此在 uncertainty 里声明。
"""
from __future__ import annotations

import html
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from layout import (FONT_SIZE, LINE_HEIGHT, ARROW, layout,)  # noqa: F401  (供测试 import)
from scene import node_kind, edge_kind, normalize_scene

try:
    from PIL import Image, ImageDraw, ImageFont
    _HAS_PIL = True
except Exception:  # pragma: no cover
    _HAS_PIL = False

try:
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.lib.colors import HexColor
    _HAS_REPORTLAB = True
except Exception:  # pragma: no cover
    _HAS_REPORTLAB = False

SVG_FONT_FAMILY = ("'Noto Sans CJK SC','Noto Sans SC','Source Han Sans SC',"
                   "'Microsoft YaHei','PingFang SC','WenQuanYi Zen Hei',"
                   "'WenQuanYi Micro Hei',sans-serif")

# ---------------------------------------------------------------------------
# 字体解析
# ---------------------------------------------------------------------------

_CJK_NAME_HINTS = ("notosanscjk", "noto sans cjk", "noto sans sc", "source han",
                   "wenquanyi", "wqy", "droid sans fallback", "simhei", "simsun",
                   "msyh", "yahei", "pingfang", "stheiti", "hiragino", "unifont",
                   "ar pl", "uming", "ukai", "microsoft yahei")


def _is_cjk_font_name(name: str) -> bool:
    n = name.lower()
    return any(h in n for h in _CJK_NAME_HINTS)


def find_cjk_font() -> Optional[str]:
    """返回第一个可用的 CJK 字体文件路径；找不到返回 None。"""
    env = os.environ.get("CJK_FONT") or os.environ.get("DSH_CJK_FONT")
    if env and os.path.isfile(env):
        return env
    for name in _iter_candidates():
        if os.path.isfile(name):
            return name
    return None


def _iter_candidates():
    # Windows
    win = "C:/Windows/Fonts"
    for f in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc", "Deng.ttf"):
        yield os.path.join(win, f)
    # macOS
    mac = "/System/Library/Fonts"
    for f in ("PingFang.ttc", "STHeiti Light.ttc", "STHeiti Medium.ttc",
              "Hiragino Sans GB.ttc"):
        yield os.path.join(mac, f)
    # Linux 常见路径
    for root in ("/usr/share/fonts", "/usr/local/share/fonts",
                 os.path.expanduser("~/.fonts"), "/opt/conda/fonts"):
        if not os.path.isdir(root):
            continue
        for dirpath, _dirs, files in os.walk(root):
            for fn in sorted(files):
                if fn.lower().endswith((".ttf", ".ttc", ".otf")) and \
                        _is_cjk_font_name(fn):
                    yield os.path.join(dirpath, fn)
    # matplotlib 字体管理器
    try:
        from matplotlib import font_manager as fm
        for f in fm.findSystemFonts(fontext="ttf"):
            try:
                nm = fm.FontProperties(fname=f).get_name()
            except Exception:
                nm = ""
            if _is_cjk_font_name(nm) or _is_cjk_font_name(os.path.basename(f)):
                yield f
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 绘图原语抽象
# ---------------------------------------------------------------------------

class Canvas:
    def rect(self, x, y, w, h, *, fill=None, stroke="#000", lw=2, radius=0, dash=None): raise NotImplementedError
    def ellipse(self, x, y, w, h, *, fill=None, stroke="#000", lw=2, dash=None): raise NotImplementedError
    def polygon(self, pts, *, fill=None, stroke="#000", lw=2, dash=None): raise NotImplementedError
    def line(self, x1, y1, x2, y2, *, stroke="#000", lw=2, dash=None): raise NotImplementedError
    def polyline(self, pts, *, stroke="#000", lw=2, dash=None): raise NotImplementedError
    def text(self, x, y, s, *, size=FONT_SIZE, fill="#000", anchor="middle", bold=False): raise NotImplementedError
    def group_open(self, id_, attrs=None): return ""
    def group_close(self): return ""


# ---------------------------------------------------------------------------
# SVG Canvas
# ---------------------------------------------------------------------------

def _svg_esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def _dash_attr(dash) -> str:
    if dash == "dashed":
        return ' stroke-dasharray="6,4"'
    if dash == "dotted":
        return ' stroke-dasharray="2,4"'
    return ""


class SvgCanvas(Canvas):
    def __init__(self):
        self.parts: List[str] = []
        self.meta: List[str] = []

    def rect(self, x, y, w, h, *, fill=None, stroke="#000", lw=2, radius=0, dash=None):
        f = (' fill="%s"' % fill) if fill else ' fill="none"'
        r = (' rx="%g" ry="%g"' % (radius, radius)) if radius else ""
        self.parts.append(
            '<rect x="%g" y="%g" width="%g" height="%g"%s%s stroke="%s" stroke-width="%g"%s/>'
            % (x, y, w, h, r, f, stroke, lw, _dash_attr(dash)))

    def ellipse(self, x, y, w, h, *, fill=None, stroke="#000", lw=2, dash=None):
        f = (' fill="%s"' % fill) if fill else ' fill="none"'
        self.parts.append(
            '<ellipse cx="%g" cy="%g" rx="%g" ry="%g"%s stroke="%s" stroke-width="%g"%s/>'
            % (x + w / 2, y + h / 2, w / 2, h / 2, f, stroke, lw, _dash_attr(dash)))

    def polygon(self, pts, *, fill=None, stroke="#000", lw=2, dash=None):
        f = (' fill="%s"' % fill) if fill else ' fill="none"'
        s = " ".join("%g,%g" % (px, py) for px, py in pts)
        self.parts.append(
            '<polygon points="%s"%s stroke="%s" stroke-width="%g"%s/>'
            % (s, f, stroke, lw, _dash_attr(dash)))

    def line(self, x1, y1, x2, y2, *, stroke="#000", lw=2, dash=None):
        self.parts.append(
            '<line x1="%g" y1="%g" x2="%g" y2="%g" stroke="%s" stroke-width="%g"%s/>'
            % (x1, y1, x2, y2, stroke, lw, _dash_attr(dash)))

    def polyline(self, pts, *, stroke="#000", lw=2, dash=None):
        s = " ".join("%g,%g" % (px, py) for px, py in pts)
        self.parts.append(
            '<polyline points="%s" fill="none" stroke="%s" stroke-width="%g"%s/>'
            % (s, stroke, lw, _dash_attr(dash)))

    def text(self, x, y, s, *, size=FONT_SIZE, fill="#000", anchor="middle", bold=False):
        wa = "bold" if bold else "normal"
        self.parts.append(
            '<text x="%g" y="%g" font-family="%s" font-size="%g" font-weight="%s" '
            'text-anchor="%s" fill="%s">%s</text>'
            % (x, y, SVG_FONT_FAMILY, size, wa, anchor, fill, _svg_esc(s)))

    def group_open(self, id_, attrs=None):
        a = ""
        if attrs:
            a = " " + " ".join('%s="%s"' % (k, _svg_esc(v)) for k, v in attrs.items())
        self.parts.append('<g id="%s"%s>' % (_svg_esc(id_), a))
        return id_

    def group_close(self):
        self.parts.append("</g>")


def _arrow_triangle(poly: List[Tuple[float, float]], at_end: bool, size: float = ARROW):
    """返回在折线端点的实心三角三点坐标。"""
    if len(poly) < 2:
        return None
    if at_end:
        p1, p0 = poly[-2], poly[-1]
    else:
        p1, p0 = poly[1], poly[0]
    dx, dy = p0[0] - p1[0], p0[1] - p1[1]
    L = (dx * dx + dy * dy) ** 0.5
    if L < 1e-6:
        return None
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    base_x = p0[0] - ux * size
    base_y = p0[1] - uy * size
    half = size * 0.55
    return [(p0[0], p0[1]),
            (base_x + nx * half, base_y + ny * half),
            (base_x - nx * half, base_y - ny * half)]


# ---------------------------------------------------------------------------
# 通用画图路径
# ---------------------------------------------------------------------------

def _draw_node(c: Canvas, x: float, y: float, w: float, h: float, kind: Dict[str, Any],
               label_lines: List[str], node_meta: Dict[str, Any], bold: bool = False):
    shape = kind.get("shape", "rect")
    fill = kind.get("fill") or "#ffffff"
    stroke = kind.get("stroke") or "#444444"
    lw = kind.get("line_width", 2)
    dash = "dashed" if kind.get("dashed") else None
    r = min(w, h) / 2.0

    if shape == "diamond":
        c.polygon([(x + w / 2, y), (x + w, y + h / 2), (x + w / 2, y + h), (x, y + h / 2)],
                  fill=fill, stroke=stroke, lw=lw, dash=dash)
    elif shape == "pill":
        c.rect(x, y, w, h, fill=fill, stroke=stroke, lw=lw, radius=r, dash=dash)
    elif shape == "round":
        c.rect(x, y, w, h, fill=fill, stroke=stroke, lw=lw, radius=8, dash=dash)
    elif shape == "circle":
        c.ellipse(x, y, w, h, fill=fill, stroke=stroke, lw=lw, dash=dash)
    elif shape == "pump":
        c.ellipse(x, y, w, h, fill=fill, stroke=stroke, lw=lw)
        # 叶轮三角
        c.polygon([(x + w / 2, y + h * 0.28), (x + w * 0.30, y + h * 0.72),
                   (x + w * 0.70, y + h * 0.72)], fill=None, stroke=stroke, lw=1.4)
    elif shape == "valve":
        c.polygon([(x + w / 2, y), (x + w, y + h / 2), (x + w / 2, y + h)],
                  fill=None, stroke=stroke, lw=lw)
        c.polygon([(x, y + h / 2), (x + w / 2, y), (x + w / 2, y + h)],
                  fill=None, stroke=stroke, lw=lw)
    elif shape == "heater":
        c.rect(x, y, w, h, fill=fill, stroke=stroke, lw=lw)
        zig = kind.get("icon")
        if zig == "heat":
            _draw_zigzag(c, x + w * 0.18, y + h * 0.2, x + w * 0.82, y + h * 0.8, stroke, 1.4)
        else:
            _draw_zigzag(c, x + w * 0.18, y + h * 0.5, x + w * 0.82, y + h * 0.5, stroke, 1.4)
        c.rect(x, y, w, h, fill=None, stroke=stroke, lw=lw)
    else:  # rect
        c.rect(x, y, w, h, fill=fill, stroke=stroke, lw=lw, dash=dash)

    # 图标：stirrer / tray
    icon = kind.get("icon")
    if icon == "stirrer":
        c.line(x + w / 2, y + h * 0.18, x + w / 2, y + h * 0.72, stroke=stroke, lw=1.6)
        c.line(x + w * 0.30, y + h * 0.62, x + w * 0.70, y + h * 0.62, stroke=stroke, lw=1.6)
    elif icon == "tray":
        n_tray = 3
        for i in range(1, n_tray + 1):
            yy = y + h * i / (n_tray + 1)
            c.line(x + w * 0.15, yy, x + w * 0.85, yy, stroke=stroke, lw=1.2)

    # 文字（多行，居中）
    n = len(label_lines)
    start_y = y + h / 2 - (n - 1) * LINE_HEIGHT / 2 + FONT_SIZE * 0.36
    for i, ln in enumerate(label_lines):
        c.text(x + w / 2, start_y + i * LINE_HEIGHT, ln, size=FONT_SIZE,
               fill="#111111", anchor="middle", bold=bold)


def _draw_zigzag(c: Canvas, x1, y1, x2, y2, stroke, lw):
    seg = 6
    pts = [(x1, y1)]
    mid_y = (y1 + y2) / 2
    n = 5
    for i in range(1, n + 1):
        xx = x1 + (x2 - x1) * i / n
        yy = y1 if i % 2 == 1 else y2
        pts.append((xx, yy))
    c.polyline(pts, stroke=stroke, lw=lw)


def draw_scene(c: Canvas, ld: Dict[str, Any], scene: Dict[str, Any],
               node_meta: Optional[Dict[str, Any]] = None):
    """把整个场景画进 canvas。node_meta: id -> 额外 SVG data-* 追溯属性。"""
    node_meta = node_meta or {}
    boxes = ld["boxes"]
    paths = ld["paths"]

    # 1) 边（画在节点下面，避免遮挡）
    c.group_open("layer-edges", attrs={"inkscape:groupmode": "layer", "inkscape:label": "connections"})
    for eid, p in paths.items():
        pts = p["points"]
        dash = "dashed" if p["dashed"] else ("dotted" if p["dotted"] else None)
        attrs = {
            "data-edge-id": _svg_esc(eid),
            "data-edge-kind": _svg_esc(p["kind"]),
        }
        c.group_open("edge-%s" % _svg_esc(eid), attrs=attrs)
        c.polyline(pts, stroke=p["color"], lw=2.2, dash=dash)
        if p["arrow_at"]:
            tri = _arrow_triangle(pts, p["arrow_at"] == "end")
            if tri:
                c.polygon(tri, fill=p["color"], stroke=p["color"], lw=1)
        if p["label"]:
            mx, my = _edge_label_pos(pts)
            c.text(mx, my - 3, p["label"], size=FONT_SIZE - 2, fill=p["color"],
                   anchor="middle")
        c.group_close()
    c.group_close()

    # 2) 节点
    c.group_open("layer-nodes", attrs={"inkscape:groupmode": "layer", "inkscape:label": "entities"})
    for n in scene["nodes"]:
        nid = n["id"]
        if nid not in boxes:
            continue
        x, y, w, h = boxes[nid]
        kind = node_kind(n.get("kind"))
        attrs = {"data-entity-id": _svg_esc(nid),
                 "data-kind": _svg_esc(n.get("kind", "other"))}
        meta = node_meta.get(nid, {})
        attrs.update(meta)
        c.group_open("node-%s" % _svg_esc(nid), attrs=attrs)
        lines = ld["labels"].get(nid, [n.get("label", "")])
        _draw_node(c, x, y, w, h, kind, lines, n)
        # 编号徽标（曲线无关紧要时也方便指认 E1/E2…）
        c.text(x + 6, y + FONT_SIZE - 2, _idx_tag(nid), size=int(FONT_SIZE * 0.62),
               fill="#9aa0a6", anchor="start")
        c.group_close()
    c.group_close()


def _idx_tag(nid: str) -> str:
    return nid


def _edge_label_pos(pts: List[Tuple[float, float]]) -> Tuple[float, float]:
    mid = len(pts) // 2
    if len(pts) >= 2:
        return ((pts[mid - 1][0] + pts[mid][0]) / 2,
                (pts[mid - 1][1] + pts[mid][1]) / 2)
    return pts[0]


# ---------------------------------------------------------------------------
# 输出组装
# ---------------------------------------------------------------------------

def build_svg(scene: Dict[str, Any], ld: Dict[str, Any]) -> str:
    c = SvgCanvas()
    cw, ch = ld["canvas"]
    trace = _traceability_json(scene)

    # 节点追溯属性
    node_meta: Dict[str, Any] = {}
    for n in scene["nodes"]:
        src = n.get("source") or {}
        node_meta[n["id"]] = {
            "data-source-locator": _svg_esc(src.get("locator", "")),
            "data-source-quote": _svg_esc(src.get("quote", "")),
        }

    # 画布背景 + 标题 + 图例层先画，再画边/节点（draw_scene 内部自己分层）
    c.group_open("canvas-bg")
    c.rect(0, 0, cw, ch, fill="#ffffff", stroke="#ffffff", lw=0)
    c.group_close()

    c.group_open("layer-title", attrs={"inkscape:groupmode": "layer", "inkscape:label": "title"})
    c.text(cw / 2, 26, scene.get("title", "示意图"), size=19,
           fill="#202124", anchor="middle", bold=True)
    c.group_close()

    draw_scene(c, ld, scene, node_meta=node_meta)

    # 图例
    legend = scene.get("legend") or {}
    _draw_legend(c, legend, cw, ch)

    # notes
    if scene.get("notes"):
        c.group_open("layer-notes", attrs={"inkscape:groupmode": "layer", "inkscape:label": "notes"})
        c.text(12, ch - 12, "注：" + scene["notes"], size=int(FONT_SIZE * 0.72),
               fill="#5f6368", anchor="start")
        c.group_close()

    # 追溯 metadata（不改视觉，只做可核验）
    c.group_open("metadata")
    c.parts.append('<metadata id="traceability">%s</metadata>' % _svg_esc(trace))
    c.group_close()

    svg = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<svg xmlns="http://www.w3.org/2000/svg" '
           'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
           'width="%g" height="%g" viewBox="0 0 %g %g">\n' % (cw, ch, cw, ch))
    svg += "".join(c.parts)
    svg += "\n</svg>\n"
    return svg


def _draw_legend(c: Canvas, legend: Dict[str, str], cw: float, ch: float):
    if not legend:
        return
    c.group_open("layer-legend", attrs={"inkscape:groupmode": "layer", "inkscape:label": "legend"})
    items = [(k, v) for k, v in legend.items()]
    n = len(items)
    # 底部一行排开
    item_w = 100.0
    total = item_w * n
    x = cw / 2 - total / 2
    y = ch - 20.0
    for k, label in items:
        ek = edge_kind(k)
        c.line(x, y, x + 18, y, stroke=ek["color"], lw=2.8,
               dash="dashed" if ek["style"] == "dashed" else ("dotted" if ek["style"] == "dotted" else None))
        tri = _arrow_triangle([(x, y), (x + 18, y)], True)
        if tri and ek["arrow"] != "none":
            c.polygon(tri, fill=ek["color"], stroke=ek["color"], lw=1)
        c.text(x + 24, y + FONT_SIZE * 0.32, label, size=int(FONT_SIZE * 0.78),
               fill="#333333", anchor="start")
        x += item_w
    c.group_close()


def _traceability_json(scene: Dict[str, Any]) -> str:
    nodes = [{"id": n["id"], "label": n["label"], "kind": n.get("kind"),
              "locator": (n.get("source") or {}).get("locator"),
              "quote": (n.get("source") or {}).get("quote")}
             for n in scene["nodes"]]
    edges = [{"id": e["id"], "from": e["from"], "to": e["to"], "kind": e.get("kind"),
              "locator": (e.get("source") or {}).get("locator"),
              "quote": (e.get("source") or {}).get("quote")}
             for e in scene["edges"]]
    return json.dumps({"title": scene.get("title"), "nodes": nodes, "edges": edges},
                      ensure_ascii=False)


# ---------------------------------------------------------------------------
# PNG（Pillow）
# ---------------------------------------------------------------------------

class PilCanvas(Canvas):
    def __init__(self, scale: float, font_path: Optional[str], draw: ImageDraw.ImageDraw):
        self.scale = scale
        self.font_path = font_path
        self.d = draw
        self.font_cache: Dict[int, Any] = {}

    def _f(self, size: int):
        if size not in self.font_cache:
            try:
                self.font_cache[size] = ImageFont.truetype(self.font_path, size)
            except Exception:
                self.font_cache[size] = ImageFont.load_default()
        return self.font_cache[size]

    def _s(self, v): return v * self.scale

    def rect(self, x, y, w, h, *, fill=None, stroke="#000", lw=2, radius=0, dash=None):
        x, y, w, h = self._s(x), self._s(y), self._s(w), self._s(h)
        self.d.rounded_rectangle([x, y, x + w, y + h], radius=self._s(radius),
                                 fill=fill, outline=stroke, width=int(lw * self.scale))

    def ellipse(self, x, y, w, h, *, fill=None, stroke="#000", lw=2, dash=None):
        x, y, w, h = self._s(x), self._s(y), self._s(w), self._s(h)
        self.d.ellipse([x, y, x + w, y + h], fill=fill, outline=stroke, width=int(lw * self.scale))

    def polygon(self, pts, *, fill=None, stroke="#000", lw=2, dash=None):
        p = [(self._s(a), self._s(b)) for a, b in pts]
        self.d.polygon(p, fill=fill, outline=stroke, width=int(lw * self.scale))

    def line(self, x1, y1, x2, y2, *, stroke="#000", lw=2, dash=None):
        self.d.line([(self._s(x1), self._s(y1)), (self._s(x2), self._s(y2))],
                    fill=stroke, width=int(lw * self.scale))

    def polyline(self, pts, *, stroke="#000", lw=2, dash=None):
        p = [(self._s(a), self._s(b)) for a, b in pts]
        self.d.line(p, fill=stroke, width=int(lw * self.scale), joint="curve")

    def text(self, x, y, s, *, size=FONT_SIZE, fill="#000", anchor="middle", bold=False):
        f = self._f(int(size * self.scale))
        x, y = self._s(x), self._s(y)
        tw = self.d.textlength(s, font=f)
        xx = x - tw / 2 if anchor == "middle" else x
        self.d.text((xx, y), s, font=f, fill=fill)

    def group_open(self, id_, attrs=None): return ""
    def group_close(self): return ""


def render_png(scene: Dict[str, Any], ld: Dict[str, Any], out_path: str,
               scale: float = 2.0) -> Dict[str, Any]:
    if not _HAS_PIL:
        return {"png": None, "error": "Pillow 不可用"}
    cw, ch = ld["canvas"]
    W, H = int(cw * scale), int(ch * scale)
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    font_path = find_cjk_font()
    c = PilCanvas(scale, font_path or None, d)
    draw_scene(c, ld, scene)
    _png_title(c, scene.get("title", ""), cw)
    _png_legend(c, scene.get("legend") or {}, cw, ch)
    img.save(out_path, format="PNG")
    return {"png": out_path, "width": W, "height": H,
            "font": font_path or "missing_cjk"}


def _png_title(c: PilCanvas, title: str, cw: float):
    if title:
        c.text(cw / 2, 8, title, size=19, fill="#202124", anchor="middle")


def _png_legend(c: PilCanvas, legend: Dict[str, str], cw: float, ch: float):
    items = list(legend.items())
    if not items:
        return
    y = ch - 22
    x = 24.0
    for k, label in items:
        ek = edge_kind(k)
        c.line(x, y, x + 18, y, stroke=ek["color"], lw=2.8)
        c.text(x + 24, y - 7, label, size=int(FONT_SIZE * 0.78), fill="#333333", anchor="start")
        x += 100


# ---------------------------------------------------------------------------
# PDF（reportlab）
# ---------------------------------------------------------------------------

class PdfCanvas(Canvas):
    def __init__(self, c: rl_canvas.Canvas):
        self.c = c
        self.cjk = _HAS_REPORTLAB

    def _c(self, color):
        return HexColor(color)

    def rect(self, x, y, w, h, *, fill=None, stroke="#000", lw=2, radius=0, dash=None):
        c = self.c
        if dash:
            c.setDash(4, 2) if dash == "dashed" else c.setDash(1, 3)
        else:
            c.setDash()
        c.setLineWidth(lw)
        c.setStrokeColor(self._c(stroke))
        if fill:
            c.setFillColor(self._c(fill))
        else:
            c.setFillColor(HexColor("#ffffff"))
        # reportlab 原点在左下，y 需反转
        yy = _pdf_h - y - h
        if radius:
            c.roundRect(x, yy, w, h, radius, fill=1 if fill else 0, stroke=1)
        else:
            c.rect(x, yy, w, h, fill=1 if fill else 0, stroke=1)

    def ellipse(self, x, y, w, h, *, fill=None, stroke="#000", lw=2, dash=None):
        c = self.c
        c.setLineWidth(lw)
        c.setStrokeColor(self._c(stroke))
        c.setFillColor(self._c(fill) if fill else HexColor("#ffffff"))
        yy = _pdf_h - y - h
        if fill:
            c.ellipse(x, yy, x + w, yy + h, fill=1, stroke=1)
        else:
            c.ellipse(x, yy, x + w, yy + h, fill=0, stroke=1)

    def polygon(self, pts, *, fill=None, stroke="#000", lw=2, dash=None):
        c = self.c
        path = c.beginPath()
        for i, (px, py) in enumerate(pts):
            yy = _pdf_h - py
            if i == 0:
                path.moveTo(px, yy)
            else:
                path.lineTo(px, yy)
        path.close()
        c.setLineWidth(lw)
        c.setStrokeColor(self._c(stroke))
        c.setFillColor(self._c(fill) if fill else HexColor("#ffffff"))
        c.drawPath(path, fill=1 if fill else 0, stroke=1)

    def line(self, x1, y1, x2, y2, *, stroke="#000", lw=2, dash=None):
        c = self.c
        if dash:
            c.setDash(4, 2) if dash == "dashed" else c.setDash(1, 3)
        else:
            c.setDash()
        c.setLineWidth(lw)
        c.setStrokeColor(self._c(stroke))
        c.line(x1, _pdf_h - y1, x2, _pdf_h - y2)

    def polyline(self, pts, *, stroke="#000", lw=2, dash=None):
        c = self.c
        if dash:
            c.setDash(4, 2) if dash == "dashed" else c.setDash(1, 3)
        else:
            c.setDash()
        c.setLineWidth(lw)
        c.setStrokeColor(self._c(stroke))
        path = c.beginPath()
        for i, (px, py) in enumerate(pts):
            yy = _pdf_h - py
            if i == 0:
                path.moveTo(px, yy)
            else:
                path.lineTo(px, yy)
        c.drawPath(path, stroke=1)

    def text(self, x, y, s, *, size=FONT_SIZE, fill="#000", anchor="middle", bold=False):
        c = self.c
        c.setFillColor(self._c(fill))
        c.setFont(_PDF_FONT, size)
        yy = _pdf_h - y
        if anchor == "middle":
            tw = c.stringWidth(s, _PDF_FONT, size)
            x = x - tw / 2
        c.drawString(x, yy - size * 0.32, s)

    def group_open(self, id_, attrs=None): return ""
    def group_close(self): return ""


_pdf_h = 800.0
_PDF_FONT = "STSong-Light"


def render_pdf(scene: Dict[str, Any], ld: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    if not _HAS_REPORTLAB:
        return {"pdf": None, "error": "reportlab 不可用"}
    global _pdf_h
    cw, ch = ld["canvas"]
    _pdf_h = ch
    c = rl_canvas.Canvas(out_path, pagesize=(cw, ch))
    try:
        pdfmetrics.registerFont(UnicodeCIDFont(_PDF_FONT))
    except Exception:
        pass
    canvas = PdfCanvas(c)
    _draw_title_and_legend_pdf(canvas, scene, cw, ch)
    draw_scene(canvas, ld, scene)
    c.showPage()
    c.save()
    return {"pdf": out_path, "width": cw, "height": ch, "font": _PDF_FONT}


def _draw_title_and_legend_pdf(canvas: PdfCanvas, scene: Dict[str, Any], cw: float, ch: float):
    c = canvas
    title = scene.get("title", "")
    if title:
        c.text(cw / 2, 24, title, size=19, fill="#202124", anchor="middle")
    legend = scene.get("legend") or {}
    for i, (k, label) in enumerate(legend.items()):
        ek = edge_kind(k)
        x = 24 + i * 100
        c.line(x, ch - 16, x + 18, ch - 16, stroke=ek["color"], lw=2.8,
               dash="dashed" if ek["style"] == "dashed" else ("dotted" if ek["style"] == "dotted" else None))
        c.text(x + 22, ch - 12, label, size=int(FONT_SIZE * 0.78), fill="#333333", anchor="start")
    if scene.get("notes"):
        c.text(12, ch - 30, "注：" + scene["notes"], size=int(FONT_SIZE * 0.72),
               fill="#5f6368", anchor="start")


# ---------------------------------------------------------------------------
# 综合入口
# ---------------------------------------------------------------------------

def render_all(scene: Dict[str, Any], out_svg: str, out_png: str, out_pdf: str,
               png_scale: float = 2.0) -> Dict[str, Any]:
    ld = layout(scene)
    svg = build_svg(scene, ld)
    os.makedirs(os.path.dirname(out_svg) or ".", exist_ok=True)
    with open(out_svg, "w", encoding="utf-8") as f:
        f.write(svg)
    metrics: Dict[str, Any] = {"svg": out_svg, "canvas": list(ld["canvas"]),
                               "node_count": len(scene["nodes"]),
                               "edge_count": len(scene["edges"])}
    png = render_png(scene, ld, out_png, scale=png_scale)
    pdf = render_pdf(scene, ld, out_pdf)
    metrics["png"] = png
    metrics["pdf"] = pdf
    return metrics