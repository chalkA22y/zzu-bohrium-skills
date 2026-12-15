"""End-to-end pipeline: case/task in -> editable pptx + previews + result.json
with per-page evidence mapping and honest status.

Modes:
  generate — build a fresh deck from source material (default)
  edit     — apply deterministic text edits to an existing .pptx, keeping its
             master/theme/footer intact (the "改一页不改坏母版" failure mode)

Preview honesty: the editable pp tx is the source of truth. When LibreOffice is
present we render the ACTUAL .pptx to PDF (native_office); otherwise we draw a
fallback PDF/PNG from the plan and label preview_kind honestly.
"""
import os
import re
import json
import time
import shutil
import subprocess

from pkgroute import pkg_import
ingest, claims, plan_mod, build, verify, render, chart, editdeck = pkg_import(
    "ingest", "claims", "plan", "build", "verify", "render", "chart",
    "editdeck")


def run_case(input_dir, workdir, output_dir):
    """Run one case. Returns a result dict (also written to result.json)."""
    t0 = time.time()
    case_path = os.path.join(input_dir, "case.json")
    task_path = os.path.join(input_dir, "task.md")

    if not os.path.isfile(case_path):
        res = {"case_id": None, "status": "blocked", "sources": [],
               "uncertainty": ["case.json not found at %s" % input_dir],
               "change_records": [], "output_contract_resolution": []}
        _write(res, output_dir)
        return res

    case = _read_json(case_path)
    meta = ingest.normalize_case(case)
    case_id = meta["case_id"] or os.path.basename(os.path.abspath(input_dir))

    edit_req = editdeck.detect_edit_request(case, input_dir)
    if edit_req and edit_req[1]:
        return _run_edit(edit_req, case_id, case, output_dir, t0)

    return _run_generate(input_dir, workdir, output_dir, case, meta,
                         case_id, task_path, t0)


# ------------------------------------------------------------------ generate

