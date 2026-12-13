#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Graphical-abstract pipeline: spec + source -> editable SVG + PNG/PDF +
traceability + result.json.

This is the single deterministic entrypoint the Agent calls after extracting
the spec. It never calls a model and never touches the network; it converts one
structured input (spec.json) into the full contract-compliant output set.

Usage:
  python ga_pipeline.py --case /input/case.json \
      --spec /app/output/spec.json \
      --source /app/output/source.txt \
      --outdir /app/output
"""

from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

# ensure sibling imports work regardless of cwd
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ga_core import combine_val_unit, dump_json, load_json  # noqa: E402
from ga_contract import resolve  # noqa: E402
from ga_emit import find_dejavu, to_pdf, to_png, to_svg  # noqa: E402
from ga_layout import build_layout  # noqa: E402
from ga_trace import build_trace  # noqa: E402
from ga_validate import validate  # noqa: E402

SKILL_VERSION = "1.0.0"


def _has(d: Dict[str, Any], *keys) -> str:
    for k in keys:
        v = d.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def extract_source(case: Dict[str, Any]) -> str:
    """Best-effort: pull the paper text out of a case.json (no model call)."""
    chunks: List[str] = []
    for key in ("full_text", "paper_text", "text", "content", "abstract",
                "body", "material", "materials", "instructions"):
        v = case.get(key)
        if isinstance(v, str) and len(v.strip()) > 60:
            chunks.append(v)
        elif isinstance(v, dict):
            for sk in ("text", "content", "abstract", "body", "full_text"):
                sv = v.get(sk)
                if isinstance(sv, str) and len(sv.strip()) > 60:
                    chunks.append(sv)
    return "\n\n".join(chunks)


def _figure_summary(spec: Dict[str, Any]) -> str:
    rq = _has(spec.get("research_question") or {}, "text")
    ms = [_has(m, "label", "name") for m in spec.get("methods") or []]
    fs = []
    for f_ in spec.get("findings") or []:
        lbl = _has(f_, "label", "name")
        val = combine_val_unit(_has(f_, "value"), _has(f_, "unit"))
        fs.append(f"{lbl}: {val}" if val else lbl)
    concl = _has(spec.get("conclusion") or {}, "text")
    parts = []
    if rq:
        parts.append(f"Question: {rq}")
    if ms:
        parts.append(f"Method: {' -> '.join(ms)}")
    if fs:
        parts.append(f"Results: {'; '.join(fs)}")
    if concl:
        parts.append(f"Conclusion: {concl}")
    return "\n".join(parts)


def run(case_path: str, spec_path: str, source_path: Optional[str],
        outdir: str, scale_png: float = 1.0, png: bool = True,
        pdf: bool = True) -> Dict[str, Any]:

    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    change_records: List[Dict[str, Any]] = []
    uncertainty: List[Dict[str, Any]] = []
    render_warnings: List[str] = []

    def mark(step: str, detail: str) -> None:
        change_records.append({"step": step, "detail": detail,
                               "skill_version": SKILL_VERSION})

    # ---- load inputs -----------------------------------------------------
    case: Dict[str, Any] = {}
    if case_path and Path(case_path).is_file():
        case = load_json(case_path)
    case_id = _has(case, "case_id") or _has(case, "id") or "unknown"

    mark("load", f"case_id={case_id}")

    spec: Dict[str, Any] = {}
    if spec_path and Path(spec_path).is_file():
        spec = load_json(spec_path)
    else:
        mark("load", "spec.json missing")
        return _blocked(case, case_id, change_records,
                        "无法加载 spec.json：未提供或文件不存在")

    source_text = ""
    if source_path and Path(source_path).is_file():
        source_text = Path(source_path).read_text(encoding="utf-8", errors="replace")
        mark("load", f"source loaded from {Path(source_path).name} "
                     f"({len(source_text)} chars)")
    else:
        source_text = extract_source(case)
        if source_text:
            mark("load", f"source extracted from case.json ({len(source_text)} chars)")
        else:
            mark("load", "no source text found (neither --source nor case.json)")
            uncertainty.append({"type": "missing_source", "detail":
                               "缺少论文原文，无法对图中数值与实体做来源核验；"
                               "图面元素仅做结构校验"})

    # ---- validate --------------------------------------------------------
    validation = validate(spec, source_text)
    vfail = validation["totals"]["failed"]
    nfail = validation["totals"]["number_failed"]
    mark("validate", f"{validation['totals']['checks']} checks, "
                     f"{vfail} failed ({nfail} unverified numbers)")
    for c in validation["checks"]:
        if not c["ok"]:
            uncertainty.append({"type": f"unverified_{c['kind']}",
                                "element": c["element"],
                                "detail": c["detail"]})

    # ---- layout + emit ---------------------------------------------------
    prims, layout_report = build_layout(spec)
    mark("layout", f"{layout_report['primitives']} primitives, "
                   f"{layout_report['n_entities']} entities, "
                   f"{layout_report['n_relations_drawn']}/{layout_report['n_relations']} relation arrows")
    for w in layout_report.get("warnings", []):
        uncertainty.append({"type": "layout", "detail": w})
        render_warnings.append(w)

    W, H = layout_report["width"], layout_report["height"]
    svg_text = to_svg(prims, W, H)

    svg_path = out / "graphic.svg"
    svg_path.write_text(svg_text, encoding="utf-8", newline="\n")
    mark("emit", f"SVG written: {svg_path.name}")

    font_path = find_dejavu()

    rendered = {"svg": svg_path.name}
    if png:
        try:
            png_path = out / "graphic.png"
            r = to_png(prims, W, H, str(png_path), font_path=font_path,
                       scale=scale_png)
            rendered["png"] = png_path.name
            for w in r["warnings"]:
                uncertainty.append({"type": "render_png", "detail": w})
                render_warnings.append(w)
            mark("emit", f"PNG written: {png_path.name} ({r['width']}x{r['height']})")
        except Exception as e:
            uncertainty.append({"type": "render_png_error", "detail": str(e)})
            mark("emit", f"PNG failed: {e}")
    if pdf:
        try:
            pdf_path = out / "graphic.pdf"
            r = to_pdf(prims, W, H, str(pdf_path), font_path=font_path)
            rendered["pdf"] = pdf_path.name
            for w in r["warnings"]:
                uncertainty.append({"type": "render_pdf", "detail": w})
                render_warnings.append(w)
            mark("emit", f"PDF written: {pdf_path.name}")
        except Exception as e:
            uncertainty.append({"type": "render_pdf_error", "detail": str(e)})
            mark("emit", f"PDF failed: {e}")

    # ---- traceability ----------------------------------------------------
    trace = build_trace(spec, validation)
    trace_path = out / "traceability.json"
    dump_json(trace, trace_path)
    mark("trace", f"{len(trace)} elements traced")

    # ---- status ----------------------------------------------------------
    # always include an explicit uncertainty summary so the field is never an
    # empty shell (follows the "empty_reason" convention: state what was checked)
    uncertainty.insert(0, {
        "type": "validation_summary",
        "detail": (f"{validation['totals']['checks']} 项校验，"
                   f"{vfail} 项失败（含 {nfail} 个未在原文找到的数值），"
                   f"{'原文缺失，数值溯源被跳过' if not source_text else '数值已溯源'}"),
    })

    if vfail == 0 and "png" in rendered and "pdf" in rendered and source_text:
        state = "ok"
    else:
        state = "partial"
    reasons = []
    if not source_text:
        reasons.append("缺少原文，数值/实体来源未核验")
    if vfail:
        reasons.append(f"{vfail} 项科学元素校验失败（含 {nfail} 个未在原文找到的数值）")
    if "png" not in rendered:
        reasons.append("PNG 未产出")
    if "pdf" not in rendered:
        reasons.append("PDF 未产出")

    # ---- assemble result -------------------------------------------------
    ctx = _build_ctx(spec, validation, trace, rendered, _figure_summary(spec),
                     uncertainty, change_records, layout_report, render_warnings)
    field_producer, resolution, unresolved = resolve(case.get("output_contract"))

    result: Dict[str, Any] = {
        "case_id": case_id,
        "status": {"state": state, "reason": "; ".join(reasons) or "ok"},
        "output_contract_resolution": resolution,
    }
    for field, producer in field_producer.items():
        result[field] = ctx.get(producer)

    # always also write canonical fields (harmless if unused)
    result.setdefault("figure_summary", ctx.get("figure_summary"))
    result.setdefault("artifacts", rendered)
    result.setdefault("traceability", trace)
    result.setdefault("sources", trace)
    result.setdefault("uncertainty", uncertainty)
    result.setdefault("change_records", change_records)
    result.setdefault("export_report", _export_report(rendered, layout_report,
                                                      render_warnings, unresolved))
    result["_meta"] = {
        "skill_version": SKILL_VERSION,
        "unresolved_contract_fields": unresolved,
        "layout": layout_report,
        "validation_totals": validation["totals"],
    }

    result_path = out / "result.json"
    dump_json(result, result_path)
    mark("write", f"result.json written (state={state})")

    # save a copy of the spec next to the outputs for inspection
    dump_json(spec, out / "spec.json")
    return result


def _blocked(case, case_id, change_records, reason):
    return {
        "case_id": case_id,
        "status": {"state": "blocked", "reason": reason},
        "output_contract_resolution": [],
        "change_records": change_records,
        "uncertainty": [{"type": "blocked", "detail": reason}],
        "traceability": [],
        "sources": [],
        "artifacts": {},
    }


def _build_ctx(spec, validation, trace, rendered, summary, uncertainty,
               change_records, layout_report, render_warnings):
    return {
        "svg_source": rendered.get("svg"),
        "png_preview": rendered.get("png"),
        "pdf_export": rendered.get("pdf"),
        "traceability": trace,
        "figure_summary": summary,
        "entities": spec.get("entities") or [],
        "relations": spec.get("relations") or [],
        "data_mapping": {
            "data_series": spec.get("data_series") or [],
            "legend": build_legend(spec),
        },
        "uncertainty": uncertainty,
        "change_records": change_records,
        "export_report": _export_report(rendered, layout_report, render_warnings, []),
        "artifacts": rendered,
    }


def build_legend(spec):
    out = []
    seen_types = []
    for e in spec.get("entities") or []:
        t = (e.get("type") or "entity").strip()
        if t not in seen_types:
            seen_types.append(t)
            out.append({"type": "entity_type", "label": t})
    for i, ds in enumerate(spec.get("data_series") or []):
        out.append({"type": "data_series", "label": ds.get("name", "series"),
                    "values": ds.get("values") or []})
    return out


def _export_report(rendered, layout_report, render_warnings, unresolved):
    return {
        "formats_produced": sorted(k for k in rendered.keys()),
        "canvas": {"width": layout_report.get("width"),
                   "height": layout_report.get("height")},
        "editable": "SVG 为分层可编辑源文件（文字为 <text> 元素，非路径）",
        "fonts": "DejaVu Sans（拉丁）；中文以 CID/字形回退，SVG 不受影响",
        "render_warnings": render_warnings,
        "unresolved_contract_fields": unresolved,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Graphical-abstract pipeline.")
    ap.add_argument("--case", default=None, help="path to case.json")
    ap.add_argument("--spec", required=True, help="path to spec.json")
    ap.add_argument("--source", default=None, help="path to source text file")
    ap.add_argument("--outdir", required=True, help="output directory")
    ap.add_argument("--scale", type=float, default=1.0, help="PNG render scale")
    ap.add_argument("--no-png", action="store_true")
    ap.add_argument("--no-pdf", action="store_true")
    args = ap.parse_args(argv)

    try:
        result = run(args.case, args.spec, args.source, args.outdir,
                     scale_png=args.scale, png=not args.no_png, pdf=not args.no_pdf)
    except Exception as e:
        print(f"PIPELINE ERROR: {e}", file=sys.stderr)
        traceback.print_exc()
        return 1

    print(f"state={result['status']['state']}")
    print(f"reason={result['status']['reason']}")
    print(f"artifacts={result.get('artifacts', {})}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())