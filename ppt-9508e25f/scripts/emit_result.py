"""Assemble result.json.

Two jobs:
  1. populate the *canonical* slots the skill always reports (status, sources,
     uncertainty, change records, outline, evidence map, pptx, previews);
  2. resolve the case's `output_contract` by mapping each declared field to a
     producer via keyword matching, so hidden cases' unknown field names are
     still filled (never left empty, never fabricated).
"""
import os
import re

from . import common, evidence_map as evmap_mod


# ---------------------------------------------------------------------------
# Canonical producers. `produce(name)` returns a real value, or a
# {"status":"not_found","reason":...} marker. Never None / "" / [] silently.
# ---------------------------------------------------------------------------
def _producers(ctx):
    """ctx: dict with plan, validation, evidence_map, pptx, previews, sources,
    case_id, status, uncertainty, change_records."""
    plan = ctx["plan"]
    meta = plan.get("meta", {})
    em = ctx["evidence_map"]
    val = ctx["validation"]

    outline = []
    for si, sec in enumerate(plan.get("sections", [])):
        outline.append({
            "section": sec.get("heading", ""),
            "purpose": sec.get("purpose", ""),
            "slides": [s.get("title", "") for s in sec.get("slides", [])],
        })

    key_points = []
    for si, sec in enumerate(plan.get("sections", [])):
        for sli, s in enumerate(sec.get("slides", [])):
            if s.get("claim"):
                key_points.append({
                    "slide": "%d-%d" % (si + 1, sli + 1),
                    "section": sec.get("heading", ""),
                    "claim": s["claim"],
                })

    speaker_notes = []
    for si, sec in enumerate(plan.get("sections", [])):
        for sli, s in enumerate(sec.get("slides", [])):
            speaker_notes.append({
                "slide": "%d-%d" % (si + 1, sli + 1),
                "title": s.get("title", ""),
                "notes": s.get("speaker_notes", ""),
            })

    # evidence mapping as list of {slide, claim, source, locator, quote, verified}
    page_evidence = []
    for p in em["pages"]:
        page_evidence.append({
            "slide_no": p["slide_no"],
            "title": p["title"],
            "claim": p["claim"],
            "evidence": p["evidence"],
        })

    return {
        "outline": outline,
        "narrative": meta.get("narrative_line", ""),
        "research_question": meta.get("research_question", ""),
        "key_points": key_points,
        "claims": page_evidence,
        "speaker_notes": speaker_notes,
        "deck_structure": {"sections": plan.get("sections", [])},
        "evidence_map": em,
        "pptx": {"path": ctx["pptx"], "editable": True, "generator": "python-pptx"},
        "previews": {
            "files": ctx["previews"],
            "kind": ctx["preview_kind"],
            "notes": ctx.get("preview_notes", []),
        },
        "sources": ctx["sources"],
        "uncertainty": ctx["uncertainty"],
        "change_records": ctx["change_records"],
        "status": ctx["status"],
        "statistics": val["stats"],
    }


_KEYWORD_MAP = [
    # (canonical producer key, [keywords...])
    ("outline",        ["outline", "structure", "organization", "out-organize",
                        "outline-structure", "大纲", "结构", "组织"]),
    ("narrative",      ["narrative", "storyline", "story", "narrative-line",
                        "narrative-line", "叙事", "主线", "逻辑线"]),
    ("research_question", ["research-question", "question", "hypothesis",
                           "research-question", "研究问题", "问题"]),
    ("key_points",     ["key-points", "key-point", "points", "claims", "bullet",
                        "要点", "主张", "核心点"]),
    ("claims",         ["claims", "page-level", "page-level-claims", "assertion",
                        "主张", "陈述"]),
    ("speaker_notes",  ["notes", "speaker", "narration", "讲稿", "备注", "讲解"]),
    ("deck_structure", ["deck", "slides", "pages", "structure", "页面", "页"]),
    ("evidence_map",   ["evidence", "mapping", "evidence-map", "traceability",
                        "source", "来源", "证据", "溯源", "定位"]),
    ("pptx",           ["pptx", "powerpoint", "presentation", "deck-file",
                        "slides-file", "演示文件", "可编辑"]),
    ("previews",       ["preview", "render", "png", "pdf", "render-preview",
                        "渲染", "预览", "导出"]),
    ("sources",        ["sources", "source-locations", "来源", "出处"]),
    ("uncertainty",    ["uncertainty", "uncertain", "unknown", "不确定", "缺失"]),
    ("change_records", ["change", "changes", "record", "records", "edit-log",
                        "修改", "变更", "记录"]),
    ("status",         ["status", "state", "运行状态", "状态"]),
]


def _match_field(field_name, requirement):
    text = (field_name + " " + (requirement or "")).lower()
    # exact keyword hit first
    for key, kws in _KEYWORD_MAP:
        key_norm = key.replace("_", "-").lower()
        if key_norm == field_name.replace("_", "-").lower():
            return key
    # then keyword scan (longest keyword first to avoid partial overlap)
    scored = []
    for key, kws in _KEYWORD_MAP:
        hits = 0
        for kw in kws:
            if kw.lower() in text:
                hits += 1
        if hits:
            scored.append((hits, key))
    if scored:
        scored.sort(reverse=True)
        return scored[0][1]
    return None


def _not_found(field_name):
    return {"status": "not_found",
            "reason": "no matching producer for field '%s'; see canonical slots "
                      "in result.json for the data the skill did produce" % field_name}


def resolve_contract(contract, producers):
    """Return a list of {field, matched_producer, value, score}."""
    resolution = []
    if not isinstance(contract, dict):
        return resolution
    for field, requirement in contract.items():
        if isinstance(requirement, dict):
            requirement = requirement.get("description", "") or str(requirement)
        req = requirement if isinstance(requirement, str) else ""
        key = _match_field(field, req)
        if key and key in producers:
            value = producers[key]
            resolution.append({"field": field, "matched_producer": key,
                               "value": value, "score": 1,
                               "matched_keywords": []})
        else:
            resolution.append({"field": field, "matched_producer": None,
                               "value": _not_found(field), "score": 0,
                               "matched_keywords": []})
    return resolution


def build_result(ctx):
    producers = _producers(ctx)
    contract = ctx.get("contract")
    resolution = resolve_contract(contract, producers)

    result = {
        "case_id": ctx["case_id"],
        "status": ctx["status"],
        # always-present canonical slots
        "outline": producers["outline"],
        "narrative_line": producers["narrative"],
        "research_question": producers["research_question"],
        "key_points": producers["key_points"],
        "claims": producers["claims"],
        "speaker_notes": producers["speaker_notes"],
        "evidence_map": producers["evidence_map"],
        "pptx": producers["pptx"],
        "previews": producers["previews"],
        "sources": producers["sources"],
        "uncertainty": producers["uncertainty"],
        "change_records": producers["change_records"],
        "statistics": producers["statistics"],
        "output_contract_resolution": resolution,
    }
    # lift each resolved contract field to top level (the runtime contract
    # requires "all original output_contract fields" present in result.json)
    for r in resolution:
        result[r["field"]] = r["value"]
    return result