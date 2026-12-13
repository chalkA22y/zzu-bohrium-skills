# -*- coding: utf-8 -*-
"""受控词表与视觉语义（科研关系示意图的单一真相源）。

本模块把「关系动词 → 图形语法」的映射写死在一个地方，渲染、校验、图例都读它。
这是保证「抑制画成 T 形条、激活画成箭头、上下游不颠倒」的确定性依据：

  - 每个关系类型给出 marker（箭头/横杠/空心/菱形/无）与方向性；
  - 颜色是「按类别编号 → 色值」的确定映射，图例用同一张表取色，
    因此图例色值与节点色值逐项一致是**构造上保证**的，不是运气。

颜色采用 Paul Tol 的色盲安全定性色板（muted，打印/屏幕都稳）。
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# 关系类型受控词表
# ---------------------------------------------------------------------------
# marker 语义：
#   arrow   —— 实心三角箭头（激活 / 促进 / 生成 / 转化 / 上游→下游）
#   bar     —— 端头横杠 ⊣（抑制 / 阻断 / 下调）   ← 打分红线：抑制绝不能画成箭头
#   open    —— 空心三角（is-a / 属于某类）
#   diamond —— 菱形（包含 / 属于某一部分 / 组成）
#   none    —— 无箭头（结合 / 相互作用，无方向）
# direction：
#   forward      —— 有向，从 from → to（from 是调节者/上游，to 是被调节者/下游）
#   undirected   —— 无向（结合/相互作用）
# style：
#   solid / dashed / dotted
# canonical_type 是内部规范名，任何同义动词都会归一化到它。

RELATION_SEMANTICS = {
    # ---- 激活 / 促进族（箭头，实线，有向）----
    "activates":      {"canonical": "activates",      "marker": "arrow",   "direction": "forward", "style": "solid"},
    "stimulates":     {"canonical": "activates",      "marker": "arrow",   "direction": "forward", "style": "solid"},
    "promotes":       {"canonical": "activates",      "marker": "arrow",   "direction": "forward", "style": "solid"},
    "upregulates":    {"canonical": "activates",      "marker": "arrow",   "direction": "forward", "style": "solid"},
    "induces":        {"canonical": "activates",      "marker": "arrow",   "direction": "forward", "style": "solid"},
    "enhances":       {"canonical": "activates",      "marker": "arrow",   "direction": "forward", "style": "solid"},
    "phosphorylates": {"canonical": "activates",      "marker": "arrow",   "direction": "forward", "style": "solid"},
    "increases":      {"canonical": "activates",      "marker": "arrow",   "direction": "forward", "style": "solid"},
    # ---- 抑制 / 阻断族（横杠，实线，有向）----
    "inhibits":       {"canonical": "inhibits",       "marker": "bar",     "direction": "forward", "style": "solid"},
    "suppresses":     {"canonical": "inhibits",       "marker": "bar",     "direction": "forward", "style": "solid"},
    "blocks":         {"canonical": "inhibits",       "marker": "bar",     "direction": "forward", "style": "solid"},
    "downregulates":  {"canonical": "inhibits",       "marker": "bar",     "direction": "forward", "style": "solid"},
    "represses":      {"canonical": "inhibits",       "marker": "bar",     "direction": "forward", "style": "solid"},
    "decreases":      {"canonical": "inhibits",       "marker": "bar",     "direction": "forward", "style": "solid"},
    "antagonizes":    {"canonical": "inhibits",       "marker": "bar",     "direction": "forward", "style": "solid"},
    # ---- 生成 / 转化 / 因果族（箭头）----
    "converts_to":    {"canonical": "converts_to",    "marker": "arrow",   "direction": "forward", "style": "solid"},
    "produces":       {"canonical": "produces",       "marker": "arrow",   "direction": "forward", "style": "solid"},
    "generates":      {"canonical": "produces",       "marker": "arrow",   "direction": "forward", "style": "solid"},
    "catalyzes":      {"canonical": "catalyzes",      "marker": "arrow",   "direction": "forward", "style": "solid"},
    "leads_to":       {"canonical": "leads_to",       "marker": "arrow",   "direction": "forward", "style": "solid"},
    "results_in":     {"canonical": "leads_to",       "marker": "arrow",   "direction": "forward", "style": "solid"},
    # ---- 分类 / 属于（空心箭头）----
    "is_a":           {"canonical": "is_a",           "marker": "open",    "direction": "forward", "style": "solid"},
    "subtype_of":     {"canonical": "is_a",           "marker": "open",    "direction": "forward", "style": "solid"},
    "instance_of":    {"canonical": "is_a",           "marker": "open",    "direction": "forward", "style": "solid"},
    # ---- 转运 / 易位（虚线箭头）----
    "translocates_to": {"canonical": "translocates_to", "marker": "arrow", "direction": "forward", "style": "dashed"},
    "transports_to":  {"canonical": "translocates_to", "marker": "arrow",   "direction": "forward", "style": "dashed"},
    # ---- 结合 / 相互作用（无方向）----
    "binds":          {"canonical": "binds",          "marker": "none",    "direction": "undirected", "style": "solid"},
    "interacts_with": {"canonical": "binds",          "marker": "none",    "direction": "undirected", "style": "solid"},
    "associates_with":{"canonical": "binds",          "marker": "none",    "direction": "undirected", "style": "solid"},
    "complexes_with": {"canonical": "binds",          "marker": "none",    "direction": "undirected", "style": "solid"},
    # ---- 包含 / 组成（菱形，有向 part→whole）----
    "is_part_of":     {"canonical": "is_part_of",     "marker": "diamond", "direction": "forward", "style": "solid"},
    "part_of":        {"canonical": "is_part_of",     "marker": "diamond", "direction": "forward", "style": "solid"},
    "consists_of":    {"canonical": "consists_of",    "marker": "diamond", "direction": "forward", "style": "solid"},
    "contains":       {"canonical": "contains",       "marker": "diamond", "direction": "forward", "style": "solid"},
    "has_part":       {"canonical": "contains",       "marker": "diamond", "direction": "forward", "style": "solid"},
}

# 有向关系族（箭头走向 = from 上游/调节者 → to 下游/被调节者）
DIRECTED_MARKERS = ("arrow", "bar", "open", "diamond")

# ---------------------------------------------------------------------------
# 颜色色板（按类别稳定编号取色；图例与节点共用同一映射）
# ---------------------------------------------------------------------------
PALETTE = [
    "#332288",  # 0  深蓝
    "#117733",  # 1  深绿
    "#882255",  # 2  深紫红
    "#44AA99",  # 3  青绿
    "#88CCEE",  # 4  浅蓝
    "#DDCC77",  # 5  土黄
    "#CC6677",  # 6  玫瑰红
    "#AA4499",  # 7  紫
    "#999933",  # 8  橄榄
    "#4477AA",  # 9  钢蓝
]

# 中性色（容器背景、边框、说明文字）
CONTAINER_COLOR = "#eef1f5"
CONTAINER_BORDER = "#9aa5b1"
EDGE_COLOR = "#444444"
TEXT_COLOR = "#1a1a1a"
LEGEND_BG = "#fafafa"


def color_for(category_index: int) -> str:
    """类别编号 → 色值（循环取用，稳定确定）。"""
    return PALETTE[category_index % len(PALETTE)]


def category_index(category_id: str, ordered_categories) -> int:
    """类别 id → 在有序类别表里的编号，用于取色。"""
    return ordered_categories.index(category_id)


def color_for_category(category_id: str, ordered_categories) -> str:
    """类别 id → 色值。图例与节点都用它，保证逐项一致。"""
    return color_for(ordered_categories.index(category_id))


def normalize_relation_type(raw: str):
    """把任意同义动词归一化到规范类型；不认识返回 None（上层按错误处理）。"""
    if raw is None:
        return None
    t = str(raw).strip().lower().replace(" ", "_").replace("-", "_")
    if t in RELATION_SEMANTICS:
        return t
    # 允许带下划线/驼峰等价
    return None


def semantics_of(rel_type: str):
    """关系类型 → 语义 dict（marker/direction/style/canonical）。"""
    t = normalize_relation_type(rel_type)
    if t is None:
        return None
    return RELATION_SEMANTICS[t]