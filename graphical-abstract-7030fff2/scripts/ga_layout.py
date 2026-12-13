#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic layout engine: graphical-abstract spec -> drawing primitives.

The layout is a fixed 4-panel left-to-right reading path
(Problem/Question -> Method/Mechanism -> Results -> Conclusion) that matches the
rubric's "问题→方法→结果→结论" order. Inside each panel the items stack
top-to-bottom; arrows encode temporal / causal flow (left-to-right between
panels, top-to-bottom within a panel, and labelled directed arrows for
entity->entity relations). A bar chart encodes the `data_series` numbers when
present. Everything is placed by closed-form arithmetic, so the same spec always
produces the same geometry (no randomness, no wall-clock).
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from ga_core import (
    COLOR_CYCLE, DEFAULT_HEIGHT, DEFAULT_WIDTH,
    PANEL_BG_COLORS, PANEL_HEADER_COLORS, PANEL_TITLES,
    P, PALETTE, combine_val_unit, text_width, wrap_text,
)

# layout constants
MARGIN = 48
TITLE_BAND = 64
PANEL_GAP = 24
HEADER_H = 44
PAD = 14
LEGEND_H = 60
ARROW_COLOR = "#555555"
SLOT_GAP = 10
LINE_H_FACTOR = 1.28
MAX_NODE_LINES = 2


def _wrap(s: str, size: float, max_w: float, max_lines: int = 3) -> Tuple[List[str], bool]:
    ws = wrap_text(s or "", size, max_w)
    if len(ws) > max_lines:
        trunc = ws[:max_lines]
        last = trunc[-1]
        ell = "\u2026"
        while len(last) > 1 and text_width(last + ell, size) > max_w:
            last = last[:-1]
        trunc[-1] = last + ell
        return trunc, True
    return ws, False


def add_rect(prims, layer, x, y, w, h, fill, pid="", data=None,
             stroke="", stroke_w=1.0, rx=8):
    prims.append(P("rect", layer=layer, pid=pid, x=x, y=y, w=w, h=h,
                   fill=fill, stroke=stroke, stroke_w=stroke_w, rx=rx,
                   data=data or {}))


def add_text(prims, layer, x, y, s, size, pid="", data=None, anchor="middle",
             bold=False, italic=False, fill=None):
    prims.append(P("text", layer=layer, pid=pid, x=x, y=y, s=s, size=size,
                   anchor=anchor, bold=bold, italic=italic,
                   fill=fill or PALETTE["ink"], data=data or {}))


def add_arrow(prims, layer, x1, y1, x2, y2, pid="", data=None,
              color=ARROW_COLOR, width=2.0, dash=None):
    prims.append(P("arrow", layer=layer, pid=pid, x=x1, y=y1, x2=x2, y2=y2,
                   stroke=color, stroke_w=width, dash=dash, data=data or {}))


def add_circle(prims, layer, cx, cy, r, fill, pid="", data=None, stroke=""):
    prims.append(P("circle", layer=layer, pid=pid, cx=cx, cy=cy, r=r,
                   fill=fill, stroke=stroke, data=data or {}))


def _has(d: Dict[str, Any], *keys) -> str:
    for k in keys:
        v = d.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def _fmt_finding(f_: Dict[str, Any]) -> str:
    return _has(f_, "label", "name") or "(finding)"


def _finding_badge(f_: Dict[str, Any]) -> str:
    val = _has(f_, "value")
    unit = _has(f_, "unit")
    return combine_val_unit(val, unit)


