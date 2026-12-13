#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Output-contract resolver for the graphical-abstract skill.

Each case's `case.json` carries an `output_contract` in the form
`{field_name: description_string}`. The field names are *not* fixed across
cases, so we resolve each one to a canonical producer by scoring the field name
(weight 3) and description (weight 1) against keyword sets. The resolution is
recorded in `output_contract_resolution` so the mapping is auditable. Any field
that cannot be resolved is reported, not guessed.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

# canonical producers
PRODUCERS = [
    "svg_source", "png_preview", "pdf_export", "traceability",
    "figure_summary", "entities", "relations", "data_mapping",
    "uncertainty", "change_records", "export_report", "artifacts",
]

# keyword -> producer (lowercased, matched as substrings)
KEYWORDS: List[Tuple[str, Tuple[str, ...]]] = [
    ("svg_source", ("svg", "editable", "source file", "source", "vector",
                    "可编辑", "矢量", "源文件", "图稿")),
    ("png_preview", ("png", "preview", "raster", "preview image", "预览",
                     "位图", "渲染")),
    ("pdf_export", ("pdf", "export", "print", "导出", "印刷")),
    ("traceability", ("trace", "provenance", "source", "mapping", "evidence",
                      "来源", "溯源", "追溯", "出处", "映射", "证据")),
    ("figure_summary", ("summary", "abstract", "caption", "takeaway",
                        "question", "conclusion", "摘要", "结论", "研究问题",
                        "图注")),
    ("entities", ("entit", "node", "object", "实体", "节点")),
    ("relations", ("relation", "edge", "interaction", "pathway", "relationship",
                   "关系", "通路", "边", "相互作用")),
    ("data_mapping", ("data", "mapping", "legend", "encoding", "series", "chart",
                      "数据", "图例", "编码", "序列")),
    ("uncertainty", ("uncertainty", "uncertain", "missing", "limitation",
                     "不确定", "缺失", "局限")),
    ("change_records", ("change", "edit", "record", "version", "revision", "log",
                        "修改", "变更", "记录", "版本")),
    ("export_report", ("export", "check", "font", "resolution", "dimension",
                       "导出检查", "字体", "分辨率", "尺寸", "检查")),
    ("artifacts", ("artifact", "file", "output", "deliverable", "产物", "文件",
                   "交付")),
]

THRESHOLD = 2


def resolve(output_contract: Any) -> Tuple[Dict[str, str], List[Dict[str, Any]], List[str]]:
    """Return (field->producer, resolution_log, unresolved_fields)."""
    if not isinstance(output_contract, dict):
        return {}, [], []

    field_producer: Dict[str, str] = {}
    log: List[Dict[str, Any]] = []
    unresolved: List[str] = []

    for field, desc in output_contract.items():
        name = str(field).lower()
        desc_s = (str(desc).lower() if desc else "")
        scored: List[Tuple[int, str, List[str]]] = []
        for producer, kws in KEYWORDS:
            score = 0
            hits: List[str] = []
            for kw in kws:
                if kw in name:
                    score += 3
                    hits.append(kw)
                elif kw in desc_s:
                    score += 1
                    hits.append(kw)
            if score > 0:
                scored.append((score, producer, hits))
        scored.sort(key=lambda t: -t[0])
        if scored and scored[0][0] >= THRESHOLD:
            best_score, best_prod, best_hits = scored[0]
            # prefer the higher-weighted name hit over equal-scored description hit
            field_producer[field] = best_prod
            log.append({"field": field, "matched_producer": best_prod,
                        "score": best_score, "matched_keywords": best_hits})
        else:
            unresolved.append(field)
            log.append({"field": field, "matched_producer": None,
                        "score": 0, "matched_keywords": []})

    return field_producer, log, unresolved


def producer_payload(producer: str, ctx: Dict[str, Any]) -> Any:
    """Return the value a producer contributes into result.json."""
    return ctx.get(producer)