#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end pipeline: case → material → spec → render → result.json.

This is the entry the SKILL tells the DeepSeek Harness to run FIRST.  It is
deliberately fail-safe (the "S0 fallback"):

  * if the LLM has written a refined /app/work/spec.json, it is used;
  * otherwise a deterministic DRAFT spec is extracted from the material;
  * if there is no material at all, an empty spec is rendered (title only) and
    the run is reported as "blocked/partial" — NOT an exit-code crash.

In every case a valid `/app/output/result.json` is written with the case_id,
every declared `output_contract` field filled (never empty), and honest
status/sources/uncertainty/change_records.  So even if the LLM does nothing but
run this once, the platform still gets a complete, inspectable delivery.

Usage:
    python pipeline.py --case /input/case.json --out /app/output \
        [--task /input/task.md] [--spec /app/work/spec.json] \
        [--material /app/work/material.txt]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pathway  # noqa: E402
import contract  # noqa: E402
import extract  # noqa: E402

TEXT_KEYS = ["material", "text", "description", "mechanism", "content", "source",
             "passage", "abstract", "body", "notes", "caption", "figure_text",
             "materials", "input_text", "document"]
FILE_KEYS = ["material", "material_file", "input_file", "source_file", "document_file",
             "paper", "figure", "text_file"]
SKIP_SUBTREES = {"output_contract", "constraints", "metadata", "schema", "properties"}


def _load_json(path: Path):
    try:
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            raw = raw[3:]
        return json.loads(raw.decode("utf-8", errors="replace"))
    except Exception as e:
        return {"__load_error__": str(e)}


