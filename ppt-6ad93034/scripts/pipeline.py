"""End-to-end pipeline: case/task in -> editable pptx + previews + result.json
with per-page evidence mapping and honest status.
"""
import os
import json
import sys
import time

from pkgroute import pkg_import
ingest, claims, plan_mod, build, verify, render, chart = pkg_import(
    "ingest", "claims", "plan", "build", "verify", "render", "chart")


def run_case(input_dir, workdir, output_dir):
    """Run one case. input_dir contains case.json (+ optional task.md).
    Returns a result dict (also written to output_dir/result.json)."""
    t0 = time.time()
    case_path = os.path.join(input_dir, "case.json")
    task_path = os.path.join(input_dir, "task.md")

    status = "success"
    warnings = []

    if not os.path.isfile(case_path):
        # degrade: no case -> honest partial
        res = {
            "case_id": None,
            "status": "blocked",
            "sources": [],
            "uncertainty": ["case.json not found at %s" % input_dir],
            "change_records": [],
            "output_contract_resolution": [],
        }
        _write(res, output_dir)
        return res

    case = _read_json(case_path)
    meta = ingest.normalize_case(case)
    case_id = meta["case_id"] or os.path.basename(os.path.abspath(input_dir))
    doc = ingest.load_document_from_case(case, input_dir, workdir)
    warnings += doc.warnings
    task_text, constraints = ingest.load_task(task_path, input_dir)

    fig_captions = claims.extract_figure_captions(doc)
    tables = claims.detect_tables(doc)
    plan = plan_mod.plan_deck(doc, constraints, fig_captions, tables,
                              title=meta["title"])
    warnings += plan["warnings"]
    _attach_speaker_notes(plan, language=constraints.get("language", "en"))

    # charts for result/figure slides
    os.makedirs(output_dir, exist_ok=True)
    charts = []
    for t in tables:
        header, rows = claims.parse_table_rows(t)
        spec = chart.chartable_columns(header, rows)
        if spec is None:
            continue
        png = os.path.join(output_dir, "chart_%02d.png" % (len(charts) + 1))
        if chart.draw_figure(t, png):
            charts.append({"png": png, "spec": spec, "table": t})
        if len(charts) >= 3:
            break

    # build pptx
    pptx_path = os.path.join(output_dir, "presentation.pptx")
    build.build_pptx(plan, pptx_path, charts=list(charts), tables=tables,
                     workdir=workdir)

    # previews
    pdf_path = os.path.join(output_dir, "presentation.preview.pdf")
    try:
        render.render_pdf(plan, pdf_path)
        pdf_ok = os.path.isfile(pdf_path) and os.path.getsize(pdf_path) > 0
    except Exception as e:  # noqa
        warnings.append("pdf preview failed: %s" % e)
        pdf_ok = False
    png_dir = os.path.join(output_dir, "previews")
    os.makedirs(png_dir, exist_ok=True)
    try:
        pngs = render.render_pngs(plan, png_dir)
    except Exception as e:  # noqa
        warnings.append("png preview failed: %s" % e)
        pngs = []

    # verification (positive + negative)
    v = verify.verify_plan(plan, doc)
    neg = verify.verify_negative(plan, doc)
    if not v["pass"]:
        status = "partial"
        warnings.append("verification failures: %s" % v["failures"][:3])
    if not neg:
        warnings.append("negative control did not trip the verifier")

    # assemble result.json
    evidence_map = []
    for i, sp in enumerate(plan["slides"]):
        evs = []
        for e in sp.get("evidence", []):
            evs.append({
                "source_start": e.get("start"),
                "source_end": e.get("end"),
                "section": e.get("section"),
                "source_excerpt": (doc.text[e["start"]:e["end"]]
                                   if isinstance(e.get("start"), int)
                                   and isinstance(e.get("end"), int) else None),
                "ref_kind": e.get("ref_kind"),
                "ref_number": e.get("ref_number"),
            })
        evidence_map.append({
            "slide_index": i,
            "role": sp["role"],
            "title": sp["title"],
            "claims": [b.get("text") if isinstance(b, dict) else b
                       for b in sp.get("bullets", [])],
            "evidence": evs,
        })

    result = {
        "case_id": case_id,
        "status": status,
        "output_contract": _resolve_contract(meta["schema"], result_products(
            pptx_path, pdf_path, pngs, evidence_map)),
        "editable_presentation": os.path.basename(pptx_path),
        "page_evidence_map": evidence_map,
        "preview_pdf": os.path.basename(pdf_path) if pdf_ok else None,
        "preview_pngs": [os.path.join("previews", os.path.basename(p))
                         for p in pngs],
        "sources": _sources(doc, case_id),
        "uncertainty": list(dict.fromkeys(warnings)),
        "change_records": [],
        "verification": {
            "positive_pass": v["pass"],
            "checks": v["checks"],
            "negative_control_caught": neg,
            "failures": v["failures"],
        },
        "stats": {
            "slide_count": len(plan["slides"]),
            "claims_total": len(evidence_map),
            "tables_detected": len(tables),
            "charts_drawn": len(charts),
            "runtime_s": round(time.time() - t0, 2),
        },
    }
    _write(result, output_dir)
    return result


def result_products(pptx, pdf, pngs, evidence_map):
    return {
        "pptx": pptx, "pdf": pdf, "pngs": pngs,
        "evidence_map": evidence_map,
    }


def _attach_speaker_notes(plan, language="en"):
    """Speaker notes are verbatim claim re-statements plus a fixed scaffolding
    phrase — no invented numbers, no paraphrase of facts."""
    for sp in plan["slides"]:
        notes = []
        if language == "zh":
            notes.append({"text": "本页主题：%s（内容均引自原文）" % sp["title"]})
        else:
            notes.append({"text": "This slide covers: %s (claims are verbatim "
                            "from the source)." % sp["title"]})
        for b in sp.get("bullets", []):
            if isinstance(b, dict) and b.get("text"):
                notes.append({"text": b["text"]})
        sp["notes"] = notes


def _resolve_contract(schema, products):
    """Map JSON-schema output_contract properties onto produced fields by
    keyword; fields we cannot map are reported as missing (honest)."""
    resolution = []
    if not schema:
        return resolution
    props = schema.get("properties") or {}
    for field in sorted(props.keys()):
        low = field.lower()
        matched = None
        if any(k in low for k in ("slide", "page", "deck", "ppt")):
            matched = products["pptx"]
            producer = "pptx"
        elif "pdf" in low or "preview" in low or "render" in low:
            matched = products["pdf"] or products["pngs"]
            producer = "preview"
        elif any(k in low for k in ("evidence", "mapping", "source", "trace",
                                    "map")):
            matched = products["evidence_map"]
            producer = "evidence_map"
        elif any(k in low for k in ("status", "result", "summary")):
            matched = products["pptx"]
            producer = "pptx"
        resolution.append({
            "field": field,
            "matched_producer": producer,
            "matched": matched is not None,
        })
    return resolution


def _sources(doc, case_id):
    src = [{"id": case_id or "case", "kind": "case.json",
            "source_label": doc.source_label,
            "char_length": len(doc.text)}]
    for s in doc.sections:
        src.append({"id": "sec:%s" % s["title"], "kind": "section",
                    "section": s["title"], "start": s["start"],
                    "end": s["end"]})
    return src


def _read_json(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return json.load(f)


def _write(result, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    out = os.path.join(output_dir, "result.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return out