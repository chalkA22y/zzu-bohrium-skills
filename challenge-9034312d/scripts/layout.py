#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""布局引擎（layout.py）。

把 scene（节点 + 边）转换成带坐标的几何体：

1. 分层（ranked layout）：沿主流向做最长路径分层；「回流/循环」边不参与分层，
   所以主序列沿一个方向推进，回流边另外绕行，天然保证「上游下游清楚」。
2. 层内排序：barycenter 启发式减少交叉（图省事也不破坏正确性）。
3. 节点尺寸：按标签显示宽度折行估算，避免文字溢出框。
4. 连线路径：正交折线（lr 水平推进 / tb 竖直推进），回流边走远侧绕回。

输出是一个纯几何 dict，渲染层（render.py）据此画 SVG/PNG/PDF，三者一致。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from scene import node_kind, edge_kind, wrap_label, text_width

# ---- 几何常量（渲染层同样 import 这里，保证一致）----
FONT_SIZE = 14.0
LINE_HEIGHT = 19.0
PAD = 12.0
MIN_W = 64.0
MIN_H = 42.0
MAX_TEXT_W = 170.0
MARGIN = 50.0
LAYER_GAP = {"lr": 120.0, "tb": 100.0}
INTER_LAYER_GAP = 55.0   # 相邻层沿主轴的留白（动态布图用）
NODE_GAP = 26.0
ARROW = 9.0          # 箭头长度
RECYCLE_SPINE = 34.0  # 回流边沿远侧的留白


Box = Tuple[float, float, float, float]  # x, y, w, h


def _node_box(node: Dict[str, Any]) -> Box:
    kind = node_kind(node.get("kind"))
    # 菱形沿对角更宽，给它更大的最小宽高
    min_w = MIN_W if kind["shape"] != "diamond" else 96.0
    min_h = MIN_H if kind["shape"] != "diamond" else 64.0
    lines = wrap_label(node.get("label", ""), FONT_SIZE, MAX_TEXT_W)
    max_line = max((text_width(ln, FONT_SIZE) for ln in lines), default=0.0)
    w = max(min_w, max_line + 2 * PAD)
    h = max(min_h, len(lines) * LINE_HEIGHT + 2 * PAD)
    return (0.0, 0.0, w, h)


