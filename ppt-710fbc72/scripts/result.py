"""Emit result.json (output_contract fields + honest status/sources/uncertainty/
change_records) and the page-level evidence map.
"""
import os
import re

from . import common

# canonical slots this pipeline produces. keywords are matched by STEM
# (substring, case-insensitive, common suffixes like s/_/- stripped), so
# "preview" matches "previews". Order per list = most-specific first.
PRODUCERS = {
    "presentation": ["presentation", "pptx", "deck", "slide file", "editable deck"],
    "evidence_map": ["evidence", "page_evidence", "source map", "provenance",
                     "citation", "mapping", "traceability"],
    "format_check": ["format", "layout check", "style check", "audit",
                     "consistency", "font check"],
    "previews": ["preview", "render", "export", "png", "pdf", "screenshot"],
    "outline": ["outline", "page plan", "slide plan", "storyboard", "structure",
                "narrative"],
    "statistics": ["statistics", "stats", "summary", "metrics"],
    "sources": ["source", "reference", "material"],
}


def _stem(s):
    s = (s or "").lower()
    s = re.sub(r"[_\-\s]+", " ", s)
    # strip trailing plural/underscore noise for the field name
    return s


def _kw_hits(text, keywords):
    t = _stem(text)
    hits = []
    for kw in keywords:
        if _stem(kw) in t:
            hits.append(kw)
    return hits


def resolve_contract(output_contract, artifacts):
    """Map each output_contract field to a canonical slot by weighted keyword
    matching: field NAME (weight 3) + requirement DESCRIPTION (weight 1), with
    most-specific producers winning ties. Unmatchable fields get an explicit
    not_found marker (never a fake value)."""
    resolution = []
    for field, req in (output_contract or {}).items():
        desc = ""
        if isinstance(req, str):
            desc = req
        elif isinstance(req, dict):
            desc = str(req.get("description") or req.get("type") or "")
        best_slot = None
        best_score = 0
        best_kws = []
        for slot, kws in PRODUCERS.items():
            f_hits = _kw_hits(field, kws)
            d_hits = _kw_hits(desc, kws)
            score = 3 * len(f_hits) + 1 * len(d_hits)
            if score > best_score:
                best_slot, best_score, best_kws = slot, score, f_hits + d_hits
        slot = best_slot
        if slot is None:
            # last resort: any artifact key substring-matching the field
            for k in artifacts:
                if _stem(k) in _stem(field) or _stem(field) in _stem(k):
                    slot = k
                    break
        if slot:
            present = slot in artifacts and artifacts[slot] not in (None, "", [], {})
            resolution.append({"field": field, "matched_slot": slot,
                               "score": 1 if present else 0,
                               "match_score": best_score,
                               "matched_keywords": best_kws})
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
                evidence_slides, evidence_stat, template_report, notes, spec=None):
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
    if not preview_meta.get("native_pdf"):
        uncertainties.append("no native Office render (preview is %s; use the "
                             "platform office-renderer tool or LibreOffice for a "
                             "true render)" % preview_meta["preview_kind"])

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
    out["font_env"] = common.font_env_report(spec or {})
    pc = audit.get("placeholder_coverage", {})
    out["change_records"] = [
        {"action": "template_applied", "detail": template_report},
        {"action": "slides_built", "detail": {"count": len(placement_records),
                                              "plan_source": plan.get("source")}},
        {"action": "placeholder_and_footer", "detail": {
            "slides_styled": pc.get("slides_styled"),
            "managed_slides": pc.get("managed_slides"),
            "footer_cloned": [r.get("footer_placeholders_cloned", 0)
                              for r in placement_records]}},
        {"action": "format_audit", "detail": {"errors": audit["issue_count"]["error"],
                                              "warnings": audit["issue_count"]["warn"],
                                              "overflow": audit["overflow_count"]}},
        {"action": "evidence_map", "detail": evidence_stat},
        {"action": "preview", "detail": {"kind": preview_meta.get("preview_kind"),
                                         "native_pdf": preview_meta.get("native_pdf")}},
    ]
    out["statistics"] = {
        "slides": len(placement_records),
        "slides_styled": pc.get("slides_styled"),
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