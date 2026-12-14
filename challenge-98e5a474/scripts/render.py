# -*- coding: utf-8 -*-
"""PNG / PDF 渲染（matplotlib）。与 svg_emit 消费同一份几何，保证三份产物坐标一致。

渲染要点：
  - 坐标单位按「点」处理（几何里的 1 单位 = 1 pt）：figure 尺寸 = 画布/72 inch，
    PNG 用 dpi 控制分辨率，PDF 是矢量（文字保持可选中，不是位图）；
  - y 轴翻转使 top-left 原点与 SVG 一致；
  - CJK 标签：先探测可用中文字体并注册，找不到就退回 DejaVu 并把提示写进
    返回的 warnings（由调用方落进 result.json 的 uncertainty，诚实标注）。

matplotlib 缺失时本模块返回 (False, ["..."]，不抛异常)，调用方降级为「只有 SVG」，
并在 result.json 里如实说明——绝不假装渲染成功。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

HEAD_ARROW = 9.0
BAR_LEN = 11.0

_CJK_CANDIDATES = [
    "Noto Sans CJK SC", "Noto Sans CJK", "WenQuanYi Zen Hei", "WenQuanYi Micro Hei",
    "Source Han Sans SC", "Source Han Sans CN", "Microsoft YaHei", "SimHei",
    "PingFang SC", "Heiti SC", "Droid Sans Fallback", "AR PL UMing CN",
]


def _has_cjk(texts: List[str]) -> bool:
    for t in texts:
        for ch in t:
            if ord(ch) > 0x2E80:
                return True
    return False


def _register_cjk_font() -> bool:
    """如果能找到覆盖 CJK 的字体就注册并返回 True；否则 False。"""
    try:
        from matplotlib import font_manager
    except Exception:
        return False
    found = None
    for f in font_manager.fontManager.ttflist:
        if any(c.lower() in f.name.lower() for c in _CJK_CANDIDATES):
            found = f.name
            break
    if not found:
        from matplotlib import rcParams
        rcParams["font.sans-serif"] = ["DejaVu Sans"]
        rcParams["axes.unicode_minus"] = False
        return False
    from matplotlib import rcParams
    rcParams["font.sans-serif"] = [found, "DejaVu Sans"]
    rcParams["axes.unicode_minus"] = False
    return True


def _edge_style(style: str):
    import matplotlib.lines as mlines
    return {"dashed": (0, (5, 4)), "dotted": (0, (2, 3)), "solid": "solid"}.get(style, "solid")


def _draw_head(ax, tip: Tuple[float, float], prev: Tuple[float, float], marker: str, color: str):
    ang = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
    from matplotlib.patches import Polygon, Circle
    if marker == "arrow":
        # 实心三角
        p0 = (tip[0] - HEAD_ARROW * math.cos(ang), tip[1] - HEAD_ARROW * math.sin(ang))
        s = HEAD_ARROW * 0.62
        p1 = (p0[0] - s * math.sin(ang), p0[1] + s * math.cos(ang))
        p2 = (p0[0] + s * math.sin(ang), p0[1] - s * math.cos(ang))
        ax.add_patch(Polygon([tip, p1, p2], closed=True, facecolor=color, edgecolor=color, zorder=5))
    elif marker == "open":
        from matplotlib.patches import Polygon
        p0 = (tip[0] - HEAD_ARROW * math.cos(ang), tip[1] - HEAD_ARROW * math.sin(ang))
        s = HEAD_ARROW * 0.62
        p1 = (p0[0] - s * math.sin(ang), p0[1] + s * math.cos(ang))
        p2 = (p0[0] + s * math.sin(ang), p0[1] - s * math.cos(ang))
        ax.add_patch(Polygon([tip, p1, p2], closed=True, fill=False, edgecolor=color, lw=1.6, zorder=5))
    elif marker == "bar":
        # 横杠 ⊣（抑制）：在尖端画一条与走向垂直的短杠
        dx = BAR_LEN / 2.0 * math.sin(ang)
        dy = BAR_LEN / 2.0 * math.cos(ang)
        ax.plot([tip[0] - dx, tip[0] + dx], [tip[1] + dy, tip[1] - dy], color=color, lw=2.4, zorder=5)
    elif marker == "diamond":
        from matplotlib.patches import Polygon
        s = HEAD_ARROW * 0.66
        p_tip = tip
        p_in = (tip[0] - HEAD_ARROW * math.cos(ang), tip[1] - HEAD_ARROW * math.sin(ang))
        p_a = (p_in[0] - s * math.sin(ang), p_in[1] + s * math.cos(ang))
        p_b = (p_in[0] + s * math.sin(ang), p_in[1] - s * math.cos(ang))
        ax.add_patch(Polygon([p_tip, p_a, p_in, p_b], closed=True, facecolor=color, edgecolor=color, zorder=5))
    elif marker == "none":
        ax.add_patch(Circle(prev, 1.8, facecolor=color, edgecolor=color, zorder=5))


def _reportlab_cjk_available() -> bool:
    try:
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont  # noqa: F401
        return True
    except Exception:
        return False


def _rl_draw_head(c, tip, prev, marker, hexcolor):
    """reportlab 箭头（与 matplotlib/SVG 同语义：arrow/bar/open/diamond/none）。"""
    from reportlab.lib.colors import HexColor
    ang = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
    c.setFillColor(HexColor(hexcolor))
    c.setStrokeColor(HexColor(hexcolor))
    c.setLineWidth(1.6)
    if marker == "arrow":
        p0 = (tip[0] - HEAD_ARROW * math.cos(ang), tip[1] - HEAD_ARROW * math.sin(ang))
        s = HEAD_ARROW * 0.62
        p1 = (p0[0] - s * math.sin(ang), p0[1] + s * math.cos(ang))
        p2 = (p0[0] + s * math.sin(ang), p0[1] - s * math.cos(ang))
        _p = c.beginPath()
        _p.moveTo(tip[0], tip[1]); _p.lineTo(p1[0], p1[1]); _p.lineTo(p2[0], p2[1]); _p.close()
        c.drawPath(_p, fill=1, stroke=1)
    elif marker == "open":
        p0 = (tip[0] - HEAD_ARROW * math.cos(ang), tip[1] - HEAD_ARROW * math.sin(ang))
        s = HEAD_ARROW * 0.62
        p1 = (p0[0] - s * math.sin(ang), p0[1] + s * math.cos(ang))
        p2 = (p0[0] + s * math.sin(ang), p0[1] - s * math.cos(ang))
        _p = c.beginPath()
        _p.moveTo(tip[0], tip[1]); _p.lineTo(p1[0], p1[1]); _p.lineTo(p2[0], p2[1]); _p.close()
        c.drawPath(_p, fill=0, stroke=1)
    elif marker == "bar":
        dx = BAR_LEN / 2.0 * math.sin(ang)
        dy = BAR_LEN / 2.0 * math.cos(ang)
        c.setLineWidth(2.4)
        c.line(tip[0] - dx, tip[1] + dy, tip[0] + dx, tip[1] - dy)
    elif marker == "diamond":
        s = HEAD_ARROW * 0.66
        p_tip = tip
        p_in = (tip[0] - HEAD_ARROW * math.cos(ang), tip[1] - HEAD_ARROW * math.sin(ang))
        p_a = (p_in[0] - s * math.sin(ang), p_in[1] + s * math.cos(ang))
        p_b = (p_in[0] + s * math.sin(ang), p_in[1] - s * math.cos(ang))
        _p = c.beginPath()
        _p.moveTo(p_tip[0], p_tip[1]); _p.lineTo(p_a[0], p_a[1])
        _p.lineTo(p_in[0], p_in[1]); _p.lineTo(p_b[0], p_b[1]); _p.close()
        c.drawPath(_p, fill=1, stroke=1)
    elif marker == "none":
        c.circle(prev[0], prev[1], 1.8, fill=1, stroke=0)


def _render_pdf_reportlab(geometry: Dict[str, Any], out_pdf: str) -> List[str]:
    """用 reportlab 渲染矢量 PDF；中文走 STSong-Light CID 字体（免嵌入、查看器兜底）。

    仅在中文字体缺失时才走这条路（与 matplotlib PDF 二选一）。坐标：几何用 top-left 原点，
    reportlab 用 bottom-left，故 y 翻转为 H-y。
    """
    warnings: List[str] = []
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont

    W = geometry["canvas"]["w"]
    H = geometry["canvas"]["h"]
    nfs = geometry["node_font_size"]
    efs = geometry["edge_font_size"]
    tfs = geometry["title_font_size"]
    lfs = geometry["legend_font_size"]

    all_text = [geometry["title"]] + [n["label"] for n in geometry["nodes"]]
    all_text += [e["label"] for e in geometry["edges"] if e["label"]]
    all_text += [c["label"] for c in geometry["containers"]]
    all_text += [str(g["label"]) for g in geometry["legend"]]
    has_cjk = _has_cjk(all_text)

    font_name = "Helvetica"
    if has_cjk:
        try:
            pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
            font_name = "STSong-Light"
        except Exception as exc:  # noqa: BLE001
            warnings.append("reportlab STSong-Light 注册失败，中文字体退化：%s" % exc)

    c = rl_canvas.Canvas(out_pdf, pagesize=(W, H))

    def _y(y):  # top-left → reportlab bottom-left
        return H - y

    c.setFillColor(HexColor("#ffffff"))
    c.rect(0, 0, W, H, fill=1, stroke=0)

    # 容器
    for cc in geometry["containers"]:
        x, y = cc["x"], _y(cc["y"] + cc["h"])
        c.setFillColor(HexColor("#eef1f5"))
        c.setStrokeColor(HexColor("#9aa5b1"))
        c.setLineWidth(1.1)
        c.roundRect(x, y, cc["w"], cc["h"], 10, fill=1, stroke=1)
        c.setFillColor(HexColor("#44506a"))
        c.setFont(font_name, efs)
        c.drawString(x + 8.0, y + cc["h"] - 14.0, cc["label"])

    # 关系连线 + 箭头
    edge_color = "#444444"
    for e in geometry["edges"]:
        pts = [(p[0], _y(p[1])) for p in e["points"]]
        c.setStrokeColor(HexColor(edge_color))
        c.setFillColor(HexColor(edge_color))
        c.setLineWidth(1.6)
        if e["style"] == "dashed":
            c.setDash(5, 4)
        elif e["style"] == "dotted":
            c.setDash(2, 3)
        else:
            c.setDash()
        p = c.beginPath()
        p.moveTo(pts[0][0], pts[0][1])
        for x, y in pts[1:]:
            p.lineTo(x, y)
        c.drawPath(p, stroke=1, fill=0)
        c.setDash()
        if len(pts) >= 2:
            _rl_draw_head(c, pts[-1], pts[-2], e["marker"], edge_color)

    # 关系标签
    for e in geometry["edges"]:
        if e["label"]:
            pts = e["points"]
            mx = (pts[0][0] + pts[-1][0]) / 2.0
            my = (pts[0][1] + pts[-1][1]) / 2.0
            c.setFillColor(HexColor("#333333"))
            c.setFont(font_name, efs)
            c.drawCentredString(mx, _y(my) - 3.0, e["label"])

    # 实体节点
    for n in geometry["nodes"]:
        color = n["color"] or "#d9d9d9"
        lum = 0.299 * int(color[1:3], 16) + 0.587 * int(color[3:5], 16) + 0.114 * int(color[5:7], 16) \
            if len(color) == 7 and color[0] == "#" else 200
        txt = HexColor("#ffffff") if lum < 140 else HexColor("#111111")
        cx = n["x"] + n["w"] / 2.0
        by = _y(n["y"] + n["h"])
        c.setFillColor(HexColor(color))
        c.setStrokeColor(HexColor(color))
        c.setLineWidth(1.2)
        if n["shape"] == "ellipse":
            c.ellipse(n["x"], by, n["x"] + n["w"], by + n["h"], fill=1, stroke=1)
        else:
            c.roundRect(n["x"], by, n["w"], n["h"], 8, fill=1, stroke=1)
        c.setFillColor(txt)
        c.setFont(font_name, nfs)
        lines = str(n["label"]).split("\n")
        line_h = n["h"] / max(len(lines), 1)
        cy = _y(n["y"] + n["h"] / 2.0)
        start_cy = cy + (len(lines) - 1) * line_h / 2.0
        for i, ln in enumerate(lines):
            c.drawCentredString(cx, start_cy - i * line_h + nfs * 0.32, ln)

    # 标题
    if geometry["title"]:
        c.setFillColor(HexColor("#111111"))
        title_font = font_name + "-Bold" if font_name == "Helvetica" else font_name
        c.setFont(title_font, tfs)
        c.drawCentredString(W / 2.0, _y(17.0), geometry["title"])

    # 图例
    for g in geometry["legend"]:
        lx, ly = g["x"], _y(g["y"] + 14.0)
        c.setFillColor(HexColor(g["color"]))
        c.setStrokeColor(HexColor("#bbbbbb"))
        c.setLineWidth(0.6)
        c.roundRect(lx, ly, 14.0, 14.0, 3, fill=1, stroke=1)
        c.setFillColor(HexColor("#1a1a1a"))
        c.setFont(font_name, lfs)
        c.drawString(lx + 20.0, ly + 4.0, str(g["label"]))

    try:
        c.save()
    except Exception as exc:  # noqa: BLE001
        warnings.append("reportlab PDF 导出失败：%s" % exc)
    return warnings


def render_png_pdf(geometry: Dict[str, Any], out_png: str, out_pdf: str, dpi: int = 300) -> Tuple[bool, List[str]]:
    warnings: List[str] = []
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as exc:  # noqa: BLE001
        return False, ["matplotlib 不可用，无法导出 PNG/PDF：%s" % type(exc).__name__]

    W = geometry["canvas"]["w"]
    H = geometry["canvas"]["h"]
    nfs = geometry["node_font_size"]
    efs = geometry["edge_font_size"]
    tfs = geometry["title_font_size"]
    lfs = geometry["legend_font_size"]

    all_text = [geometry["title"]] + [n["label"] for n in geometry["nodes"]]
    all_text += [e["label"] for e in geometry["edges"] if e["label"]]
    all_text += [c["label"] for c in geometry["containers"]]
    all_text += [str(g["label"]) for g in geometry["legend"]]
    has_cjk = _has_cjk(all_text)
    cjk_ok = True if not has_cjk else _register_cjk_font()
    pdf_via_reportlab = False
    if has_cjk and not cjk_ok:
        # PNG 无 TTF 必豆腐块（诚实标注）；PDF 改走 reportlab STSong-Light CID 字体（免嵌入）
        warnings.append("图中含中文但本机无 CJK 字体：PNG 预览里汉字会显示为方框（已诚实标注），"
                        "PDF 改用 reportlab 内置 STSong-Light 字体（由查看器内置字体渲染，可正常显示；"
                        "SVG 为可编辑源不受影响）")
        if _reportlab_cjk_available():
            pdf_via_reportlab = True
        else:
            warnings.append("reportlab 不可用，中文 PDF 回退 matplotlib（汉字会显示方框）")

    fig, ax = plt.subplots(figsize=(W / 72.0, H / 72.0), dpi=72)
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)  # top-left 原点，与 SVG 一致
    ax.axis("off")

    # 容器
    from matplotlib.patches import FancyBboxPatch
    for c in geometry["containers"]:
        ax.add_patch(FancyBboxPatch((c["x"], c["y"]), c["w"], c["h"],
                                    boxstyle="round,pad=0,rounding_size=10",
                                    facecolor="#eef1f5", edgecolor="#9aa5b1", linewidth=1.1, zorder=1))
        ax.text(c["x"] + 8.0, c["y"] + 14.0, c["label"], fontsize=efs,
                color="#44506a", va="top", ha="left", zorder=2)

    # 关系连线 + 箭头
    edge_color = "#444444"
    for e in geometry["edges"]:
        pts = e["points"]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.plot(xs, ys, color=edge_color, linewidth=1.6,
                linestyle=_edge_style(e["style"]), zorder=1, solid_capstyle="round")
        if len(pts) >= 2:
            _draw_head(ax, pts[-1], pts[-2], e["marker"], edge_color)

    # 关系标签
    for e in geometry["edges"]:
        if e["label"]:
            pts = e["points"]
            mx = (pts[0][0] + pts[-1][0]) / 2.0
            my = (pts[0][1] + pts[-1][1]) / 2.0
            ax.text(mx, my - 3.0, e["label"], fontsize=efs, color="#333333",
                    ha="center", va="center", zorder=4)

    # 实体节点
    for n in geometry["nodes"]:
        color = n["color"] or "#d9d9d9"
        lum = 0.299 * int(color[1:3], 16) + 0.587 * int(color[3:5], 16) + 0.114 * int(color[5:7], 16) \
            if len(color) == 7 and color[0] == "#" else 200
        txt = "#ffffff" if lum < 140 else "#111111"
        cx = n["x"] + n["w"] / 2.0
        cy = n["y"] + n["h"] / 2.0
        if n["shape"] == "ellipse":
            from matplotlib.patches import Ellipse
            ax.add_patch(Ellipse((cx, cy), n["w"], n["h"], facecolor=color,
                                 edgecolor=color, linewidth=1.2, zorder=3))
        else:
            ax.add_patch(FancyBboxPatch((n["x"], n["y"]), n["w"], n["h"],
                                        boxstyle="round,pad=0,rounding_size=8",
                                        facecolor=color, edgecolor=color, linewidth=1.2, zorder=3))
        ax.text(cx, cy, n["label"], fontsize=nfs, color=txt, ha="center",
                va="center", zorder=4, linespacing=1.4)

    # 标题
    if geometry["title"]:
        ax.text(W / 2.0, 17.0, geometry["title"], fontsize=tfs, color="#111111",
                ha="center", va="center", zorder=6, fontweight="bold")

    # 图例
    for g in geometry["legend"]:
        from matplotlib.patches import FancyBboxPatch
        ax.add_patch(FancyBboxPatch((g["x"], g["y"]), 14.0, 14.0,
                                    boxstyle="round,pad=0,rounding_size=3",
                                    facecolor=g["color"], edgecolor="#bbbbbb", linewidth=0.6, zorder=6))
        ax.text(g["x"] + 20.0, g["y"] + 11.5, str(g["label"]), fontsize=lfs,
                color="#1a1a1a", ha="left", va="center", zorder=6)

    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    ok = True
    try:
        fig.savefig(out_png, dpi=dpi, facecolor="white", bbox_inches="tight", pad_inches=0.02)
    except Exception as exc:  # noqa: BLE001
        ok = False
        warnings.append("PNG 导出失败：%s" % exc)
    try:
        if pdf_via_reportlab:
            _render_pdf_reportlab(geometry, out_pdf)
        else:
            fig.savefig(out_pdf, facecolor="white")
    except Exception as exc:  # noqa: BLE001
        ok = False
        warnings.append("PDF 导出失败：%s" % exc)
    plt.close(fig)
    return ok, warnings