def _run_generate(input_dir, workdir, output_dir, case, meta, case_id,
                  task_path, t0):
    warnings = []
    doc = ingest.load_document_from_case(case, input_dir, workdir)
    warnings += doc.warnings
    task_text, constraints = ingest.load_task(task_path, input_dir)

    fig_captions = claims.extract_figure_captions(doc)
    tables = claims.detect_tables(doc)
    plan = plan_mod.plan_deck(doc, constraints, fig_captions, tables,
                              title=meta["title"])
    warnings += plan["warnings"]
    _attach_speaker_notes(plan, language=constraints.get("language", "en"))

    os.makedirs(output_dir, exist_ok=True)
    chart_type = _chart_type(case)
    charts = []
    for t in tables:
        header, rows = claims.parse_table_rows(t)
        spec = chart.chartable_columns(header, rows)
        if spec is None:
            continue
        png = os.path.join(output_dir, "chart_%02d.png" % (len(charts) + 1))
        if chart.draw_figure(t, png, chart_type=chart_type):
            charts.append({"png": png, "spec": spec, "table": t,
                           "chart_type": chart_type})
        if len(charts) >= 3:
            break

    pptx_path = os.path.join(output_dir, "presentation.pptx")
    build.build_pptx(plan, pptx_path, charts=list(charts), tables=tables,
                     workdir=workdir)

    pdf_path, preview_kind = _render_with_preview(pptx_path, plan, output_dir,
                                                  warnings)

    png_dir = os.path.join(output_dir, "previews")
    os.makedirs(png_dir, exist_ok=True)
    try:
        pngs = render.render_pngs(plan, png_dir)
    except Exception as e:  # noqa
        warnings.append("png preview failed: %s" % e)
        pngs = []

    v = verify.verify_plan(plan, doc)
    neg = verify.verify_negative(plan, doc)
    status = "success"
    if not v["pass"]:
        status = "partial"
        warnings.append("verification failures: %s" % v["failures"][:3])
    if not neg:
        warnings.append("negative control did not trip the verifier")

    evidence_map = _evidence_map(plan, doc)

    cjk = font_cjk_flag()
    pdf_cjk = render.pdf_cjk_supported()
    canonical = {
        "case_id": case_id,
        "mode": "generate",
        "status": status,
        "editable_presentation": os.path.basename(pptx_path),
        "page_evidence_map": evidence_map,
        "preview_pdf": (os.path.basename(pdf_path)
                        if pdf_path and os.path.isfile(pdf_path) else None),
        "preview_pngs": [os.path.join("previews", os.path.basename(p))
                         for p in pngs],
        "preview_kind": preview_kind,
        "preview_is_native": preview_kind == "native_office",
        "pdf_preview_cjk_ok": pdf_cjk,
        "png_preview_cjk_ok": cjk,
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
    products = {
        "pptx": canonical["editable_presentation"],
        "evidence": evidence_map,
        "preview_pdf": canonical["preview_pdf"],
        "preview_pngs": canonical["preview_pngs"],
        "status": status,
    }
    fields, resolution = fill_contract_fields(meta["schema"], products, status)
    result = _merge_contract(canonical, fields)
    result["output_contract_resolution"] = resolution
    _write(result, output_dir)
    return result


def _evidence_map(plan, doc):
    out = []
    for i, sp in enumerate(plan["slides"]):
        evs = []
        for e in sp.get("evidence", []):
            s, e2 = e.get("start"), e.get("end")
            evs.append({
                "source_start": s,
                "source_end": e2,
                "section": e.get("section"),
                "source_excerpt": (doc.text[s:e2]
                                   if isinstance(s, int)
                                   and isinstance(e2, int) else None),
                "ref_kind": e.get("ref_kind"),
                "ref_number": e.get("ref_number"),
            })
        out.append({
            "slide_index": i,
            "role": sp["role"],
            "title": sp["title"],
            "claims": [b.get("text") if isinstance(b, dict) else b
                       for b in sp.get("bullets", [])],
            "evidence": evs,
        })
    return out


def font_cjk_flag():
    try:
        return pkg_import("fontfix").has_cjk()
    except Exception:
        return False


def _chart_type(case):
    """Resolve the requested chart type from the case: explicit 'chart_type'
    string, or figures[0].type, or figure_spec.type. Default 'bar'. Only
    'bar' and 'line' are supported; anything else falls back to 'bar'."""
    val = case.get("chart_type")
    if not isinstance(val, str):
        for key in ("figures", "figure_spec", "figure"):
            v = case.get(key)
            if isinstance(v, list) and v and isinstance(v[0], dict):
                val = v[0].get("type") or v[0].get("chart_type")
                if val:
                    break
            elif isinstance(v, dict):
                val = v.get("type") or v.get("chart_type")
                if val:
                    break
    if not isinstance(val, str):
        return "bar"
    val = val.strip().lower()
    return "line" if val in ("line", "line_chart", "linechart") else "bar"


# -------------------------------------------------------------------- render

def _render_with_preview(pptx_path, plan, output_dir, warnings):
    """Native office render when available, else honest fallback."""
    native = _render_native_pptx(pptx_path, output_dir)
    if native:
        return native, "native_office"
    pdf_path = os.path.join(output_dir, "presentation.preview.pdf")
    try:
        render.render_pdf(plan, pdf_path)
        if os.path.isfile(pdf_path) and os.path.getsize(pdf_path) > 0:
            return pdf_path, "fallback_reportlab"
    except Exception as e:  # noqa
        warnings.append("pdf preview failed: %s" % e)
    return None, "none"


def _render_native_pptx(pptx_path, output_dir):
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        return None
    try:
        subprocess.run(
            [exe, "--headless", "--convert-to", "pdf",
             "--outdir", output_dir, pptx_path],
            timeout=180, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, check=False)
        out = os.path.join(output_dir, "presentation.pdf")
        if os.path.isfile(out) and os.path.getsize(out) > 0:
            return out
    except Exception:
        return None
    return None


# ---------------------------------------------------------------------- edit

def _run_edit(edit_req, case_id, case, output_dir, t0):
    pptx_path, edits = edit_req
    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "edited_presentation.pptx")
    records = editdeck.edit_existing(pptx_path, edits, out_path)
    ok = any(r.get("status") == "ok" for r in records)
    status = "success" if ok else "partial"

    # native preview of the edited deck (no plan available)
    pdf_path, preview_kind = _render_native_pptx(out_path, output_dir), "none"
    if not pdf_path:
        pdf_path, preview_kind = None, "none"

    canonical = {
        "case_id": case_id,
        "mode": "edit",
        "status": status,
        "editable_presentation": os.path.basename(out_path),
        "original_pptx": os.path.basename(pptx_path),
        "preview_pdf": (os.path.basename(pdf_path) if pdf_path else None),
        "preview_kind": preview_kind,
        "preview_is_native": preview_kind == "native_office",
        "change_records": records,
        "uncertainty": ([] if status == "success" else
                        ["some edit actions were unsupported or found no "
                         "target shape"]),
        "sources": [{"id": case_id or "edit", "kind": "pptx",
                     "source_label": os.path.basename(pptx_path)}],
        "stats": {"records": len(records),
                  "runtime_s": round(time.time() - t0, 2)},
    }
    products = {
        "pptx": canonical["editable_presentation"],
        "evidence": records,
        "preview_pdf": canonical["preview_pdf"],
        "preview_pngs": None,
        "status": status,
    }
    fields, resolution = fill_contract_fields(
        ingest.normalize_case(case)["schema"], products, status)
    result = _merge_contract(canonical, fields)
    result["output_contract_resolution"] = resolution
    _write(result, output_dir)
    return result


