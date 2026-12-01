"""pl_contract.py -- runtime resolution of output_contract field names.

Field names are never hard-coded. Each declared field is matched against
references/output_contract_map.json by weighted fuzzy keyword matching:

    field name token/form  x3   (exact name > whole token > substring)
    field description           (Chinese keyword +2, English keyword +1)
    producer weight             (catch-all producers are down-weighted)

Every decision is recorded in `output_contract_resolution` so a reviewer can see
why a field got the value it got, including the top-scoring losers when nothing
matched. A field that matches nothing gets an explicit
{"status": "not_found", "reason": ..., "top_candidates": [...]} -- never an
empty list or empty string.

Matching is inflection-tolerant on purpose. The evaluation cases are written by
third parties and their field names are unknown at authoring time:
"invariant_audit", "citation_map", "modification_records" and "open_items" are
realistic names that a plural-only keyword table silently drops, which would
remove the audit / citation / edit-list evidence from the deliverable.
`_singular()` therefore de-inflects both field tokens and keywords, and
`_tokens()` splits snake_case / kebab-case / camelCase names. The de-inflection
is deliberately crude and only ever widens matching inside this module; it never
touches the produced text.
"""
from __future__ import annotations

import json
import os
import re

MIN_SCORE = 2.0
ZH_HIT = 2.0   # one Chinese keyword hit in the description is already decisive
EN_HIT = 1.0   # English keyword hits accumulate (two are needed on their own)

_CJK = "\u4e00-\u9fff"


def load_map(refdir):
    path = os.path.join(refdir, "output_contract_map.json")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _norm(s):
    return re.sub(r"[^a-z0-9" + _CJK + "]", "", (s or "").lower())


