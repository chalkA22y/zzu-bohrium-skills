"""Emit result.json (output_contract fields + honest status/sources/uncertainty/
change_records) and the page-level evidence map.
"""
import os

from . import common

# canonical slots this pipeline produces
PRODUCERS = {
    "presentation": ["presentation_path", "pptx", "presentation", "deck"],
    "evidence_map": ["evidence_map", "page_evidence", "evidence"],
    "format_check": ["format_check", "format_report", "format", "layout_check"],
    "previews": ["previews", "preview", "render", "export"],
    "outline": ["outline", "page_plan", "slides", "slide_plan", "structure"],
    "statistics": ["statistics", "summary", "stats"],
    "sources": ["sources"],
}


def resolve_contract(output_contract, artifacts):
    """Map each output_contract field to a canonical slot by keywords. A field
    that cannot be matched gets an explicit not_found marker (never a fake)."""
    resolution = []
    for field, req in (output_contract or {}).items():
        fl = field.lower()
        matched = None
        for slot, kws in PRODUCERS.items():
            if any(kw in fl for kw in kws):
                matched = slot
                break
        if not matched:
            # fall back: any artifact key that substring-matches the field
            for k in artifacts:
                if k.lower() in fl or fl in k.lower():
                    matched = k
                    break
        if matched:
            present = matched in artifacts and artifacts[matched] not in (None, "", [], {})
            resolution.append({"field": field, "matched_slot": matched,
                               "score": 1 if present else 0,
                               "matched_keywords": []})
        else:
            resolution.append({"field": field, "matched_slot": None, "score": 0,
                               "matched_keywords": [],
                               "reason": "no producer matched contract field"})
    return resolution


def build_evidence_map(plan, material_text):
    """Per-slide evidence map with verbatim-quote verification against source."""
    norm_mat = common.norm(material_text) if material_text else ""
    slides_out = []
    stat = {"verified": 0, "fuzzy": 0, "unverified": 0, "no_evidence": 0}
    for sd in plan.get("slides", []):
        evs = []
        for ev in common.as_list(sd.get("evidence", [])):
            if not isinstance(ev, dict):
                continue
            q = ev.get("quote", "")
            norm_q = common.norm(q)
            if not q:
                status = "empty"
            elif not norm_mat:
                status = "no_material"
            elif norm_q in norm_mat:
                status = "verified"
            elif norm_q[:60] in norm_mat or norm_q[-60:] in norm_mat:
                status = "fuzzy"
            else:
                status = "unverified"
            evs.append({"quote": q, "source_id": ev.get("source_id", ""),
                        "status": status})
            if status == "verified":
                stat["verified"] += 1
            elif status == "fuzzy":
                stat["fuzzy"] += 1
            elif status == "unverified":
                stat["unverified"] += 1
        if not evs:
            stat["no_evidence"] += 1
        slides_out.append({
            "title": sd.get("title", ""),
            "role": sd.get("role", "content"),
            "claim": sd.get("claim", ""),
            "locators": [e.get("source_id", "") for e in
                         common.as_list(sd.get("evidence", []))
                         if isinstance(e, dict) and e.get("source_id")],
            "figure_refs": common.as_list(sd.get("figure_refs", [])),
            "evidence": evs,
        })
    return slides_out, stat


def evidence_markdown(slides_out, stat):
    L = ["# Page-level evidence map", "",
         "- verified: %d" % stat["verified"],
         "- fuzzy: %d" % stat["fuzzy"],
         "- unverified: %d" % stat["unverified"],
         "- slides without evidence: %d" % stat["no_evidence"], ""]
    for i, s in enumerate(slides_out, 1):
        L.append("## Slide %d — %s" % (i, s["title"]))
        L.append("- claim: %s" % (s["claim"] or "(none)"))
        L.append("- locators: %s" % (", ".join(s["locators"]) or "(none)"))
        for e in s["evidence"]:
            L.append("  - [%s] %s ← %s" % (e["status"], e["source_id"], e["quote"][:80]))
    return "\n".join(L) + "\n"


