# -*- coding: utf-8 -*-
"""可编辑分层 SVG 发射器（纯标准库，无 matplotlib 依赖）。

产出的 SVG 满足三条硬要求（题面「可编辑源文件」的完成标准）：
  1. 分层：实体、关系、图例、标题各自一个 <g id="layer-...">，可在编辑器中单独
     开关 / 改色 / 移动；
  2. 文字可编辑：所有标签都是 <text>/<tspan> 元素，**绝不转成 <path> 轮廓**；
  3. 字体可替换：字号字体统一由 <style> 里 :root 的 --diagram-font 一个变量控制，
     改一行即可全局换字体（也可用 --font-family 重新生成）。

箭头（激活=实心三角、抑制=横杠、分类=空心、包含=菱形、结合=无线）通过 <defs>
里的 <marker> 表达，marker 颜色跟随连线颜色，保证「抑制永远不是箭头」。
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple
from xml.sax.saxutils import escape

EDGE_STROKE = "#444444"
EDGE_DASH = {"dashed": "5,4", "dotted": "2,3", "solid": None}
NODE_RADIUS = 8.0


def _hex_to_rgb(h: str) -> Tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) != 6:
        return (200, 200, 200)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _luminance(h: str) -> float:
    r, g, b = _hex_to_rgb(h)
    return 0.299 * r + 0.587 * g + 0.114 * b


def _text_for_node(label: str, cx: float, cy: float, h: float, fs: float, fill: str,
                   node_id: str) -> str:
    """按 '\n' 分行，用多个 <tspan> 垂直堆叠；外层 <text> 用 class 便于统一改字体。"""
    lines = label.split("\n")
    line_h = h / max(len(lines), 1)
    first_cy = cy + line_h / 2.0 + fs * 0.34
    parts = ['<text class="layer-entity-label" data-node="%s" x="%g" y="%g" '
             'font-size="%g" text-anchor="middle">' % (escape(node_id, {'"': "&quot;"}), cx, first_cy, fs)]
    for i, ln in enumerate(lines):
        if i == 0:
            parts.append('<tspan x="%g">%s</tspan>' % (cx, escape(ln)))
        else:
            parts.append('<tspan x="%g" dy="%g">%s</tspan>' % (cx, line_h, escape(ln)))
    parts.append("</text>")
    return "".join(parts)


def _markers_defs() -> str:
    """关系箭头 marker 定义（颜色跟随 stroke）。"""
    arrow = ('<marker id="mrk-arrow" viewBox="0 0 10 10" refX="8.5" refY="5" '
             'markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse" '
             'markerUnits="userSpaceOnUse"><path d="M 0 0 L 10 5 L 0 10 z" fill="context-stroke"/></marker>')
    bar = ('<marker id="mrk-bar" viewBox="0 0 10 10" refX="9" refY="5" '
           'markerWidth="8" markerHeight="8" orient="auto" '
           'markerUnits="userSpaceOnUse"><path d="M 1 0 L 1 10" stroke="context-stroke" '
           'stroke-width="2.4" fill="none"/></marker>')
    ope = ('<marker id="mrk-open" viewBox="0 0 10 10" refX="8.5" refY="5" '
           'markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse" '
           'markerUnits="userSpaceOnUse"><path d="M 0 0 L 10 5 L 0 10 z" fill="none" '
           'stroke="context-stroke" stroke-width="1.8"/></marker>')
    dia = ('<marker id="mrk-diamond" viewBox="0 0 10 10" refX="9" refY="5" '
           'markerWidth="7" markerHeight="7" orient="auto" '
           'markerUnits="userSpaceOnUse"><path d="M 1 5 L 5 1 L 9 5 L 5 9 z" '
           'fill="context-stroke"/></marker>')
    return arrow + bar + ope + dia


def _polyline(points: List[Tuple[float, float]]) -> str:
    return " ".join("%g,%g" % (x, y) for x, y in points)


def emit_svg(geometry: Dict[str, Any]) -> str:
    W = geometry["canvas"]["w"]
    H = geometry["canvas"]["h"]
    ff = geometry["font_family"]
    nfs = geometry["node_font_size"]
    efs = geometry["edge_font_size"]
    tfs = geometry["title_font_size"]
    lfs = geometry["legend_font_size"]

    out: List[str] = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append('<svg xmlns="http://www.w3.org/2000/svg" '
               'width="%g" height="%g" viewBox="0 0 %g %g">' % (W, H, W, H))
    out.append('<!-- 可编辑分层示意图：字体统一由下方 :root 的 --diagram-font 控制，')
    out.append('     改一行即可全局换字体；或重生成时加 --font-family "字体名"。 -->')
    out.append('<defs>')
    out.append('<style>')
    out.append(':root { --diagram-font: %s; }' % escape(ff))
    out.append('text { font-family: var(--diagram-font); }')
    out.append('.layer-entity-label { font-weight: 600; }')
    out.append('.layer-title-text { font-weight: 700; }')
    out.append('</style>')
    out.append(_markers_defs())
    out.append('</defs>')

    # 背景
    out.append('<g id="layer-background">')
    out.append('<rect x="0" y="0" width="%g" height="%g" fill="#ffffff"/>' % (W, H))
    out.append('</g>')

    # 标题
    if geometry["title"]:
        out.append('<g id="layer-title">')
        out.append('<text class="layer-title-text" x="%g" y="%g" font-size="%g" '
                   'text-anchor="middle" fill="#111111">%s</text>'
                   % (W / 2.0, 17.0, tfs, escape(geometry["title"])))
        out.append('</g>')

    # 容器（包含关系 → 盒子，而不是并排）
    out.append('<g id="layer-containers">')
    for c in geometry["containers"]:
        out.append('<rect x="%g" y="%g" width="%g" height="%g" rx="10" '
                   'fill="#eef1f5" stroke="#9aa5b1" stroke-width="1.1"/>'
                   % (c["x"], c["y"], c["w"], c["h"]))
        out.append('<text class="layer-container-label" x="%g" y="%g" font-size="%g" '
                   'fill="#44506a">%s</text>'
                   % (c["x"] + 8.0, c["y"] + 14.0, efs, escape(c["label"])))
    out.append('</g>')

    # 关系连线（先画，让节点盖在线头之上）
    out.append('<g id="layer-relationships" fill="none" stroke="%s">' % EDGE_STROKE)
    for e in geometry["edges"]:
        style = e["style"]
        dash = EDGE_DASH.get(style)
        dash_attr = (' stroke-dasharray="%s"' % dash) if dash else ""
        marker = e["marker"]
        marker_end = ' marker-end="url(#mrk-%s)"' % marker if marker != "none" else ""
        sw = "1.6"
        path_d = "M " + " L ".join("%g %g" % (x, y) for x, y in e["points"])
        out.append('<path d="%s" stroke-width="%s"%s%s data-edge="%s"/>'
                   % (path_d, sw, dash_attr, marker_end, escape(e["id"], {'"': "&quot;"})))
    out.append('</g>')

    # 关系标签
    out.append('<g id="layer-relation-labels">')
    for e in geometry["edges"]:
        if e["label"]:
            pts = e["points"]
            mx = (pts[0][0] + pts[-1][0]) / 2.0
            my = (pts[0][1] + pts[-1][1]) / 2.0
            out.append('<text class="layer-relation-label" x="%g" y="%g" font-size="%g" '
                       'text-anchor="middle" fill="%s">%s</text>'
                       % (mx, my - 3.0, efs, "#333333", escape(e["label"])))
    out.append('</g>')

    # 实体节点（圆角矩形按类别色填充，边框同色；文字用自适应深浅）
    out.append('<g id="layer-entities">')
    for n in geometry["nodes"]:
        color = n["color"] or "#d9d9d9"
        lum = _luminance(color)
        txt = "#ffffff" if lum < 140 else "#111111"
        if n["shape"] == "ellipse":
            out.append('<ellipse cx="%g" cy="%g" rx="%g" ry="%g" fill="%s" stroke="%s" '
                       'stroke-width="1.2" data-node="%s"/>'
                       % (n["x"] + n["w"] / 2.0, n["y"] + n["h"] / 2.0,
                          n["w"] / 2.0, n["h"] / 2.0, color, color,
                          escape(n["id"], {'"': "&quot;"})))
        else:
            out.append('<rect x="%g" y="%g" width="%g" height="%g" rx="%g" fill="%s" '
                       'stroke="%s" stroke-width="1.2" data-node="%s"/>'
                       % (n["x"], n["y"], n["w"], n["h"], NODE_RADIUS, color, color,
                          escape(n["id"], {'"': "&quot;"})))
    out.append('</g>')

    # 实体标签（独立层，文字可编辑）
    out.append('<g id="layer-entity-labels">')
    for n in geometry["nodes"]:
        color = n["color"] or "#d9d9d9"
        lum = _luminance(color)
        txt = "#ffffff" if lum < 140 else "#111111"
        cx = n["x"] + n["w"] / 2.0
        cy = n["y"] + n["h"] / 2.0
        out.append(_text_for_node(n["label"], cx, cy, n["h"], nfs, txt, n["id"]))
    out.append('</g>')

    # 图例（色块 + 文字，颜色与节点 fill 完全一致）
    out.append('<g id="layer-legend">')
    for g in geometry["legend"]:
        lx, ly = g["x"], g["y"]
        out.append('<rect x="%g" y="%g" width="%g" height="%g" rx="3" fill="%s" '
                   'stroke="#bbbbbb" stroke-width="0.6" data-category="%s"/>'
                   % (lx, ly, 14.0, 14.0, g["color"], escape(str(g["category"]), {'"': "&quot;"})))
        out.append('<text class="layer-legend-text" x="%g" y="%g" font-size="%g" '
                   'fill="#1a1a1a">%s</text>'
                   % (lx + 20.0, ly + 11.5, lfs, escape(str(g["label"]))))
    out.append('</g>')

    out.append('</svg>')
    return "\n".join(out) + "\n"


def write_svg(geometry: Dict[str, Any], path: str) -> int:
    svg = emit_svg(geometry)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(svg)
    return len(svg)