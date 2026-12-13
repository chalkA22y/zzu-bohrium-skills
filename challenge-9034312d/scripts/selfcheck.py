#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线自检（selfcheck.py）：不依赖正式案例的正样本 + 负样本断言。

验证四件事：
1. 布局：主流向有序推进、回流绕行、无节点重叠。
2. 渲染：SVG 分层且文字可编辑、含 data-source 追溯；PNG/PDF 能产出（缺依赖时如实跳过）。
3. 核验：逐字追溯——正样本全 verified；三类破坏（伪造引文/悬空连接/未标记的下游指上游）
   都能被抓出来（证明核验器不是空转）。
4. 一致性：同一 scene 重复跑出的 SVG 逐字节一致（确定性）。

运行时用临时目录，不向包内写任何文件。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import scene as scene_mod
import layout as layout_mod
import render as render_mod
import validate as validate_mod

PASS = 0
FAIL = 0
LOG = []


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        LOG.append("  [ok] %s %s" % (name, detail))
    else:
        FAIL += 1
        LOG.append("  [FAIL] %s %s" % (name, detail))


def _mini_scene():
    """一个正样本小装置：原料罐→泵→反应釜，反应釜回流到原料罐。"""
    return {
        "diagram_type": "apparatus", "orientation": "lr",
        "title": "自检装置图",
        "nodes": [
            {"id": "T1", "label": "原料罐", "kind": "tank",
             "source": {"locator": "§1第1句", "quote": "原料从原料罐经泵进入反应釜"}},
            {"id": "T2", "label": "泵", "kind": "pump",
             "source": {"locator": "§1第1句", "quote": "原料从原料罐经泵进入反应釜"}},
            {"id": "T3", "label": "反应釜", "kind": "reactor",
             "source": {"locator": "§1第2句", "quote": "反应釜内发生反应"}},
        ],
        "edges": [
            {"id": "E1", "from": "T1", "to": "T2", "kind": "pipe", "direction": "forward",
             "label": "原料", "source": {"locator": "§1第1句", "quote": "原料从原料罐经泵进入反应釜"}},
            {"id": "E2", "from": "T2", "to": "T3", "kind": "pipe", "direction": "forward",
             "label": "", "source": {"locator": "§1第1句", "quote": "原料从原料罐经泵进入反应釜"}},
            {"id": "E3", "from": "T3", "to": "T1", "kind": "recycle", "direction": "backward",
             "label": "未反应物回流", "source": {"locator": "§1第3句", "quote": "未反应物返回原料罐循环"}},
        ],
        "legend": {"pipe": "管线", "recycle": "回流"},
    }


_MINI_SOURCE = ("原料从原料罐经泵进入反应釜；反应釜内发生反应；"
                "未反应物返回原料罐循环。")


def _no_overlap(ld):
    boxes = ld["boxes"]
    items = [(nid, x, y, x + w, y + h) for nid, (x, y, w, h) in boxes.items()]
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            ox = min(a[3], b[3]) - max(a[1], b[1])
            oy = min(a[4], b[4]) - max(a[2], b[2])
            if ox > 1 and oy > 1:
                return False, (a[0], b[0])
    return True, None


