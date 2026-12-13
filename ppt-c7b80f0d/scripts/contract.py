# -*- coding: utf-8 -*-
"""contract.py -- runtime resolution of output_contract field names for paper2ppt.

Field names are never hard-coded. Each declared field is matched against
references/output_contract_map.json by weighted fuzzy keyword matching, exactly like the
proven period-1 pattern. Every decision is recorded in `output_contract_resolution`.

A field that matches nothing, or whose producer produced nothing, gets an explicit
{"status": "not_found", "reason": ...} -- never an empty list or empty string -- so the
reviewer can see exactly why a field is empty instead of guessing.
"""
from __future__ import annotations

import json
import os
import re

MIN_SCORE = 2.0


def load_map(refdir):
    path = os.path.join(refdir, "output_contract_map.json")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _norm(s):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", (s or "").lower())


def resolve(contract, artifacts, refdir, hints=None):
    """Return (resolved_dict, resolution_trace_list)."""
    spec = load_map(refdir)
    producers = spec["producers"]
    hints = hints or {}
    resolved = {}
    trace = []

    if not contract:
        return {}, [{
            "field": None,
            "status": "no_output_contract",
            "detail": "case.json 未声明 output_contract；按通用产物集输出（见 artifacts）。",
        }]

    entries = contract.items() if isinstance(contract, dict) else [(c.get("name") or c.get("field"), c.get("description", "")) for c in contract if isinstance(c, dict)]

    for field, desc in entries:
        if not field:
            continue
        field_n = _norm(field)
        desc_n = desc or ""
        best = None
        best_score = 0.0
        for order, prod in enumerate(producers):
            score = 0.0
            matched = []
            for kw in prod.get("keywords", []):
                k = _norm(kw)
                if not k:
                    continue
                if field_n == k:
                    score = max(score, 3.0 * (len(k) + 1.0))
                    matched.append("name==" + kw)
                elif k and k in field_n:
                    score = max(score, 3.0 * len(k))
                    matched.append("name~" + kw)
            for kw in prod.get("keywords_zh", []):
                k = _norm(kw)
                if k and k in _norm(field):
                    score = max(score, 3.0 * len(k))
                    matched.append("name~" + kw)
            desc_score = 0.0
            for kw in prod.get("keywords", []) + prod.get("keywords_zh", []) + [prod.get("description_zh", "")]:
                if not kw:
                    continue
                if kw.lower() in (desc_n or "").lower() or (_norm(kw) and _norm(kw) in _norm(desc_n)):
                    desc_score += 1.0
            score += desc_score
            if score > best_score or (score == best_score and score > 0 and best is not None
                                      and len(matched) > len(best["matched"])):
                best_score = score
                best = {"producer": prod, "matched": matched, "order": order}
        if best is not None and best_score >= MIN_SCORE:
            pid = best["producer"]["id"]
            value = artifacts.get(pid)
            value, note = _nonempty(value, pid, field, desc, hints.get(pid))
            resolved[field] = value
            trace.append({
                "field": field,
                "matched_producer": pid,
                "score": round(best_score, 2),
                "matched_keywords": best["matched"][:8],
                "value_kind": best["producer"].get("value_kind", ""),
                "non_empty": note,
            })
        else:
            resolved[field] = {
                "status": "not_found",
                "reason": "字段「%s」未匹配到任何可产出内容（最高匹配分 %.1f < 阈值 %.1f）。" % (field, best_score, MIN_SCORE),
                "declared_description": (desc or "")[:400],
            }
            trace.append({"field": field, "matched_producer": None, "score": round(best_score, 2),
                          "status": "not_found"})
    return resolved, trace


def _nonempty(value, pid, field, desc, hint=None):
    extra = {}
    if hint:
        extra["where_to_look"] = hint
    if value is None:
        return dict({"status": "not_found",
                     "reason": "producer「%s」本次运行没有产出内容（输入材料不足或不适用）。" % pid,
                     "declared_description": (desc or "")[:400]}, **extra), False
    if isinstance(value, str):
        if value.strip():
            return value, True
        return dict({"status": "not_found", "reason": "producer「%s」产出为空字符串。" % pid}, **extra), False
    if isinstance(value, (list, dict, tuple)):
        if len(value) > 0:
            return value, True
        return dict({"status": "not_found",
                     "reason": "producer「%s」产出为空集合：本次输入中没有检出该类内容（如实标注，不代表运行失败）。" % pid,
                     "declared_description": (desc or "")[:400]}, **extra), False
    return value, True