def build_layout(spec: Dict[str, Any], width: int = DEFAULT_WIDTH,
                 height: int = DEFAULT_HEIGHT) -> Tuple[List[P], Dict[str, Any]]:
    prims: List[P] = []
    warnings: List[str] = []

    W, H = float(width), float(height)

    # ---------------- background ----------------
    add_rect(prims, "background", 0, 0, W, H, PALETTE["bg"], pid="bg")

    # ---------------- title ----------------
    title = _has(spec, "title") or "Graphical Abstract"
    title_lines, _ = _wrap(title, 30, W - 2 * MARGIN, 2)
    ty = MARGIN + 10
    for i, ln in enumerate(title_lines):
        add_text(prims, "title", W / 2, ty + 14 + i * 36, ln, 30, pid="title",
                 anchor="middle", bold=True)

    # ---------------- panel geometry ----------------
    use_legend = bool(spec.get("data_series") or spec.get("entities"))
    legend_h = LEGEND_H if use_legend else 0
    panels_top = MARGIN + TITLE_BAND + 4
    panels_bottom = H - MARGIN - legend_h - 4
    panel_h = panels_bottom - panels_top
    panel_w = (W - 2 * MARGIN - 3 * PANEL_GAP) / 4
    panel_xs = [MARGIN + i * (panel_w + PANEL_GAP) for i in range(4)]

    rq = spec.get("research_question") or {}
    concl = spec.get("conclusion") or {}
    methods = spec.get("methods") or []
    findings = spec.get("findings") or []
    entities = spec.get("entities") or []
    relations = spec.get("relations") or []
    data_series = spec.get("data_series") or []

    # entity type -> colour (deterministic, insertion order)
    etype_colors: Dict[str, str] = {}
    for e in entities:
        t = (e.get("type") or "entity").strip()
        if t not in etype_colors:
            etype_colors[t] = COLOR_CYCLE[len(etype_colors) % len(COLOR_CYCLE)]

    entity_pos: Dict[str, Dict[str, float]] = {}  # id -> {"top","bottom","cx","cy","right","left"}

    panel_centers: List[Tuple[str, float, float]] = []

    for idx, pkind in enumerate(["problem", "method", "results", "conclusion"]):
        px = panel_xs[idx]
        py = panels_top
        hdr = PANEL_HEADER_COLORS[pkind]
        add_rect(prims, "panels", px, py, panel_w, HEADER_H, hdr,
                 pid=f"panel-{pkind}-header", rx=8)
        add_text(prims, "labels", px + panel_w / 2, py + HEADER_H / 2 + 6,
                 PANEL_TITLES[pkind], 17, pid=f"panel-{pkind}-title",
                 anchor="middle", bold=True, fill=PALETTE["white"])
        body_y = py + HEADER_H + PAD
        body_h = panel_h - HEADER_H - 2 * PAD
        body_w = panel_w - 2 * PAD
        body_cx = px + PAD + body_w / 2
        add_rect(prims, "panels", px, py + HEADER_H, panel_w,
                 panel_h - HEADER_H, PANEL_BG_COLORS[pkind],
                 pid=f"panel-{pkind}-body", rx=8)

        cy = body_y

        if pkind == "problem":
            cy = _render_textbox(prims, rq.get("text", ""), _has(rq, "source"),
                                 body_cx, cy, body_w, body_h, pid="rq",
                                 fill=PALETTE["white"], stroke=PALETTE["blue"],
                                 label="Question")
        elif pkind == "method":
            cy, _ = _render_method(prims, methods, entities, etype_colors,
                                   body_cx, cy, body_w, body_h, entity_pos,
                                   warnings)
        elif pkind == "results":
            cy = _render_results(prims, findings, body_cx, cy, body_w, body_h,
                                 warnings)
        elif pkind == "conclusion":
            cy = _render_textbox(prims, concl.get("text", ""), _has(concl, "source"),
                                 body_cx, cy, body_w, body_h, pid="concl",
                                 fill=PALETTE["white"], stroke=PALETTE["red"],
                                 label="Take-away")

        panel_centers.append((pkind, body_y + body_h / 2))

    # ---------------- inter-panel arrows (left -> right) ----------------
    names = ["problem", "method", "results", "conclusion"]
    for i in range(3):
        right_edge = panel_xs[i] + panel_w
        left_edge = panel_xs[i + 1]
        mid = panel_centers[i][1]
        add_arrow(prims, "relations", right_edge + 2, mid, left_edge - 2, mid,
                  pid=f"flow-{names[i]}-to-{names[i+1]}",
                  data={"kind": "flow", "direction": "left-to-right"})

    # ---------------- relation arrows (entities) ----------------
    n_rel_drawn = _render_entity_relations(prims, entities, relations, entity_pos)

    # ---------------- data chart (results panel) ----------------
    if data_series:
        _render_chart(prims, data_series, panel_xs[2], panels_top, panel_w, panel_h)

    # ---------------- legend ----------------
    if use_legend:
        _render_legend(prims, etype_colors, data_series, W, H)

    report = {
        "width": width, "height": height,
        "panels": 4,
        "has_chart": bool(data_series),
        "n_entities": len(entities),
        "n_relations": len(relations),
        "n_relations_drawn": n_rel_drawn,
        "n_methods": len(methods),
        "n_findings": len(findings),
        "n_data_series": len(data_series),
        "primitives": len(prims),
        "warnings": warnings,
    }
    return prims, report


