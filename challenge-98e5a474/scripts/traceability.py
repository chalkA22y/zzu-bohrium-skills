# -*- coding: utf-8 -*-
"""来源追溯清单：把 spec 里的每个实体/关系/图例项连同其 source 定位摊平成可核对的清单。

这是「结果可核验性」的核心交付物：评审拿到图后，能按 entity/relation 的 id
回到来源材料的 locator + quote，逐项核对「图上这个东西是不是原文里真的有、方向对不对」。

不做语义判断，只做忠实转录——source 来自 spec（由 SKILL.md 强制 language 模型在
抽取时逐条填写）。
"""
from __future__ import annotations

from typing import Any, Dict, List

import vocab


def _flat_source(s) -> Dict[str, str]:
    if isinstance(s, str):
        return {"locator": "", "quote": s}
    if isinstance(s, list):
        return {"locator": "", "quote": " ".join(str(x) for x in s)}
    if isinstance(s, dict):
        return {
            "locator": str(s.get("locator", s.get("location", ""))),
            "quote": str(s.get("quote", s.get("text", ""))),
        }
    return {"locator": "", "quote": ""}


def build_manifest(validation: Dict[str, Any], geometry: Dict[str, Any]) -> Dict[str, Any]:
    spec = validation["spec"]
    ent_by_id = validation["ent_by_id"]

    entities: List[Dict[str, Any]] = []
    for n in geometry["nodes"]:
        raw = ent_by_id.get(n["id"], {})
        entities.append({
            "id": n["id"],
            "label": n["label"],
            "type": n["type"],
            "container": n.get("container"),
            "color": n["color"],
            "source": _flat_source(raw.get("source")),
        })

    relations: List[Dict[str, Any]] = []
    for r in spec["relations"]:
        sem = vocab.semantics_of(r.get("type"))
        relations.append({
            "id": r.get("id"),
            "from": r.get("from"),
            "to": r.get("to"),
            "type": r.get("type"),
            "canonical_type": sem["canonical"] if sem else None,
            "marker": sem["marker"] if sem else None,
            "direction": sem["direction"] if sem else None,
            "label": r.get("label", ""),
            "source": _flat_source(r.get("source")),
        })

    legend: List[Dict[str, Any]] = []
    for g in geometry["legend"]:
        legend.append({
            "category": g["category"],
            "label": g["label"],
            "color": g["color"],
            "source": _flat_source(g.get("source")),
        })

    containers: List[Dict[str, Any]] = []
    for c in geometry["containers"]:
        containers.append({"id": c["id"], "label": c["label"]})

    return {
        "diagram_type": spec.get("diagram_type"),
        "title": spec.get("title", ""),
        "entity_count": len(entities),
        "relation_count": len(relations),
        "container_count": len(containers),
        "legend_count": len(legend),
        "entities": entities,
        "relations": relations,
        "legend": legend,
        "containers": containers,
    }


def manifest_to_markdown(manifest: Dict[str, Any]) -> str:
    """把清单转成人类可读的 Markdown（放进 result.json 的 sources/provenance 字段）。"""
    lines: List[str] = []
    lines.append("# 来源追溯清单（实体—关系）")
    lines.append("")
    lines.append("- 实体 %d 个，关系 %d 个，容器 %d 个，图例 %d 项"
                 % (manifest["entity_count"], manifest["relation_count"],
                    manifest["container_count"], manifest["legend_count"]))
    lines.append("")
    lines.append("## 实体")
    lines.append("")
    lines.append("| id | 标签 | 类别 | 容器 | 颜色 | 来源定位 | 原文摘录 |")
    lines.append("|---|---|---|---|---|---|---|")
    for e in manifest["entities"]:
        loc = (e["source"].get("locator") or "").replace("|", "\\|")
        q = (e["source"].get("quote") or "").replace("|", "\\|").replace("\n", " ")
        lines.append("| %s | %s | %s | %s | %s | %s | %s |"
                     % (e["id"], e["label"], e.get("type") or "-",
                        e.get("container") or "-", e.get("color") or "-", loc, q))
    lines.append("")
    lines.append("## 关系")
    lines.append("")
    lines.append("| id | from | 关系类型 | to | 图式(marker) | 方向 | 来源定位 | 原文摘录 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in manifest["relations"]:
        loc = (r["source"].get("locator") or "").replace("|", "\\|")
        q = (r["source"].get("quote") or "").replace("|", "\\|").replace("\n", " ")
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |"
                     % (r["id"], r["from"], r["type"], r["to"],
                        r["marker"] or "-", r["direction"] or "-", loc, q))
    lines.append("")
    lines.append("## 图例")
    lines.append("")
    lines.append("| 类别 | 标签 | 颜色 | 来源定位 |")
    lines.append("|---|---|---|---|")
    for g in manifest["legend"]:
        loc = (g["source"].get("locator") or "").replace("|", "\\|")
        lines.append("| %s | %s | %s | %s |" % (g["category"], g["label"], g["color"], loc))
    return "\n".join(lines) + "\n"