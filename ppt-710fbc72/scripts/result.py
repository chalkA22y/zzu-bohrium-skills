"""Emit result.json (output_contract fields + honest status/sources/uncertainty/
change_records) and the page-level evidence map.
"""
import hashlib
import json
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


_FIGTAB_RE = re.compile(r"\b(Figure|Fig\.?|Table|图|表)\s*([0-9]+[A-Za-z]?)\b",
                        re.IGNORECASE)


def _fig_num(ref):
    """Normalize a figure_ref token ('fig:1', 'tab:2', '图1', 'Figure 1') to its
    bare number/letter core ('1', '2a')."""
    s = re.sub(r"^(?:fig|tab|figure|table|图|表)[:\s]*", "", (ref or "").lower())
    return re.sub(r"[^0-9a-z]", "", s)


def build_figure_check(plan, material_text):
    """图号与正文引用一致性校验：每个 slide 的 figure_refs 必须在材料里能
    找到对应的 Figure/Table 声明（否则=引用了一个不存在的图/表编号，即
    '图号与正文引用错位'）；并报告材料里提到但 plan 未引用的图/表编号
    （引用遗漏，仅提示，不降级——不是每张图都必须上镜）。"""
    material = material_text or ""
    material_nums = set()
    for m in _FIGTAB_RE.finditer(material):
        material_nums.add(m.group(2).lower())
    per_slide = []
    stat = {"verified": 0, "unverified": 0, "no_refs": 0}
    used = set()
    for sd in plan.get("slides", []):
        refs = common.as_list(sd.get("figure_refs", []))
        checked = []
        for r in refs:
            num = _fig_num(r)
            found = bool(num) and (num in material_nums)
            used.add(num)
            st = "verified" if found else "unverified"
            checked.append({"ref": r, "status": st})
            if found:
                stat["verified"] += 1
            else:
                stat["unverified"] += 1
        if not refs:
            stat["no_refs"] += 1
        per_slide.append({"title": sd.get("title", ""), "figure_refs": checked})
    unreferenced = sorted(n for n in material_nums if n and n not in used)
    return per_slide, stat, {
        "material_figures": sorted(material_nums),
        "unreferenced_in_plan": unreferenced,
    }


def emit_result(out_dir, case, plan, placement_records, audit, preview_meta,
                evidence_slides, evidence_stat, template_report, notes, spec=None):
    """Write result.json. Returns its path."""
    status = "success"
    uncertainties = list(notes)
    figure_slides, figure_stat, figure_extra = build_figure_check(
        plan, case.get("material_text"))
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
    if figure_stat["unverified"] > 0 and case.get("material_text"):
        status = "partial"
        uncertainties.append("%d figure ref(s) not found in source material "
                             "(图号与正文引用错位)" % figure_stat["unverified"])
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
    # 图号一致性 + 可复跑逐页核对载体
    out["figure_check"] = {"stat": figure_stat,
                           "unreferenced_in_plan": figure_extra["unreferenced_in_plan"]}
    def _sha_bytes(b):
        return hashlib.sha256(b).hexdigest()[:16]
    out["reproducibility"] = {
        "input_fingerprint": {
            "case_json": _sha_bytes(json.dumps(case.get("raw", {}),
                                               sort_keys=True,
                                               ensure_ascii=False).encode("utf-8")),
            "material_text": _sha_bytes((case.get("material_text") or "").encode("utf-8")),
            "plan": _sha_bytes(json.dumps(plan.get("slides", []),
                                          sort_keys=True,
                                          ensure_ascii=False).encode("utf-8")),
        },
        "reproduce_command": "python src/reproduce.py --case <case.json> "
                             "--plan <content_plan.json> --work /app/work --out /app/output",
        "page_inventory": audit.get("page_inventory", []),
    }
    out["_digest"] = {
        "title": plan.get("meta", {}).get("title", ""),
        "research_question": plan.get("meta", {}).get("research_question", ""),
        "status": status,
    }

    common.dump_json(out, os.path.join(out_dir, "result.json"))
    common.dump_json({"slides": evidence_slides, "stat": evidence_stat},
                     os.path.join(out_dir, "evidence_map.json"))
    common.dump_json({"slides": figure_slides, "stat": figure_stat,
                      "unreferenced_in_plan": figure_extra["unreferenced_in_plan"]},
                     os.path.join(out_dir, "figure_check.json"))
    common.dump_text(evidence_markdown(evidence_slides, evidence_stat),
                     os.path.join(out_dir, "evidence_map.md"))
    common.dump_json({"slides": plan.get("slides", []),
                      "meta": plan.get("meta", {}),
                      "source": plan.get("source")},
                     os.path.join(out_dir, "content_plan.json"))
    return os.path.join(out_dir, "result.json")