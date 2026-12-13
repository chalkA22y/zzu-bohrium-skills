#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""场景模型与图元注册表（scene.py）。

本文件定义本 Skill 的核心中间表示（structured intermediate representation）：
从材料里抽出的「实体（节点）— 连接（边）— 步骤/阶段 — 流向」被落成一份
JSON（scene），本文件负责：

1. 图元注册表 NODE_KINDS / EDGE_KINDS：kind -> 形状、线型、颜色、箭头样式。
   图例（legend）与所有渲染后端（SVG/PNG/PDF）都从这张表派生，保证
   「图例颜色与图形一致」。
2. 场景合法性检查（ID 唯一、from/to 引用存在、kind 有效、quote 非空）。
3. 文本宽度估算（CJK 与 ASCII 分宽），供布局与节点尺寸使用。

设计原则：本模块只做「结构/样式」的确定性计算，不碰材料里的具体语义——
语义抽取由遵循 SKILL.md 的 Agent 完成，本模块保证它填出来的 JSON 能被
稳定地布局、渲染和校验。
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# 图元注册表
# ---------------------------------------------------------------------------

# 每个节点 kind 的视觉处理。
#   shape : rect | round | pill | diamond | circle | cyl | pump | valve | heater
#   stroke / fill : 描边与填充（fill 可为 None 表示空心）
#   dashed : 描边是否虚线
#   line_width : 描边宽度
#   icon : 可选，绘制一个内部小图标（如反应釜的搅拌桨、泵的叶轮）
NODE_KINDS: Dict[str, Dict[str, Any]] = {
    "start":       {"shape": "pill",    "fill": "#e6f4ea", "stroke": "#1e7a3c", "line_width": 2, "icon": None},
    "end":         {"shape": "pill",    "fill": "#fce8e6", "stroke": "#c5221f", "line_width": 2, "icon": None},
    "tank":        {"shape": "rect",    "fill": "#eef3fb", "stroke": "#1a56a8", "line_width": 2, "icon": None},
    "vessel":      {"shape": "rect",    "fill": "#eef3fb", "stroke": "#1a56a8", "line_width": 2, "icon": None},
    "reactor":     {"shape": "round",   "fill": "#fdf3e7", "stroke": "#b06000", "line_width": 2, "icon": "stirrer"},
    "column":      {"shape": "rect",    "fill": "#f0f7f2", "stroke": "#137333", "line_width": 2, "icon": "tray"},
    "tower":       {"shape": "rect",    "fill": "#f0f7f2", "stroke": "#137333", "line_width": 2, "icon": "tray"},
    "pump":        {"shape": "pump",    "fill": "#ffffff", "stroke": "#444444", "line_width": 2, "icon": "impeller"},
    "valve":       {"shape": "valve",   "fill": "#ffffff", "stroke": "#444444", "line_width": 2, "icon": None},
    "heater":      {"shape": "heater",  "fill": "#fde7e9", "stroke": "#b3261e", "line_width": 2, "icon": "heat"},
    "cooler":      {"shape": "heater",  "fill": "#e7f0fb", "stroke": "#1a56a8", "line_width": 2, "icon": "cool"},
    "exchanger":   {"shape": "heater",  "fill": "#e7f0fb", "stroke": "#1a56a8", "line_width": 2, "icon": "cool"},
    "sensor":      {"shape": "circle",  "fill": "#ffffff", "stroke": "#5f6368", "line_width": 2, "icon": None},
    "instrument":  {"shape": "circle",  "fill": "#ffffff", "stroke": "#5f6368", "line_width": 2, "icon": None},
    "meter":       {"shape": "circle",  "fill": "#ffffff", "stroke": "#5f6368", "line_width": 2, "icon": None},
    "material":    {"shape": "rect",    "fill": "#fff9e6", "stroke": "#8a6d00", "line_width": 2, "icon": None},
    "energy":      {"shape": "rect",    "fill": "#ffffff", "stroke": "#b06000", "line_width": 2, "dashed": True, "icon": None},
    "signal":      {"shape": "rect",    "fill": "#ffffff", "stroke": "#5f6368", "line_width": 2, "dashed": True, "icon": None},
    "stage":       {"shape": "rect",    "fill": "#eef3fb", "stroke": "#1a56a8", "line_width": 2, "icon": None},
    "step":        {"shape": "rect",    "fill": "#eef3fb", "stroke": "#1a56a8", "line_width": 2, "icon": None},
    "process":     {"shape": "rect",    "fill": "#eef3fb", "stroke": "#1a56a8", "line_width": 2, "icon": None},
    "decision":    {"shape": "diamond", "fill": "#fdf3e7", "stroke": "#b06000", "line_width": 2, "icon": None},
    "milestone":   {"shape": "rect",    "fill": "#e6f4ea", "stroke": "#1e7a3c", "line_width": 3, "icon": None},
    "output":      {"shape": "round",   "fill": "#e6f4ea", "stroke": "#1e7a3c", "line_width": 2, "icon": None},
    "result":      {"shape": "round",   "fill": "#e6f4ea", "stroke": "#1e7a3c", "line_width": 2, "icon": None},
    "other":       {"shape": "rect",    "fill": "#ffffff", "stroke": "#444444", "line_width": 2, "icon": None},
}
_DEFAULT_NODE = NODE_KINDS["other"]