def emit_result(out_dir, case, plan, placement_records, audit, preview_meta,
                evidence_slides, evidence_stat, template_report, notes):
    """Write result.json. Returns its path."""
    status = "success"
    uncertainties = list(notes)
    if case.get("errors"):
        status = "partial"
        uncertainties.append("case errors: %s" % "; ".join(case["errors"]))
    if not case.get("material_text"):
        status = "partial"
        uncertainties.append("no source material text extracted")
    if audit["issue_count"]["error"] > 0:
        status = "partial"
        uncertainties.append("format_check errors: %d" % audit["issue_count"]["error"])
    if evidence_stat["unverified"] > 0 and case.get("material_text"):
        status = "partial"
        uncertainties.append("%d unverified evidence quote(s)" % evidence_stat["unverified"])
    if preview_meta.get("preview_kind") != "native-office":
        uncertainties.append("preview is %s (not a native Office render)" %
                             preview_meta["preview_kind"])

    artifacts = {
        "presentation": "presentation.pptx",
        "evidence_map": "evidence_map.json",
        "format_check": "format_check.json",
        "previews": preview_meta,
        "outline": plan.get("slides", []),
    }

    out = {}
    out["case_id"] = case["case_id"]
    # lift output_contract fields top-level
    resolution = resolve_contract(case.get("output_contract", {}), artifacts)
    for r in resolution:
        field = r["field"]
        slot = r["matched_slot"]
        if slot and slot in artifacts and artifacts[slot] not in (None, "", [], {}):
            out[field] = artifacts[slot]
        else:
            out[field] = {"status": "not_found" if not slot else "empty",
                          "reason": r.get("reason", "no matching artifact")}

    out["output_contract_resolution"] = resolution
    out["presentation_path"] = "presentation.pptx"
    out["status"] = status
    out["sources"] = case["sources"]
    out["uncertainty"] = uncertainties
    out["change_records"] = [
        {"action": "template_applied", "detail": template_report},
        {"action": "slides_built", "detail": {"count": len(placement_records),
                                              "plan_source": plan.get("source")}},
        {"action": "format_audit", "detail": {"errors": audit["issue_count"]["error"],
                                              "warnings": audit["issue_count"]["warn"],
                                              "overflow": audit["overflow_count"]}},
        {"action": "evidence_map", "detail": evidence_stat},
        {"action": "preview", "detail": {"kind": preview_meta.get("preview_kind")}},
    ]
    out["statistics"] = {
        "slides": len(placement_records),
        "format_errors": audit["issue_count"]["error"],
        "format_warnings": audit["issue_count"]["warn"],
        "overflow_estimate": audit["overflow_count"],
        "evidence_verified": evidence_stat["verified"],
        "evidence_unverified": evidence_stat["unverified"],
        "plan_source": plan.get("source"),
        "slide_size_ok": audit.get("slide_size_ok", False),
        "theme_fonts_roundtrip_ok": audit.get("theme_fonts_roundtrip_ok", False),
    }
    out["_digest"] = {
        "title": plan.get("meta", {}).get("title", ""),
        "research_question": plan.get("meta", {}).get("research_question", ""),
        "status": status,
    }

    common.dump_json(out, os.path.join(out_dir, "result.json"))
    common.dump_json({"slides": evidence_slides, "stat": evidence_stat},
                     os.path.join(out_dir, "evidence_map.json"))
    common.dump_text(evidence_markdown(evidence_slides, evidence_stat),
                     os.path.join(out_dir, "evidence_map.md"))
    common.dump_json({"slides": plan.get("slides", []),
                      "meta": plan.get("meta", {}),
                      "source": plan.get("source")},
                     os.path.join(out_dir, "content_plan.json"))
    return os.path.join(out_dir, "result.json")