# ---------------------------------------------------------------------------
# panel renderers
# ---------------------------------------------------------------------------

def _render_textbox(prims, text, source, cx, top, w, avail_h, pid, fill, stroke,
                    label):
    inner_pad = 12
    size = 15
    max_w = w - 2 * inner_pad
    lines, _ = _wrap(text or "(not stated)", size, max_w, 6)
    line_h = size * LINE_H_FACTOR
    box_h = inner_pad * 2 + len(lines) * line_h
    box_x = cx - w / 2
    add_rect(prims, "entities", box_x, top, w, box_h, fill, pid=pid,
             stroke=stroke, stroke_w=1.5, rx=10,
             data={"kind": pid, "source": source})
    add_text(prims, "labels", box_x + inner_pad, top - 7, label, 12,
             pid=f"{pid}-label", anchor="start", bold=True, fill=stroke)
    ty = top + inner_pad + size * 0.9
    for i, ln in enumerate(lines):
        add_text(prims, "labels", cx, ty + i * line_h, ln, size,
                 pid=f"{pid}-text-{i}", anchor="middle",
                 data={"kind": pid, "source": source})
    return top + box_h + SLOT_GAP


def _render_method(prims, methods, entities, etype_colors, cx, top, w, avail_h,
                   entity_pos, warnings):
    """Render methods (blue) and entities (typed colours) as stacked nodes."""
    y = top
    ids: List[Tuple[str, str, str, str, str]] = []
    for i, m in enumerate(methods):
        ids.append(("method", m.get("id") or f"m{i}", _has(m, "label", "name"),
                    _has(m, "source", ""), PALETTE["blue"]))
    for i, e in enumerate(entities):
        t = (e.get("type") or "entity").strip()
        ids.append(("entity", e.get("id") or f"e{i}", _has(e, "name", "label"),
                    _has(e, "source", ""), etype_colors.get(t, COLOR_CYCLE[0])))

    if not ids:
        ids.append(("method", "m0", "(no methods extracted)", "", PALETTE["blue"]))

    prev_method_bottom = None
    for (kind, iid, label, source, stroke) in ids:
        pos = _draw_node(prims, kind, iid, label, source, cx, y, w, stroke)
        if kind == "entity":
            entity_pos[iid] = pos
        if kind == "method":
            if prev_method_bottom is not None:
                add_arrow(prims, "relations", cx, prev_method_bottom,
                          cx, pos["top"], pid=f"seq-{iid}",
                          data={"kind": "flow", "direction": "down"})
            prev_method_bottom = pos["bottom"]
        y = pos["y_next"]
    return y, entity_pos


def _render_results(prims, findings, cx, top, w, avail_h, warnings):
    y = top
    if not findings:
        findings = [{"id": "f0", "label": "(no findings extracted)", "value": "",
                     "source": ""}]
    for i, f_ in enumerate(findings):
        lbl = _fmt_finding(f_)
        badge = _finding_badge(f_)
        pos = _draw_node(prims, "finding", f_.get("id") or f"f{i}", lbl,
                         _has(f_, "source", ""), cx, y, w, PALETTE["green"],
                         badge=badge)
        y = pos["y_next"]
    return y