def _rank_nodes(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> Dict[str, int]:
    """最长路径分层。回流/backward 边从分层图中剔除。"""
    node_ids = [n["id"] for n in nodes]
    adj: Dict[str, List[str]] = {i: [] for i in node_ids}
    in_deg: Dict[str, int] = {i: 0 for i in node_ids}
    for e in edges:
        f, t = e["from"], e["to"]
        if f not in adj or t not in adj:
            continue
        kind = edge_kind(e.get("kind"))
        if e.get("direction") == "backward":
            continue  # 回流不推进分层
        adj[f].append(t)
        in_deg[t] += 1
    # Kahn 处理；rank[cur] 显式 setdefault 0，保证纯源节点（只出不入）也拿到 rank 0
    from collections import deque
    rank: Dict[str, int] = {}
    q = deque([i for i in node_ids if in_deg[i] == 0])
    while q:
        cur = q.popleft()
        rank.setdefault(cur, 0)
        for nxt in sorted(adj[cur]):
            rank[nxt] = max(rank.get(nxt, 0), rank.get(cur, 0) + 1)
            in_deg[nxt] -= 1
            if in_deg[nxt] == 0:
                q.append(nxt)
    # 兜底：任何未赋值的节点（环中）取已见最大 rank + 层级抖动，避免重叠
    if len(rank) < len(node_ids):
        base = max(rank.values()) + 1 if rank else 0
        for i, nid in enumerate(node_ids):
            if nid not in rank:
                rank[nid] = base + (i % 2)
    return rank


def _layer_order(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
                 rank: Dict[str, int]) -> Dict[str, int]:
    """按 rank 分组，组内用 barycenter 排次序（返回 id -> 层内序号）。"""
    layers: Dict[int, List[str]] = {}
    for n in nodes:
        layers.setdefault(rank[n["id"]], []).append(n["id"])
    # 初始化：按输入顺序
    order: Dict[str, int] = {}
    for lv in sorted(layers):
        for idx, nid in enumerate(layers[lv]):
            order[nid] = idx
    # 两三轮 barycenter
    span = {e["from"]: e["to"] for e in edges
            if e["from"] in order and e["to"] in order}
    for _ in range(2):
        for lv in sorted(layers):
            ids = layers[lv]
            bary = {}
            for nid in ids:
                neigh = [order[t] for f, t in span.items() if f == nid and t in order]
                if neigh:
                    bary[nid] = sum(neigh) / len(neigh)
            ids.sort(key=lambda i: (bary.get(i, 0.0), order[i]))
            for idx, nid in enumerate(ids):
                order[nid] = idx
    return order


def layout(scene: Dict[str, Any]) -> Dict[str, Any]:
    nodes = scene["nodes"]
    edges = scene["edges"]
    orientation = scene.get("orientation") or (
        "lr" if scene.get("diagram_type") == "apparatus" else "tb")
    horizontal = (orientation == "lr")

    # 手工坐标覆盖：仅当所有节点都给了 x/y 时整表生效
    manual = all((n.get("x") is not None and n.get("y") is not None) for n in nodes)

    boxes: Dict[str, Box] = {}
    for n in nodes:
        bx, by, bw, bh = _node_box(n)
        if n.get("w") is not None:
            bw = float(n["w"])
        if n.get("h") is not None:
            bh = float(n["h"])
        boxes[n["id"]] = (bx or 0.0, by or 0.0, bw, bh)

    if manual and len(nodes) > 1:
        for n in nodes:
            w, h = boxes[n["id"]][2], boxes[n["id"]][3]
            boxes[n["id"]] = (float(n["x"]), float(n["y"]), w, h)
    else:
        rank = _rank_nodes(nodes, edges)
        order = _layer_order(nodes, edges, rank)
        layers: Dict[int, List[str]] = {}
        for n in nodes:
            layers.setdefault(rank[n["id"]], []).append(n["id"])
        for lv in layers:
            layers[lv].sort(key=lambda i: order[i])

        layer_extent: Dict[int, float] = {}
        pos: Dict[str, Tuple[float, float]] = {}
        # 先算每层沿副轴的总跨度（层垂直居中用）
        for lv in sorted(layers):
            ids = layers[lv]
            extent = sum(boxes[i][3 if horizontal else 2] for i in ids) \
                + NODE_GAP * (len(ids) - 1)
            layer_extent[lv] = extent

        # 主轴：动态间距——每层推进量 = 该层沿主轴的最大节点跨度 + 层间间隙，
        # 保证无论标签多宽/多高，相邻层都不重叠。
        primary: Dict[int, float] = {}
        cursor = MARGIN
        for lv in sorted(layers):
            primary[lv] = cursor
            ids = layers[lv]
            if horizontal:
                cursor += max(boxes[i][2] for i in ids) + INTER_LAYER_GAP
            else:
                cursor += max(boxes[i][3] for i in ids) + INTER_LAYER_GAP

        for lv in sorted(layers):
            ids = layers[lv]
            extent = layer_extent[lv]
            side = -extent / 2.0
            for nid in ids:
                bw, bh = boxes[nid][2], boxes[nid][3]
                if horizontal:
                    x = primary[lv]
                    y = side
                    side += bh + NODE_GAP
                else:
                    x = side
                    y = primary[lv]
                    side += bw + NODE_GAP
                pos[nid] = (x, y)
        # 找最小副轴坐标，整体平移使 min_side >= MARGIN
        min_side = min((pos[i][1] if horizontal else pos[i][0]) for i in pos)
        shift = MARGIN - min_side
        for nid in pos:
            x, y = pos[nid]
            pos[nid] = (x, y + shift) if horizontal else (x + shift, y)
        for nid, (x, y) in pos.items():
            bw, bh = boxes[nid][2], boxes[nid][3]
            boxes[nid] = (x, y, bw, bh)

    # 画布尺寸
    max_x = max((x + w for x, _, w, _ in boxes.values()), default=MARGIN)
    max_y = max((y + h for _, y, _, h in boxes.values()), default=MARGIN)
    canvas_w = max_x + MARGIN
    canvas_h = max_y + MARGIN

    paths = _route_edges(nodes, edges, boxes, horizontal)

    return {
        "orientation": orientation,
        "horizontal": horizontal,
        "boxes": boxes,           # id -> (x, y, w, h)
        "paths": paths,           # id -> {points, arrow_at, kind, color, label, dashed, dotted}
        "canvas": (canvas_w, canvas_h),
        "rank": _rank_nodes(nodes, edges),
        "labels": {n["id"]: wrap_label(n.get("label", ""), FONT_SIZE, MAX_TEXT_W)
                   for n in nodes},
    }


def _boundary_point(box: Box, towards: Tuple[float, float], horizontal: bool,
                    side: str = "auto") -> Tuple[float, float]:
    x, y, w, h = box
    (cx, cy) = (x + w / 2, y + h / 2)
    tx, ty = towards
    # 依相对方向选边界中点
    if side == "top":
        return (cx, y)
    if side == "bottom":
        return (cx, y + h)
    if side == "left":
        return (x, cy)
    if side == "right":
        return (x + w, cy)
    if horizontal:
        return (x + w, cy) if tx >= cx else (x, cy)
    return (cx, y + h) if ty >= cy else (cx, y)


def _route_edges(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
                 boxes: Dict[str, Box], horizontal: bool) -> Dict[str, Any]:
    by_id = {n["id"]: n for n in nodes}
    out: Dict[str, Any] = {}
    for e in edges:
        f, t = e["from"], e["to"]
        if f not in boxes or t not in boxes:
            continue
        k = edge_kind(e.get("kind"))
        backward = e.get("direction") == "backward"
        sb, tb = boxes[f], boxes[t]
        if backward:
            pts = _backward_route(sb, tb, horizontal)
        else:
            pts = _forward_route(sb, tb, horizontal)
        # 箭头永远指向 to（实际流向终点）；attach/branch 不画箭头
        arrow_at = "end" if k["arrow"] == "yes" else None
        out[e["id"]] = {
            "points": pts,
            "arrow_at": arrow_at,
            "kind": e.get("kind"),
            "color": k["color"],
            "dashed": k["style"] == "dashed",
            "dotted": k["style"] == "dotted",
            "label": e.get("label") or "",
            "from": f, "to": t,
        }
    return out


def _forward_route(sb: Box, tb: Box, horizontal: bool) -> List[Tuple[float, float]]:
    s = _boundary_point(sb, (tb[0] + tb[2] / 2, tb[1] + tb[3] / 2), horizontal)
    t = _boundary_point(tb, (sb[0] + sb[2] / 2, sb[1] + sb[3] / 2), horizontal)
    if horizontal:
        mid = (s[0] + t[0]) / 2.0
        return [s, (mid, s[1]), (mid, t[1]), t]
    mid = (s[1] + t[1]) / 2.0
    return [s, (s[0], mid), (t[0], mid), t]


def _backward_route(sb: Box, tb: Box, horizontal: bool) -> List[Tuple[float, float]]:
    """回流边：沿远侧绕回。lr 走下方，tb 走右侧。"""
    sx, sy, sw, sh = sb
    tx, ty, tw, th = tb
    if horizontal:
        y = max(sy + sh, ty + th) + RECYCLE_SPINE
        pts = [(sx + sw / 2, sy + sh), (sx + sw / 2, y),
               (tx + tw / 2, y), (tx + tw / 2, ty + th)]
    else:
        x = max(sx + sw, tx + tw) + RECYCLE_SPINE
        pts = [(sx + sw, sy + sh / 2), (x, sy + sh / 2),
               (x, ty + th / 2), (tx + tw, ty + th / 2)]
    return pts