def _long_strings(obj, acc, skip_keys=SKIP_SUBTREES):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in skip_keys:
                continue
            _long_strings(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            _long_strings(v, acc)
    elif isinstance(obj, str) and len(obj.strip()) > 200:
        acc.append(obj.strip())


def locate_material(case: dict, input_dir: Path):
    """Return (text, whence).  1) inline long text, 2) referenced file, 3) any doc."""
    for key in TEXT_KEYS:
        v = case.get(key)
        if isinstance(v, str) and len(v.strip()) > 120:
            return v.strip(), "case.json." + key
    # any long string anywhere (excluding schema/contract subtrees)
    acc = []
    _long_strings(case, acc)
    if acc:
        return acc[0], "case.json(long-string)"
    # file references
    for key in FILE_KEYS:
        v = case.get(key)
        if isinstance(v, str) and v.strip():
            p = Path(v)
            cand = p if p.is_absolute() else input_dir / p
            if cand.is_file():
                return cand.read_text(encoding="utf-8", errors="replace"), str(cand)
    # fall back to any text-like file in the input dir
    for ext in ("*.txt", "*.md", "*.json"):
        for f in sorted(input_dir.glob(ext)):
            if f.name in ("case.json", "task.md"):
                continue
            return f.read_text(encoding="utf-8", errors="replace"), str(f)
    return "", ""


def _status(entities, relations, errors, material_found):
    if not material_found:
        return "blocked"
    if errors:
        return "partial"
    if not entities and not relations:
        return "partial"
    return "success"


def run(case: dict, task_md: str, input_dir: Path, outdir: Path,
        spec_path: Path | None, material_arg: str | None):
    outdir.mkdir(parents=True, exist_ok=True)
    case_id = case.get("case_id") or case.get("id") or "unknown-case"
    output_contract = case.get("output_contract", {}) or {}
    change_records = []

    # 1. material
    material, whence = "", ""
    if material_arg and Path(material_arg).is_file():
        material = Path(material_arg).read_text(encoding="utf-8", errors="replace")
        whence = str(material_arg)
    if not material:
        material, whence = locate_material(case, input_dir)
    if not material and task_md:
        # task.md is instructions, not the mechanism doc, but note its presence
        change_records.append({"field": "material", "action": "no material found; "
                               "task.md used only as context, not drawn from"})

    # write material for downstream traceability
    (outdir / "material.txt").write_text(material, encoding="utf-8", newline="\n")

    # 2. spec: explicit --spec, else /app/work/spec.json-style, else draft
    spec = None
    spec_used = "none"
    if spec_path and spec_path.is_file():
        try:
            spec = json.loads(spec_path.read_text(encoding="utf-8", errors="replace"))
            spec_used = str(spec_path)
        except Exception:
            spec = None
    if spec is None and material:
        # deterministic draft (never fabricates: labels come verbatim from material)
        spec = extract.draft_spec(material, case.get("title", ""))
        spec_used = "draft-extraction"
    if spec is None:
        spec = {"title": case.get("title", "Biological pathway"),
                "compartments": [], "entities": [], "relations": [], "sources": [],
                "notes": ["No material available; nothing was extracted."],
                "uncertain": ["material missing or unreadable"]}
        spec_used = "none"

    # 3. render + validate (never raises for empty spec)
    summary, report, scene = pathway.run(spec, material, outdir, case_id)

    # 4. payload for the contract resolver
    entities = [{
        "id": n.id, "label": n.label, "type": n.type, "compartment": n.compartment,
        "full_name": n.full_name, "sources": n.sources,
    } for n in scene.nodes]
    relations = [{
        "id": r.id or f"{r.frm}-{r.to}-{r.type}", "from": r.frm, "to": r.to,
        "type": r.type, "label": r.label, "feedback": r.feedback, "sources": r.sources,
    } for r in scene.rels]
    used_rel_types = sorted({r.type for r in scene.rels})
    legend = [{"relation_type": t, "arrow": pathway.RELATION_STYLES.get(t, {}).get("arrow"),
               "color": pathway.RELATION_STYLES.get(t, {}).get("color"),
               "meaning": pathway.RELATION_STYLES.get(t, {}).get("meaning")}
              for t in used_rel_types]
    sources = [{"id": s.get("id"), "text": s.get("text", "")}
               for s in (spec.get("sources") or [])]

    uncertainty = list(spec.get("uncertain", []) or [])
    for w in report["warnings"]:
        uncertainty.append("validation-warning: " + w)
    if report["errors"]:
        uncertainty.append("validation-error: " + "; ".join(report["errors"]))

    status = _status(entities, relations, report["errors"], bool(material.strip()))
    if spec_used == "draft-extraction":
        # a deterministic draft is a fallback, not a confirmed mechanism statement
        status = "partial"
    if spec_used == "draft-extraction":
        change_records.append({
            "field": "spec", "action": "auto-drafted (deterministic extraction)",
            "reason": "no refined spec.json provided; treat entity types / direction as unconfirmed",
        })

    payload = {
        "case_id": case_id,
        "title": scene.title,
        "status": status,
        "run_status": ("success" if status == "success" else
                       status + " (see uncertainty_notes)"),
        "svg": summary.get("svg"),
        "png": summary.get("png"),
        "pdf": summary.get("pdf"),
        "pdf_backend": summary.get("pdf_backend"),
        "render_note": summary.get("render_note"),
        "entities": entities,
        "relations": relations,
        "legend": legend,
        "sources": sources,
        "uncertainty": uncertainty,
        "material_whence": whence,
    }

    result = contract.build_result(case_id, output_contract, payload, change_records)
    (outdir / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    n_fields = len(result["output_contract_resolution"])
    n_empty = sum(1 for it in result["output_contract_resolution"]
                  if it["matched_producer"] == "not_applicable")
    print("pipeline: status=%s entities=%d relations=%d contract_fields=%d not_applicable=%d spec=%s" % (
        status, len(entities), len(relations), n_fields, n_empty, spec_used))
    for it in result["output_contract_resolution"]:
        print("  contract[%s] -> %s" % (it["field"], it["matched_producer"]))
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="End-to-end pathway pipeline (S0 fail-safe).")
    ap.add_argument("--case", required=True, help="path to case.json")
    ap.add_argument("--task", default=None, help="path to task.md")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--spec", default=None, help="optional refined spec.json (else draft)")
    ap.add_argument("--material", default=None, help="optional explicit material text file")
    args = ap.parse_args(argv)

    case_path = Path(args.case)
    input_dir = case_path.parent
    case = _load_json(case_path)
    task_md = ""
    if args.task and Path(args.task).is_file():
        task_md = Path(args.task).read_text(encoding="utf-8", errors="replace")

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    result = run(case, task_md, input_dir, outdir,
                 Path(args.spec) if args.spec else None, args.material)

    # always exit 0: a partial/blocked result is a valid delivery, not a crash
    return 0


if __name__ == "__main__":
    raise SystemExit(main())