def _draw_node(prims, kind, iid, label, source, cx, top, w, stroke,
               badge=""):
    size = 14
    inner_pad = 10
    max_w = w - 2 * inner_pad
    lines, _ = _wrap(label or "(empty)", size, max_w, MAX_NODE_LINES)
    line_h = size * LINE_H_FACTOR
    node_h = inner_pad * 2 + len(lines) * line_h
    if badge:
        node_h += 20
    node_x = cx - w / 2
    fill = PALETTE["white"]
    if kind == "entity":
        fill = _lighten(stroke)
    add_rect(prims, "entities", node_x, top, w, node_h, fill, pid=iid,
             stroke=stroke, stroke_w=1.6, rx=8,
             data={"kind": kind, "source": source})
    ty = top + inner_pad + size * 0.85
    for k, ln in enumerate(lines):
        add_text(prims, "labels", cx, ty + k * line_h, ln, size,
                 pid=f"{iid}-text-{k}", anchor="middle", bold=(kind == "entity"),
                 data={"kind": kind, "source": source})
    if badge:
        btxt = badge
        blen = text_width(btxt, 12) + 14
        bx = node_x + w - blen - 6
        by = top + node_h - 24
        add_rect(prims, "labels", bx, by, blen, 20, stroke, pid=f"{iid}-badge",
                 rx=4, data={"kind": kind, "source": source})
        add_text(prims, "labels", bx + blen / 2, by + 15, btxt, 12,
                 pid=f"{iid}-badge-text", anchor="middle", bold=True,
                 fill=PALETTE["white"])
    bottom = top + node_h
    return {"y_next": bottom + SLOT_GAP, "top": top, "bottom": bottom,
            "cy": (top + bottom) / 2, "cx": cx,
            "left": node_x, "right": node_x + w, "w": w}


def _render_entity_relations(prims, entities, relations, entity_pos):
    drawn = 0
    # ordered entity ids by vertical position, for adjacency detection
    ordered = sorted(entity_pos.keys(), key=lambda i: entity_pos[i]["top"])
    idx_of = {i: n for n, i in enumerate(ordered)}

    overlap_right_x = max((entity_pos[i]["right"] for i in entity_pos),
                          default=0)
    side_x = overlap_right_x + 26  # vertical rail just right of the stack

    for r in relations:
        fr = r.get("from")
        to = r.get("to")
        if fr not in entity_pos or to not in entity_pos:
            continue
        pf = entity_pos[fr]
        pt = entity_pos[to]
        rid = r.get("id") or f"rel-{fr}-{to}"
        rdata = {"kind": "relation", "rel_type": r.get("rel_type", ""),
                 "from": fr, "to": to, "source": r.get("source", "")}
        adjacent = (idx_of.get(to, -1) == idx_of.get(fr, -1) + 1 and
                    pt["cy"] >= pf["cy"])
        if adjacent:
            add_arrow(prims, "relations", pf["cx"], pf["bottom"] + 2,
                      pt["cx"], pt["top"] - 2, pid=rid, data=rdata)
            if r.get("rel_type"):
                add_text(prims, "labels", pf["cx"], (pf["bottom"] + pt["top"]) / 2,
                         r.get("rel_type", ""), 11, anchor="middle", italic=True,
                         fill=PALETTE["dark"], pid=f"{rid}-label",
                         data=rdata)
        else:
            # orthogonal side connector: out right -> vertical rail -> into target
            add_arrow(prims, "relations", pf["right"] + 2, pf["cy"],
                      side_x, pf["cy"], pid=f"{rid}-stub1", data=rdata)
            midy = (pf["cy"] + pt["cy"]) / 2
            add_arrow(prims, "relations", side_x - 1, pf["cy"], side_x - 1, pt["cy"],
                      pid=f"{rid}-rail", data=rdata, color=PALETTE["purple"],
                      dash="4,3")
            add_arrow(prims, "relations", side_x - 1, pt["cy"], pt["right"] + 2,
                      pt["cy"], pid=f"{rid}-stub2", data=rdata)
            if r.get("rel_type"):
                add_text(prims, "labels", side_x + 8, midy, r.get("rel_type", ""),
                         11, anchor="start", italic=True, fill=PALETTE["purple"],
                         pid=f"{rid}-label", data=rdata)
        drawn += 1
    return drawn