def main() -> int:
    tmp = tempfile.TemporaryDirectory()
    td = tmp.name

    # ---- 1) 正样本：布局 + 渲染 + 核验 ----
    scene = scene_mod.normalize_scene(_mini_scene())
    ld = layout_mod.layout(scene)
    ok, pair = _no_overlap(ld)
    check("layout_no_overlap", ok, ("(%s<->%s)" % pair) if pair else "")
    check("layout_flow_order", ld["rank"].get("T1") == 0 and ld["rank"].get("T3") == 2,
          "rank T1=%s T3=%s" % (ld["rank"].get("T1"), ld["rank"].get("T3")))

    svg_path = os.path.join(td, "d.svg")
    png_path = os.path.join(td, "d.png")
    pdf_path = os.path.join(td, "d.pdf")
    m = render_mod.render_all(scene, svg_path, png_path, pdf_path)

    svg_text = open(svg_path, encoding="utf-8").read()
    check("svg_layers", all(k in svg_text for k in ("layer-edges", "layer-nodes", "layer-legend")),
          "分层 <g> 存在")
    check("svg_editable_text", "<text" in svg_text and "原料罐" in svg_text,
          "文字为 <text> 且含原文标签")
    check("svg_trace_attr", "data-source-locator" in svg_text and "data-source-quote" in svg_text,
          "SVG 内嵌 data-source 追溯")
    png = m.get("png") or {}
    if png.get("png") and os.path.isfile(png["png"]) and os.path.getsize(png["png"]) > 0:
        check("png_produced", True, "font=%s" % png.get("font"))
    else:
        check("png_produced", False, "PNG 未产出（Pillow 缺失）")

    rep = validate_mod.validate(scene, [_MINI_SOURCE])
    check("validate_pass", rep["verdict"] == "pass",
          "verified %d/%d nodes, %d/%d edges"
          % (rep["verified_nodes"], rep["total_nodes"], rep["verified_edges"], rep["total_edges"]))

    # ---- 2) 负样本 1：伪造引文 ----
    bad = scene_mod.normalize_scene(_mini_scene())
    bad["nodes"][0]["source"]["quote"] = "这张图里的原料罐有 500 升（材料里没有）"
    rb = validate_mod.validate(bad, [_MINI_SOURCE])
    hit = any(f["type"] == "node" and f["id"] == "T1" for f in rb["failures"])
    check("negative_fabricated_quote", rb["verdict"] == "fail" and hit,
          "verify 拒绝伪造引文 (failures=%d)" % len(rb["failures"]))

    # ---- 3) 负样本 2：悬空连接（to 指向不存在的节点）----
    bad2 = scene_mod.normalize_scene(_mini_scene())
    bad2["edges"][0]["to"] = "NOPE"
    probs = scene_mod.check_scene_structure(bad2)
    check("negative_dangling_edge", any("未在 nodes 中声明" in p for p in probs),
          "; ".join(p[:40] for p in probs))

    # ---- 4) 负样本 3：回流边漏标 backward → 主流向成环 ----
    bad3 = scene_mod.normalize_scene(_mini_scene())
    bad3["edges"][2]["direction"] = "forward"   # recycle 却写成 forward
    r3 = validate_mod.validate(bad3, [_MINI_SOURCE])
    cyc_fail = any(c["name"] == "acyclic" and c["result"] == "fail" for c in r3["checks"])
    mark_warn = any(w["reason"].startswith("回流/return 边未标记") for w in r3["warnings"])
    check("negative_unmarked_recycle", r3["verdict"] == "fail" and cyc_fail and mark_warn,
          "捕获漏标 backward 的回流边（成环 + 标记警告）")

    # ---- 5) 负样本 4：重复 id ----
    bad4 = scene_mod.normalize_scene(_mini_scene())
    bad4["nodes"][1]["id"] = "T1"
    probs4 = scene_mod.check_scene_structure(bad4)
    check("negative_duplicate_id", any("重复" in p for p in probs4), "; ".join(p[:40] for p in probs4))

    # ---- 6) 确定性：同 scene 两次渲染 SVG 逐字节一致 ----
    svg2_path = os.path.join(td, "d2.svg")
    render_mod.render_all(scene, svg2_path, os.path.join(td, "d2.png"), os.path.join(td, "d2.pdf"))
    check("deterministic", open(svg_path, "rb").read() == open(svg2_path, "rb").read(),
          "两次 SVG 渲染逐字节一致")

    tmp.cleanup()

    print("\n".join(LOG))
    print("SELFCHECK %s: %d passed, %d failed"
          % ("PASS" if FAIL == 0 else "FAIL", PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())