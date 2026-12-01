"""Naive no-skill baseline (automated proxy, NOT an LLM).

It concatenates supplied material sentences and lists references without
grouping, citation binding, provenance, gap derivation, or alignment checks.
This exists only to make the skill's structural gain reproducible.
"""
from __future__ import annotations

from typing import Any, Dict, List

from schema import load_case
from textutil import normalize_ws, split_sentences


def build_baseline(case_path, task_path=None) -> Dict[str, Any]:
    case = load_case(case_path, task_path)
    mats = case.get("materials", [])
    refs = case.get("references", [])

    bg = []
    for m in mats[:1]:
        bg.extend(split_sentences(m.get("text", ""))[:3])
    if not bg:
        bg = ["This topic has attracted wide attention in recent years."]

    rw = []
    for r in refs:
        if isinstance(r.get("raw"), str) and r["raw"].strip():
            rw.append("- " + r["raw"])
        else:
            bits = [r.get("authors", ""), str(r.get("year") or ""), r.get("title", "")]
            rw.append("- " + " ".join(b for b in bits if b).strip())
    if not rw:
        rw = ["- (no references supplied)"]

    gaps = case.get("gaps_raw") or ["Further research is needed to address remaining challenges."]
    conts = case.get("contributions_raw") or ["We propose a new approach to the problem."]

    sec = {
        "background": {"heading": "1. Research Background", "text": " ".join(bg), "claims": []},
        "related_work": {"heading": "2. Related Work", "text": "\n".join(rw),
                         "claims": [], "comparison_table": [], "groups": []},
        "research_gap": {"heading": "3. Research Gap", "text": "\n".join(str(g) for g in gaps),
                         "claims": [], "derivation": []},
        "contributions": {"heading": "4. Contributions", "text": "\n".join(str(c) for c in conts),
                          "claims": [], "items": []},
    }
    items = [{"ref_id": r["id"], "label": r["id"], "cited": False,
              "title": r.get("title", ""), "authors": r.get("authors", ""),
              "year": r.get("year", ""), "venue": r.get("venue", "")} for r in refs]
    return {
        "case_id": case.get("case_id"),
        "status": "ok" if mats else "partial",
        "baseline_kind": "naive_concat_proxy (not an LLM; for reproducible structural comparison only)",
        "manuscript": {"sections": sec},
        "sections": sec,
        "provenance": [],
        "citation_coverage": {"total_references": len(items), "cited_references": [],
                              "uncited_references": [i["ref_id"] for i in items],
                              "coverage_rate": 0.0, "orphan_citations": [], "items": items},
        "citations": items,
        "change_log": [], "uncertainty": [],
        "human_confirmation": [], "material_gaps": [], "anomalies": [],
    }
