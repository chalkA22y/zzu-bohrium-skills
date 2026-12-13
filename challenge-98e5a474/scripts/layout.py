# -*- coding: utf-8 -*-
"""确定性布局：把「实体 + 关系」规格变成带坐标的几何（节点框、边折线、容器框、图例框）。

同一份 spec 永远产出同一份几何（无随机、无时间戳、无 hash-salt），这是
「重复运行结果稳定」的构造性保证。布局只依赖 spec 的词表与网络结构，不做语义猜测。

布局方式：
  - 有向关系（箭头/横杠/空心/菱形）决定节点的「层」（最长路径层化，先 DFS 断环）；
  - left-right（默认）下层号沿 x 递增；top-down 下层号沿 y 递增；
  - 容器 = 成员节点外接框的圆角矩形（视觉上「包含」，而不是并排）；
  - 图例 = 按实体的类别首次出现顺序取色（颜色 = 类别编号 → 色板确定性映射）。
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

import vocab

FONT_DEFAULT = "DejaVu Sans, Noto Sans CJK SC, Microsoft YaHei, sans-serif"
NODE_FONT_SIZE = 13.0
EDGE_FONT_SIZE = 11.0
TITLE_FONT_SIZE = 15.0
LEGEND_FONT_SIZE = 11.0
NODE_MIN_W = 56.0
NODE_H_PER_LINE = 34.0
NODE_PAD_Y = 8.0
COL_GAP = 46.0
ROW_GAP = 26.0
MARGIN = 24.0
CONTAINER_PAD = 18.0
LEGEND_GAP = 10.0
LEGEND_SWATCH = 14.0


def _disp_width(s: str, per_ascii: float = 0.62, per_cjk: float = 1.12) -> float:
    """近似文本显示宽度（字号倍数）：CJK 按全宽、ASCII 按半宽。"""
    w = 0.0
    for ch in s:
        w += per_cjk if ord(ch) > 0x2E80 else per_ascii
    return w


def _det_hash(s: str, mod: int) -> int:
    """确定性散列（跨进程稳定，无 hash-salt）。仅用于未知类别的兜底配色。"""
    h = 0
    for ch in s:
        h = (h * 131 + ord(ch)) & 0x7FFFFFFF
    return h % mod


def node_size(label: str) -> Tuple[float, float]:
    lines = str(label).split("\n")
    max_w = NODE_MIN_W
    for ln in lines:
        w = _disp_width(ln) * NODE_FONT_SIZE + 28.0
        max_w = max(max_w, w)
    h = len(lines) * NODE_H_PER_LINE + NODE_PAD_Y
    return max_w, h


def _assign_levels(node_ids: List[str], directed: List[Tuple[str, str]]) -> Tuple[Dict[str, int], set]:
    """最长路径层化（DFS 断环）。返回 (level, back_edges)。"""
    adj: Dict[str, List[str]] = {n: [] for n in node_ids}
    for f, t in directed:
        if f in adj and t in adj:
            adj[f].append(t)

    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in node_ids}
    back: set = set()

    def dfs(u):
        color[u] = GRAY
        for v in adj[u]:
            if color[v] == GRAY:
                back.add((u, v))
            elif color[v] == WHITE:
                dfs(v)
        color[u] = BLACK

    for n in node_ids:
        if color[n] == WHITE:
            dfs(n)

    level = {n: 0 for n in node_ids}
    for _ in range(len(node_ids) + 5):
        changed = False
        for n in node_ids:
            for v in adj[n]:
                if (n, v) in back:
                    continue
                if level[v] < level[n] + 1:
                    level[v] = level[n] + 1
                    changed = True
        if not changed:
            break
    return level, back


def compute_layout(validation: Dict[str, Any], font_family: str = "") -> Dict[str, Any]:
    """从校验结果计算几何。"""
    spec = validation["spec"]
    orientation = "top-down" if spec.get("orientation") == "top-down" else "left-right"
    scheme = spec.get("diagram_type", "relationship_schematic")
    ent_by_id = validation["ent_by_id"]
    node_ids = validation["entity_ids"]
    entity_types = validation["entity_types"]

    title = spec.get("title", "")
    ff = (font_family or spec.get("font_family") or FONT_DEFAULT).strip()

    # 颜色单一真相源：显式图例色优先，否则按类别首次出现顺序取色板。
    legend_spec = spec.get("legend") or []
    cat_color: Dict[str, str] = {}
    for it in legend_spec:
        if isinstance(it, dict) and it.get("category") and it.get("color"):
            cat_color[str(it["category"])] = str(it["color"])

    def _color_for_category(category: str) -> str:
        if category in cat_color:
            return cat_color[category]
        if category in entity_types:
            return vocab.color_for(entity_types.index(category))
        return vocab.color_for(_det_hash(str(category), len(vocab.PALETTE)))

    # 关系：从受控词表判方向与 marker
    directed: List[Tuple[str, str]] = []
    edges: List[Dict[str, Any]] = []
    for r in spec["relations"]:
        f, t = r.get("from"), r.get("to")
        if f not in ent_by_id or t not in ent_by_id:
            continue  # 已在校验层报错；渲染层跳过坏边
        sem = vocab.semantics_of(r.get("type"))
        if sem is None:
            continue
        edges.append({
            "id": r.get("id"), "from": f, "to": t,
            "marker": sem["marker"], "style": sem["style"],
            "direction": sem["direction"], "label": r.get("label", ""),
        })
        if sem["direction"] == "forward":
            directed.append((f, t))

    level, back = _assign_levels(node_ids, directed)

    sizes = {n: node_size(ent_by_id[n].get("label", n)) for n in node_ids}
    col_nodes: Dict[int, List[str]] = {}
    for n in node_ids:
        col_nodes.setdefault(level[n], []).append(n)

    max_level = max(level.values()) if level else 0
    col_w: Dict[int, float] = {lv: max(sizes[n][0] for n in ns) for lv, ns in col_nodes.items()}

    # 列起点（水平方向累进）
    x_of_level: Dict[int, float] = {}
    cursor = MARGIN
    for lv in range(max_level + 1):
        if lv in col_nodes:
            x_of_level[lv] = cursor
            cursor += col_w[lv] + COL_GAP
        else:
            x_of_level[lv] = cursor
    total_w = cursor - COL_GAP + MARGIN

    row_heights: Dict[int, float] = {}
    for lv, ns in col_nodes.items():
        row_heights[lv] = sum(sizes[n][1] for n in ns) + ROW_GAP * (len(ns) - 1)
    max_col_h = max(row_heights.values()) if row_heights else 0.0

    pos: Dict[str, Tuple[float, float]] = {}
    for lv in range(max_level + 1):
        ns = col_nodes.get(lv, [])
        if not ns:
            continue
        y = MARGIN + (max_col_h - row_heights[lv]) / 2.0
        for n in ns:
            w, h = sizes[n]
            pos[n] = (x_of_level[lv], y)
            y += h + ROW_GAP

    total_h = max_col_h + 2 * MARGIN

    nodes_geom = []
    for n in node_ids:
        x, y = pos[n]
        w, h = sizes[n]
        t = ent_by_id[n].get("type")
        color = _color_for_category(t) if t else None
        nodes_geom.append({
            "id": n, "x": x, "y": y, "w": w, "h": h,
            "label": ent_by_id[n].get("label", n),
            "type": t, "color": color,
            "shape": ent_by_id[n].get("shape", "rect"),
            "container": ent_by_id[n].get("container"),
            "source": ent_by_id[n].get("source"),
        })

    edge_geom = []
    for e in edges:
        f, t = e["from"], e["to"]
        sx, sy = pos[f]
        tx, ty = pos[t]
        sw, sh = sizes[f]
        tw, th = sizes[t]
        if orientation == "left-right":
            # 前向边：源右缘中点 → 目标左缘中点（正交折线，箭头落在目标边界上）
            if tx > sx:  # 目标在源右侧
                x1, y1 = sx + sw, sy + sh / 2.0
                x2, y2 = tx, ty + th / 2.0
                midx = (x1 + x2) / 2.0
                pts = [(x1, y1), (midx, y1), (midx, y2), (x2, y2)]
            else:
                # 反向/回边：从源顶部绕到目标顶部，箭头从上方落入目标
                arc = 22.0
                x2, y2 = tx + tw / 2.0, ty
                pts = [(sx + sw / 2.0, sy), (sx + sw / 2.0, sy - arc),
                       (tx + tw / 2.0, ty - arc), (x2, y2)]
        else:
            # 前向边：源下缘中点 → 目标上缘中点
            if ty > sy:  # 目标在源下方
                x1, y1 = sx + sw / 2.0, sy + sh
                x2, y2 = tx + tw / 2.0, ty
                midy = (y1 + y2) / 2.0
                pts = [(x1, y1), (x1, midy), (x2, midy), (x2, y2)]
            else:
                # 反向/回边：从源左侧绕到目标左侧
                arc = 22.0
                x2, y2 = tx, ty + th / 2.0
                pts = [(sx, sy + sh / 2.0), (sx - arc, sy + sh / 2.0),
                       (tx - arc, ty + th / 2.0), (x2, y2)]
        edge_geom.append({
            "id": e["id"], "from": f, "to": t,
            "points": pts, "marker": e["marker"], "style": e["style"],
            "label": e["label"], "target_xy": (x2, y2),
        })

    container_geom = []
    member_ids: Dict[str, List[str]] = {}
    for n in nodes_geom:
        if n.get("container"):
            member_ids.setdefault(n["container"], []).append(n["id"])
    container_label = {c.get("id"): c.get("label", c.get("id"))
                       for c in spec["containers"] if isinstance(c, dict) and c.get("id")}
    idx = {nid: i for i, nid in enumerate(node_ids)}
    for cid, members in member_ids.items():
        mgeom = [nodes_geom[idx[m]] for m in members]
        minx = min(g["x"] for g in mgeom) - CONTAINER_PAD
        miny = min(g["y"] for g in mgeom) - CONTAINER_PAD - 14.0
        maxx = max(g["x"] + g["w"] for g in mgeom) + CONTAINER_PAD
        maxy = max(g["y"] + g["h"] for g in mgeom) + CONTAINER_PAD
        container_geom.append({
            "id": cid, "x": minx, "y": miny, "w": maxx - minx, "h": maxy - miny,
            "label": container_label.get(cid, cid),
        })
        total_w = max(total_w, maxx + MARGIN)
        total_h = max(total_h, maxy + MARGIN)

    legend_spec = spec.get("legend") or []
    legend_geom = []
    if legend_spec:
        for it in legend_spec:
            legend_geom.append({
                "category": it.get("category"), "label": it.get("label", it.get("category")),
                "color": _color_for_category(str(it.get("category"))),
                "source": it.get("source"),
            })
    else:
        for t in entity_types:
            legend_geom.append({"category": t, "label": t,
                                "color": vocab.color_for(entity_types.index(t)), "source": None})

    if legend_geom:
        items = []
        lx = MARGIN
        ly = total_h + MARGIN
        max_lh = 0.0
        for it in legend_geom:
            w = LEGEND_SWATCH + 6.0 + _disp_width(str(it["label"])) * LEGEND_FONT_SIZE + LEGEND_GAP
            items.append((it, w, lx))
            lx += w + LEGEND_GAP
            max_lh = max(max_lh, LEGEND_SWATCH)
        # 若一行放不下，按可用宽度折行（简单版：保持单行，扩充画布宽）
        for it, w, lx0 in items:
            it["x"] = lx0
            it["y"] = ly
            it["w"] = w
        total_w = max(total_w, lx + MARGIN)
        total_h = ly + max_lh + MARGIN

    if title:
        title_off = 28.0
        for n in nodes_geom:
            n["y"] += title_off
        for e in edge_geom:
            e["points"] = [(x, y + title_off) for (x, y) in e["points"]]
        for c in container_geom:
            c["y"] += title_off
        for g in legend_geom:
            g["y"] += title_off
        total_h += title_off

    return {
        "canvas": {"w": total_w, "h": total_h},
        "orientation": orientation,
        "scheme": scheme,
        "title": title,
        "font_family": ff,
        "node_font_size": NODE_FONT_SIZE,
        "edge_font_size": EDGE_FONT_SIZE,
        "title_font_size": TITLE_FONT_SIZE,
        "legend_font_size": LEGEND_FONT_SIZE,
        "nodes": nodes_geom,
        "edges": edge_geom,
        "containers": container_geom,
        "legend": legend_geom,
        "ordered_categories": entity_types,
    }