# 边 kind 的视觉处理。color/label 同时用于 SVG/PNG/PDF 与图例。
# arrow: "yes" 画箭头，"none" 不画（branch/attach）。几何方向由每条边的
# `direction` 字段（forward/backward）决定，不由 kind 决定。
EDGE_KINDS: Dict[str, Dict[str, Any]] = {
    "pipe":      {"style": "solid",  "color": "#202124", "arrow": "yes", "label": "管线"},
    "flow":      {"style": "solid",  "color": "#1a56a8", "arrow": "yes", "label": "物料流"},
    "energy":    {"style": "dashed", "color": "#b06000", "arrow": "yes", "label": "能量流"},
    "signal":    {"style": "dotted", "color": "#5f6368", "arrow": "yes", "label": "信号/信息"},
    "sequence":  {"style": "solid",  "color": "#202124", "arrow": "yes", "label": "先后顺序"},
    "dependency":{"style": "dashed", "color": "#5f6368", "arrow": "yes", "label": "依赖"},
    "recycle":   {"style": "solid",  "color": "#c5221f", "arrow": "yes", "label": "回流/循环"},
    "return":    {"style": "solid",  "color": "#c5221f", "arrow": "yes", "label": "回流/循环"},
    "branch":    {"style": "solid",  "color": "#444444", "arrow": "none", "label": "分支"},
    "attach":    {"style": "dotted", "color": "#9aa0a6", "arrow": "none", "label": "装配/安装"},
}
_DEFAULT_EDGE = EDGE_KINDS["sequence"]


def is_backward_edge(e: Dict[str, Any]) -> bool:
    """一条边是否为回流/返回（由 direction 字段决定）。"""
    return (e.get("direction") == "backward") if isinstance(e, dict) else False


def edge_has_arrow(kind: Optional[str]) -> bool:
    return edge_kind(kind)["arrow"] == "yes"


def node_kind(kind: Optional[str]) -> Dict[str, Any]:
    k = (kind or "other").strip().lower()
    return NODE_KINDS.get(k, _DEFAULT_NODE)


def edge_kind(kind: Optional[str]) -> Dict[str, Any]:
    k = (kind or "sequence").strip().lower()
    return EDGE_KINDS.get(k, _DEFAULT_EDGE)


def default_legend() -> Dict[str, str]:
    out: Dict[str, str] = {}
    for k, v in EDGE_KINDS.items():
        out[k] = v["label"]
    return out


# ---------------------------------------------------------------------------
# 文本与尺寸估算
# ---------------------------------------------------------------------------

_CJK_RE = re.compile(
    r"[\u2e80-\u2eff\u3040-\u30ff\u31c0-\u31ef\u3400-\u4dbf\u4e00-\u9fff"
    r"\uf900-\ufaff\uff00-\uffef\u3000-\u303f]"
)


def char_width(ch: str, cjk: float = 1.0, ascii_: float = 0.62) -> float:
    return cjk if _CJK_RE.match(ch) else ascii_


def text_width(text: str, font_size: float, cjk: float = 1.0, ascii_: float = 0.62) -> float:
    w = 0.0
    for ch in text:
        w += char_width(ch, cjk, ascii_)
    return w * font_size


def wrap_label(label: str, font_size: float, max_width: float) -> List[str]:
    """按显示宽度把长标签折成多行，返回行列表。"""
    if text_width(label, font_size) <= max_width:
        return [label]
    lines: List[str] = []
    cur = ""
    for ch in label:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if text_width(cur + ch, font_size) > max_width and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return [ln for ln in lines if ln != ""]


# ---------------------------------------------------------------------------
# 场景加载与结构校验
# ---------------------------------------------------------------------------

class SceneError(ValueError):
    pass


