"""End-to-end orchestrator.

    case.json / task.md  --(ingest)-->  case + material
            --(source_index)-->        index
            --(plan: authored or skeleton)-->
            --(validate_plan)-->       traceability verdict
            --(build_pptx)-->          editable .pptx
            --(evidence_map)-->        evidence mapping (json + md)
            --(render_preview)-->      PNG previews
            --(emit_result)-->         result.json

This module is import-safe (no heavy deps at import time) so `reproduce.py`
can import it, locate things lazily, and produce a partial result early.
"""
import os
import time

from . import common
from . import ingest, source_index, skeleton, validate_plan, build_pptx
from . import evidence_map, render_preview, emit_result


def run(case_path, plan_path=None, work_dir=None, out_dir=None):
    os.makedirs(work_dir or "/app/work", exist_ok=True)
    os.makedirs(out_dir or "/app/output", exist_ok=True)
    work_dir = os.path.abspath(work_dir or "/app/work")
    out_dir = os.path.abspath(out_dir or "/app/output")

    case = ingest.parse_case(case_path)
    material = ingest.extract_material(case, work_dir)
    index = source_index.build_index(material)

    # --- early partial deliverable: dump sources so nothing is lost if a
    # later step fails (honest-partial rule) ---
    common.dump_json({"case_id": case["case_id"], "status": "in_progress",
                      "material_errors": material["errors"],
                      "documents": [d.get("path") for d in material["documents"]]},
                     os.path.join(out_dir, "result.json"))

    status = "success"
    uncertainty = list(material["errors"])
    change_records = []

    if plan_path and os.path.isfile(plan_path):
        plan = common.load_json(plan_path)
        plan.setdefault("meta", {})
        plan["meta"].setdefault("generation", "authored")
    else:
        plan = skeleton.build_skeleton(material, index, case.get("constraints", {}))
        change_records.append("no content_plan provided; used deterministic "
                              "skeleton (structural extraction only)")

    if not material["full_text"]:
        status = "partial"
        uncertainty.append("no extractable material text; result is skeleton-only "
                           "and cannot be evidence-verified")

    validation = validate_plan.validate_plan(plan, material, index)

    pptx_path = os.path.join(out_dir, "presentation.pptx")
    build_pptx.build(plan, pptx_path)
    change_records.append({"step": "build_pptx", "output": pptx_path})

    em = evidence_map.build(plan, validation)
    common.dump_json(em, os.path.join(out_dir, "evidence_map.json"))
    common.dump_text(evidence_map.to_markdown(em),
                     os.path.join(out_dir, "evidence_map.md"))

    previews, preview_kind, preview_notes = render_preview.render(
        plan, pptx_path, os.path.join(out_dir, "previews"))

    # --- status downgrade if traceability is broken ---
    stats = validation["stats"]
    if plan.get("meta", {}).get("generation") == "skeleton":
        # deterministic skeleton is an honest draft, never a full deliverable
        status = "partial"
        uncertainty.append("skeleton generation: structural extraction only; "
                           "research question / methods / results / limitations "
                           "were not semantically identified")
    if stats["evidence_total"] == 0 and plan.get("meta", {}).get("generation") == "authored":
        status = "partial"
        uncertainty.append("authored plan has no evidence items; claims are "
                           "not traceable to source")
    if stats["unverified"] > 0:
        if status == "success":
            status = "partial"
        uncertainty.append("%d evidence quote(s) could not be located verbatim "
                           "in the source (see evidence_map.json issues)" %
                           stats["unverified"])

    sources = []
    for d in material["documents"]:
        sources.append({
            "path": d.get("path", ""),
            "kind": d.get("kind", ""),
            "pages": len(d.get("pages", []) or []),
            "error": d.get("error"),
        })

    ctx = {
        "plan": plan,
        "validation": validation,
        "evidence_map": em,
        "pptx": pptx_path,
        "previews": previews,
        "preview_kind": preview_kind,
        "preview_notes": preview_notes,
        "sources": sources,
        "case_id": case["case_id"],
        "status": status,
        "uncertainty": uncertainty,
        "change_records": change_records,
        "contract": case["output_contract"],
    }
    result = emit_result.build_result(ctx)
    result["_ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    common.dump_json(result, os.path.join(out_dir, "result.json"))

    # also save a readable digest alongside the deck
    digest = {
        "title": plan["meta"].get("title", ""),
        "narrative": plan["meta"].get("narrative_line", ""),
        "stats": stats,
        "status": status,
        "pptx": pptx_path,
        "previews": previews,
    }
    common.dump_json(digest, os.path.join(out_dir, "_digest.json"))
    return result