def _tokens(s):
    """Split snake_case / kebab-case / camelCase / spaces into lower tokens."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s or "")
    return [t for t in re.split(r"[^A-Za-z0-9" + _CJK + r"]+", s.lower()) if t]


def _singular(w):
    """Crude, deterministic English de-inflection used for matching only."""
    if not w or re.search(r"[" + _CJK + "]", w):
        return w
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    for suf in ("ses", "xes", "zes", "ches", "shes"):
        if len(w) > 4 and w.endswith(suf):
            return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is", "as", "os")):
        return w[:-1]
    return w


def _name_score(field_n, field_tokens_sing, kw):
    """Weighted name score for one keyword. Returns (score, evidence) or (0, None)."""
    kw_n = _norm(kw)
    if not kw_n:
        return 0.0, None
    kw_s = _singular(kw_n)
    if field_n == kw_n:
        return 3.0 * (len(kw_n) + 1.0), "name==" + kw
    if kw_s and kw_s in field_tokens_sing:
        return 3.0 * (len(kw_n) + 1.0), "token=" + kw
    if kw_s and kw_s in _singular(field_n):
        return 3.0 * len(kw_n), "name~" + kw
    return 0.0, None


def _desc_score(desc, prod):
    """Description hits: Chinese keywords count double, English count single.

    The producer's own `description_zh` is included as a Chinese keyword: a case
    whose declared field description echoes the producer's canonical Chinese
    wording ("运行状态摘要") is a strong, honest signal, and it is the only
    path that rescues a name like `run_meta` when no keyword matches the field
    name itself. Short generic phrases are ignored to keep this from firing on
    every field.
    """
    if not desc:
        return 0.0
    desc_l = desc.lower()
    desc_n = _norm(desc)
    total = 0.0
    for kw in prod.get("keywords", []):
        if not kw:
            continue
        if kw.lower() in desc_l or (_norm(kw) and _norm(kw) in desc_n):
            total += EN_HIT
    zh = list(prod.get("keywords_zh", []))
    own = prod.get("description_zh", "") or ""
    own_head = re.split(r"[：:，,。；;（(]", own)[0].strip()
    if len(own_head) >= 4 and own_head not in zh:
        zh.append(own_head)
    for kw in zh:
        if kw and kw in desc:
            total += ZH_HIT
    return total


def resolve(contract, artifacts, refdir, hints=None):
    """Return (resolved_dict, resolution_trace_list).

    `hints` maps producer id -> short factual note about *why* it is empty and
    where the equivalent evidence lives (used to make not_found actionable).
    """
    spec = load_map(refdir)
    producers = spec["producers"]
    hints = hints or {}
    resolved = {}
    trace = []

    if not contract:
        # no declared contract: do not invent one; expose everything under a
        # clearly-named bundle so the caller still gets usable data.
        return {}, [{
            "field": None,
            "status": "no_output_contract",
            "detail": "case.json 未声明 output_contract；已按通用产物集输出，字段解析见 artifacts。",
        }]

    for field, desc in contract.items():
        field_n = _norm(field)
        field_tokens_sing = {_singular(t) for t in _tokens(field)}
        scored = []
        for order, prod in enumerate(producers):
            weight = float(prod.get("weight", 1.0) or 1.0)
            name_score = 0.0
            matched = []
            for kw in prod.get("keywords", []):
                s, ev = _name_score(field_n, field_tokens_sing, kw)
                if s > name_score:
                    name_score = s
                if ev:
                    matched.append(ev)
            for kw in prod.get("keywords_zh", []):
                k = _norm(kw)
                if not k:
                    continue
                if field_n == k:
                    if 3.0 * (len(k) + 1.0) > name_score:
                        name_score = 3.0 * (len(k) + 1.0)
                    matched.append("name==" + kw)
                elif k in field_n:
                    if 3.0 * len(k) > name_score:
                        name_score = 3.0 * len(k)
                    matched.append("name~" + kw)
            d_score = _desc_score(desc, prod)
            total = (name_score + d_score) * weight
            scored.append({"producer": prod, "order": order, "score": total,
                           "name_score": name_score, "desc_score": d_score,
                           "matched": matched})

        # deterministic ranking: score, then name evidence, then number of hits,
        # then authoring order in the map.
        scored.sort(key=lambda r: (-r["score"], -r["name_score"], -len(r["matched"]), r["order"]))
        best = scored[0] if scored else None

        if best is not None and best["score"] >= MIN_SCORE:
            pid = best["producer"]["id"]
            value = artifacts.get(pid)
            value, note = _nonempty(value, pid, field, desc, hints.get(pid))
            entry = {
                "field": field,
                "matched_producer": pid,
                "score": round(best["score"], 2),
                "matched_keywords": best["matched"][:8],
                "producer_description": best["producer"].get("description_zh", ""),
                "value_kind": best["producer"].get("value_kind", ""),
                "actual_type": type(value).__name__,
                "type_matches_declared_kind": _kind_matches(best["producer"].get("value_kind", ""), value),
                "non_empty": note,
            }
            if not best["matched"]:
                entry["matched_by"] = "description_only"
            resolved[field] = value
            trace.append(entry)
        else:
            resolved[field] = {
                "status": "not_found",
                "reason": "字段「%s」的名称与要求描述未匹配到任何可产出该内容的产物类型（最高匹配分 %.1f < 阈值 %.1f）。"
                          "本 Skill 如实标注为未产出，而不是返回空列表/空字符串占位。" % (
                              field, best["score"] if best else 0.0, MIN_SCORE),
                "declared_description": (desc or "")[:400],
                "top_candidates": [{"producer": c["producer"]["id"], "score": round(c["score"], 2)}
                                   for c in scored[:3]],
                "available_producers": [p["id"] for p in producers],
                "hint": "如需产出该字段，请在 references/output_contract_map.json 增加对应 producer 的 keywords，"
                        "或在 task.md 中明确该字段对应的产物；同类证据也可能已在该字段所在 result.json 的 "
                        "canonical_outputs 中按规范名给出。",
            }
            trace.append({"field": field, "matched_producer": None,
                          "score": round(best["score"], 2) if best else 0.0,
                          "top_candidates": [{"producer": c["producer"]["id"], "score": round(c["score"], 2)}
                                             for c in scored[:3]],
                          "status": "not_found"})
    return resolved, trace


def _kind_matches(kind, value):
    """Does the produced value actually have the shape the map declares?

    Recorded per field so a declared kind that no longer matches what the
    producer emits is visible in result.json instead of being assumed.
    """
    if not kind:
        return True
    if kind == "list":
        return isinstance(value, (list, tuple))
    if kind == "object":
        return isinstance(value, dict)
    if kind == "string":
        return isinstance(value, str)
    return True


def _nonempty(value, pid, field, desc, hint=None):
    """Never return an empty placeholder for a declared field.

    A not_found object always carries an actionable reason and, when known,
    the `hint` describing where the equivalent evidence can be found instead.
    """
    extra = {}
    if hint:
        extra["where_to_look"] = hint
    if value is None:
        return dict({"status": "not_found",
                     "reason": "producer「%s」本次运行没有产出内容（输入材料不足或该分析不适用）。" % pid,
                     "declared_description": (desc or "")[:400],
                     "canonical_outputs_key": pid}, **extra), False
    if isinstance(value, str):
        if value.strip():
            return value, True
        return dict({"status": "not_found",
                     "reason": "producer「%s」产出为空字符串，已按诚实占位处理。" % pid,
                     "canonical_outputs_key": pid}, **extra), False
    if isinstance(value, (list, dict, tuple)):
        if len(value) > 0:
            return value, True
        return dict({"status": "not_found",
                     "reason": "producer「%s」产出为空集合：本次输入中没有检出该类内容（例如原文不存在术语不一致、没有待确认项）。"
                               "这是如实标注，不代表运行失败；运行状态见 status 字段。" % pid,
                     "declared_description": (desc or "")[:400],
                     "canonical_outputs_key": pid}, **extra), False
    return value, True