def load_scene(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    check_scene_structure(data)
    return data


def check_scene_structure(scene: Dict[str, Any]) -> List[str]:
    """返回结构性问题列表（空列表 = 通过）。不检查语义/来源，那是 validate 的职责。"""
    problems: List[str] = []
    if not isinstance(scene, dict):
        return ["scene 顶层不是对象"]
    nodes = scene.get("nodes") or []
    edges = scene.get("edges") or []
    if not nodes:
        problems.append("nodes 为空：至少需要 1 个节点")
    ids: Dict[str, int] = {}
    for i, n in enumerate(nodes):
        nid = n.get("id")
        if not nid:
            problems.append(f"nodes[{i}] 缺少 id")
            continue
        if nid in ids:
            problems.append(f"重复节点 id: {nid}")
        ids[nid] = i
        if not (n.get("label") or "").strip():
            problems.append(f"节点 {nid} 缺少 label")
        if n.get("kind"):
            warnings = _kind_note(n["kind"])
            if warnings:
                problems.append(f"节点 {nid}: 未知 kind '{n['kind']}'（{warnings}）")
    edge_ids: Dict[str, int] = {}
    seen = 0
    for i, e in enumerate(edges):
        eid = e.get("id")
        if not eid:
            eid = f"_edge{i}"
        if eid in edge_ids:
            problems.append(f"重复边 id: {eid}")
        edge_ids[eid] = i
        frm, to = e.get("from"), e.get("to")
        if frm not in ids:
            problems.append(f"边 {eid}: from '{frm}' 未在 nodes 中声明")
        if to not in ids:
            problems.append(f"边 {eid}: to '{to}' 未在 nodes 中声明")
        if e.get("kind") and e["kind"] not in EDGE_KINDS:
            problems.append(f"边 {eid}: 未知 kind '{e['kind']}'")
        seen += 1
    return problems


def _kind_note(kind: str) -> str:
    k = kind.strip().lower()
    if k in NODE_KINDS:
        return ""
    near = [k2 for k2 in NODE_KINDS if k2.startswith(k[:3]) or k2 in k or k in k2]
    return "建议 " + (", ".join(near) if near else "回退 other")


def iter_node_ids(scene: Dict[str, Any]):
    return [n.get("id") for n in (scene.get("nodes") or []) if n.get("id")]


def normalize_scene(scene: Dict[str, Any]) -> Dict[str, Any]:
    """把一个单图 scene（nodes/edges/...）补默认值。不含多图拆分。"""
    s = dict(scene)
    s.setdefault("diagram_type", "route")
    s.setdefault("orientation", "lr" if s["diagram_type"] == "apparatus" else "tb")
    s.setdefault("title", "示意图")
    s.setdefault("legend", {})
    s.setdefault("notes", "")
    nodes = []
    for i, n in enumerate(s.get("nodes") or []):
        m = {
            "id": n.get("id") or f"E{i+1}",
            "label": (n.get("label") or "").strip(),
            "kind": (n.get("kind") or "other").strip().lower(),
            "source": n.get("source") or {},
            "x": n.get("x"),
            "y": n.get("y"),
            "w": n.get("w"),
            "h": n.get("h"),
        }
        nodes.append(m)
    edges = []
    for i, e in enumerate(s.get("edges") or []):
        m = {
            "id": e.get("id") or f"F{i+1}",
            "from": e.get("from"),
            "to": e.get("to"),
            "kind": (e.get("kind") or "sequence").strip().lower(),
            "direction": (e.get("direction") or "forward").strip().lower(),
            "label": (e.get("label") or "").strip(),
            "source": e.get("source") or {},
        }
        edges.append(m)
    s["nodes"] = nodes
    s["edges"] = edges
    return s


# ---------------------------------------------------------------------------
# 来源定位（核得回）
# ---------------------------------------------------------------------------

def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def iter_figures(scene: Dict[str, Any]):
    """把一份 scene 文件拆成若干单图。支持一份 case 同时要装置图 + 路线图。

    若顶层有 figures 列表，逐图 yield（每个都是 normalize 过的单图）；
    否则把顶层本身当作单图。
    """
    figs = scene.get("figures") if isinstance(scene, dict) else None
    if isinstance(figs, list) and figs:
        for fig in figs:
            if isinstance(fig, dict):
                yield normalize_scene(fig)
    else:
        yield normalize_scene(scene)


def source_quote(node_or_edge: Dict[str, Any]) -> str:
    return (node_or_edge.get("source") or {}).get("quote") or ""


def source_locator(node_or_edge: Dict[str, Any]) -> str:
    return (node_or_edge.get("source") or {}).get("locator") or ""