def _lighten(hex_color: str) -> str:
    """Return a light pastel version of a hex colour for node fill."""
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return "#FFFFFF"
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return "#FFFFFF"
    r = int(r + (255 - r) * 0.82)
    g = int(g + (255 - g) * 0.82)
    b = int(b + (255 - b) * 0.82)
    return f"#{r:02x}{g:02x}{b:02x}"


def _render_chart(prims, data_series, px, panels_top, panel_w, panel_h):
    body_y = panels_top + HEADER_H + PAD
    body_h = panel_h - HEADER_H - 2 * PAD
    chart_h = body_h * 0.40
    chart_top = body_y + body_h - chart_h - PAD
    chart_w = panel_w - 2 * PAD
    cx0 = px + PAD
    n = len(data_series)
    if n == 0:
        return
    nvals = max((len(ds.get("values") or []) for ds in data_series), default=0) or 1

    maxv = 0.0
    for ds in data_series:
        for v in (ds.get("values") or []):
            try:
                maxv = max(maxv, abs(float(v)))
            except (TypeError, ValueError):
                pass
    maxv = maxv if maxv > 0 else 1.0

    # baseline
    add_arrow(prims, "data", cx0, chart_top + chart_h, cx0 + chart_w,
              chart_top + chart_h, pid="chart-axis", color="#888888", width=1.4,
              data={"kind": "axis"})

    group_w = chart_w / nvals
    bar_gap = 4
    for gi in range(nvals):
        gx = cx0 + gi * group_w
        sub = group_w - 2 * bar_gap
        bw = sub / n
        for si, ds in enumerate(data_series):
            vals = ds.get("values") or []
            if gi >= len(vals):
                continue
            try:
                v = float(vals[gi])
            except (TypeError, ValueError):
                v = 0.0
            hbar = (abs(v) / maxv) * (chart_h - 8)
            bx = gx + bar_gap + si * bw
            by = chart_top + chart_h - hbar
            add_rect(prims, "data", bx, by, bw - 2, hbar,
                     COLOR_CYCLE[si % len(COLOR_CYCLE)],
                     pid=f"bar-{ds.get('id') or f'ds{si}'}-{gi}", rx=1,
                     data={"kind": "data", "series": _has(ds, "name", "label"),
                           "source": _has(ds, "source", ""), "value": v})
            add_text(prims, "labels", bx + (bw - 2) / 2, by - 4,
                     _num(v), 10.5, pid=f"bar-{ds.get('id') or f'ds{si}'}-{gi}-v",
                     anchor="middle", fill=PALETTE["dark"])


def _num(v: float) -> str:
    if v == int(v):
        return str(int(v))
    return f"{v:g}"


def _render_legend(prims, etype_colors, data_series, W, H):
    y = H - MARGIN - LEGEND_H / 2 + 6
    items: List[Tuple[str, str, str]] = []
    for t, c in sorted(etype_colors.items()):
        items.append((c, t, "entity-type"))
    for i, ds in enumerate(data_series):
        items.append((COLOR_CYCLE[i % len(COLOR_CYCLE)], _has(ds, "name", "label"), "data-series"))
    x = MARGIN
    for c, label, kind in items:
        add_rect(prims, "legend", x, y - 8, 16, 16, c, pid=f"legend-{label}",
                 rx=3, data={"kind": "legend", "label": label})
        add_text(prims, "legend", x + 22, y + 5, label, 13,
                 pid=f"legend-{label}-text", anchor="start")
        x += 22 + text_width(label, 13) + 26
        if x > W - MARGIN - 60:
            break