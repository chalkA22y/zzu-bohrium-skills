"""Orchestrate the full flow: ingest -> spec -> plan -> template -> adapt ->
format_check -> preview -> result.json.
"""
import os
import traceback

from . import common, ingest, plan, template, adapt, format_check, preview, result


def _write_in_progress(out_dir, case_id):
    common.dump_json({"case_id": case_id, "status": "in_progress",
                      "note": "partial skeleton written on entry (crash-safe)"},
                     os.path.join(out_dir, "result.json"))


def run(case_path, plan_path=None, work_dir="/app/work", out_dir="/app/output"):
    common.setup_utf8_stdio()
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    case = ingest.parse_case(case_path)
    _write_in_progress(out_dir, case["case_id"])

    if plan_path and os.path.isfile(plan_path):
        try:
            case["provided_plan"] = common.load_json(plan_path)
        except Exception as e:
            case["provided_plan"] = None
            case.setdefault("errors", []).append("plan JSON parse error: %s" % e)

    spec, tpl_path = template.resolve_spec(case)
    notes = []

    # Build plan (agent-provided if valid, else deterministic skeleton).
    plan_obj, pnotes = plan.build_plan(case)
    notes += pnotes
    plan_obj.setdefault("_figures", case["figures"])

    # Create/load the presentation.
    from pptx import Presentation
    if tpl_path and os.path.isfile(tpl_path):
        try:
            prs = Presentation(tpl_path)
            spec["_layout_map"] = template.discover_layout_map(prs)
            notes.append("loaded external template %s; layouts discovered by name" % tpl_path)
            # still apply theme + keep its slide content intact (adapt APPENDS)
            template_report = template.build_template(prs, spec)
        except Exception as e:
            prs = Presentation()
            spec["_layout_map"] = spec["layout_roles"]
            template_report = template.build_template(prs, spec)
            notes.append("could not load template %s (%s); built default" % (tpl_path, e))
    else:
        prs = Presentation()
        spec["_layout_map"] = spec["layout_roles"]
        template_report = template.build_template(prs, spec)

    # Adapt content into layouts.
    try:
        placement_records = adapt.build_deck(prs, spec, plan_obj)
    except Exception as e:
        placement_records = []
        notes.append("adapt error: %s" % e)
        traceback.print_exc()

    pptx_path = os.path.join(out_dir, "presentation.pptx")
    prs.save(pptx_path)

    # Format audit + previews + evidence + result.
    audit = format_check.audit(pptx_path, spec)
    common.dump_json(audit, os.path.join(out_dir, "format_check.json"))
    common.dump_text(format_check.markdown(audit),
                     os.path.join(out_dir, "format_check.md"))

    try:
        preview_meta = preview.render_deck(pptx_path, out_dir, spec)
    except Exception as e:
        preview_meta = {"preview_kind": "unavailable", "note": "preview render failed: %s" % e}
        notes.append(preview_meta["note"])

    evidence_slides, evidence_stat = result.build_evidence_map(plan_obj,
                                                               case["material_text"])
    rpath = result.emit_result(out_dir, case, plan_obj, placement_records, audit,
                               preview_meta, evidence_slides, evidence_stat,
                               template_report, notes, spec=spec)

    print("DONE case=%s status=see-result.json slides=%d" %
          (case["case_id"], len(placement_records)))
    print("  pptx=%s" % pptx_path)
    print("  audit errors=%d warnings=%d overflow=%d" %
          (audit["issue_count"]["error"], audit["issue_count"]["warn"],
           audit["overflow_count"]))
    return rpath