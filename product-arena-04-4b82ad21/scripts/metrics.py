"""Objective, reproducible structural metrics for a result.json object.

These metrics measure verifiability/structure, not prose quality. They are
used to compare the skill pipeline against a naive no-skill baseline.
"""
from __future__ import annotations

from typing import Any, Dict, List


def _sections(result: Dict[str, Any]) -> Dict[str, Any]:
    return (result.get("manuscript") or {}).get("sections") or result.get("sections") or {}


def compute_metrics(result: Dict[str, Any]) -> Dict[str, Any]:
    sec = _sections(result)
    keys = ["background", "related_work", "research_gap", "contributions"]
    present = [k for k in keys if isinstance(sec.get(k), dict)]
    nonempty = [k for k in present if str(sec[k].get("text", "")).strip() and
                "did not contain text" not in str(sec[k].get("text", "")) and
                "未提供文献库" not in str(sec[k].get("text", ""))]

    prov = result.get("provenance") or []
    claims = []
    for k in keys:
        if isinstance(sec.get(k), dict):
            claims.extend(sec[k].get("claims") or [])
    claims_with_cite = [c for c in claims if c.get("ref_ids") or c.get("ref_id") or c.get("citation_ids")]
    claim_ids = {c.get("claim_id") for c in claims if c.get("claim_id")}
    prov_ids = {p.get("claim_id") for p in prov if p.get("claim_id")}

    refs = (result.get("citation_coverage") or {}).get("items") or []
    cited = [r for r in refs if r.get("cited")]
    coverage = (len(cited) / len(refs)) if refs else 0.0

    gaps = (sec.get("research_gap") or {}).get("derivation") or []
    gap_evidence = [g for g in gaps if g.get("evidence_refs")]
    conts = (sec.get("contributions") or {}).get("items") or []
    cont_aligned = [c for c in conts if c.get("evidence_units")]

    unc = result.get("uncertainty") or []
    anomalies = result.get("anomalies") or []
    gd = result.get("gap_derivation") or gaps

    def ratio(a: int, b: int) -> float:
        return round(a / b, 4) if b else 0.0

    return {
        "sections_present": len(present),
        "sections_present_list": present,
        "sections_nonempty": len(nonempty),
        "sections_nonempty_list": nonempty,
        "claim_count": len(claims),
        "claims_with_citation": len(claims_with_cite),
        "citation_binding_rate": ratio(len(claims_with_cite), len(claims)),
        "provenance_rows": len(prov),
        "provenance_coverage": ratio(len(claim_ids & prov_ids), len(claim_ids)),
        "reference_count": len(refs),
        "cited_reference_count": len(cited),
        "reference_coverage": round(coverage, 4),
        "gap_count": len(gaps),
        "gaps_with_evidence": len(gap_evidence),
        "gap_evidence_rate": ratio(len(gap_evidence), len(gaps)),
        "contribution_count": len(conts),
        "contributions_with_evidence": len(cont_aligned),
        "contribution_alignment_rate": ratio(len(cont_aligned), len(conts)),
        "uncertainty_items": len(unc),
        "anomaly_items": len(anomalies),
        "has_change_log": bool(result.get("change_log")),
        "has_human_confirmation": bool(result.get("human_confirmation") is not None),
        "status": result.get("status"),
    }