# ------------------------------------------------------------- contract fill

_PRODUCERS = [
    ("pptx", ["pptx", "ppt", "slide", "deck", "present", "powerpoint"]),
    ("evidence", ["evidence", "map", "trace", "source", "origin",
                  "provenance", "mapping", "citation", "annotat"]),
    ("preview_pdf", ["pdf", "render", "export"]),
    ("preview_pngs", ["png", "image", "img", "thumbnail", "screenshot"]),
    ("status", ["status", "state", "outcome"]),
]


def _tokens(s):
    """Word set keeps both the raw token and its de-pluralised stem, so
    'status' still matches 'status' and 'slides' matches 'slide'."""
    out = set()
    for w in re.findall(r"[a-z0-9]+", (s or "").lower()):
        out.add(w)
        if w.endswith("s") and len(w) > 2:
            out.add(w[:-1])
    return out


def _match_field(field, desc):
    ft = _tokens(field)
    dt = _tokens(desc)
    best, best_score = None, 0
    for producer, stems in _PRODUCERS:
        score = sum(3 for s in stems if s in ft) + \
                sum(1 for s in stems if s in dt)
        if score > best_score:
            best_score, best = score, producer
    if best_score >= 2:
        return best, best_score
    return None, best_score


def fill_contract_fields(schema, products, status):
    """Map JSON-schema output_contract properties onto produced VALUES by
    keyword. The produced fields are then merged into result.json under the
    CONTRACT'S OWN field names (what the verifier reads), while the honest
    match record is kept separately."""
    resolution = []
    if not schema or not isinstance(schema.get("properties"), dict):
        return {}, resolution
    props = schema["properties"]
    fields = {}
    for field, spec in sorted(props.items()):
        desc = spec.get("description", "") if isinstance(spec, dict) else ""
        producer, score = _match_field(field, desc)
        if producer is None:
            fields[field] = None
            resolution.append({"field": field, "producer": None,
                               "score": score, "matched": False})
            continue
        val = status if producer == "status" else products.get(producer)
        fields[field] = val
        resolution.append({"field": field, "producer": producer,
                           "score": score,
                           "matched": val not in (None, "", [], {})})
    return fields, resolution


def _merge_contract(canonical, fields):
    """Contract field names fill the top level unless a canonical field of the
    same name already exists (canonical carries the explicit, verified value)."""
    out = dict(canonical)
    for k, v in fields.items():
        if k not in out:
            out[k] = v
    return out


# -------------------------------------------------------------------- shared

def _attach_speaker_notes(plan, language="en"):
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


def result_products(pptx, pdf, pngs, evidence_map):
    return {"pptx": pptx, "pdf": pdf, "pngs": pngs,
            "evidence_map": evidence_map}


def _resolve_contract(schema, products):
    # kept for backward compatibility in any external callers
    return fill_contract_fields(schema, products, "success")[1]


def _sources(doc, case_id):
    src = [{"id": case_id or "case", "kind": "case.json",
            "source_label": doc.source_label, "char_length": len(doc.text)}]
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