"""End-to-end pipeline: read /input, draw the chart, write /app/output.

``run_case`` is the single deterministic entry used by ``src/reproduce.py``.
It never raises on a data problem it can name; it always writes a
``result.json`` with an honest ``status`` so a partial run is still auditable.
"""
import json
import os

import chart_engine
import contract
import data_loader
import figure_spec


def _read_case(input_dir):
    path = os.path.join(input_dir, "case.json")
    case = {}
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                case = json.load(fh)
        except Exception as exc:
            case = {"_case_read_error": str(exc)}
    return case


def _read_task(input_dir):
    path = os.path.join(input_dir, "task.md")
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return fh.read()
        except Exception:
            return ""
    return ""


def _case_id(case):
    for key in ("case_id", "caseId", "id"):
        if isinstance(case, dict) and case.get(key):
            return str(case[key])
    return "unknown-case"


def run_case(input_dir, work_dir, output_dir, explicit_spec=None):
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)

    case = _read_case(input_dir)
    task_md = _read_task(input_dir)
    case_id = _case_id(case)
    diagnostics = []

    # data
    table, diag = data_loader.load_source_data(input_dir, case, task_md)
    diagnostics.extend(diag)

    if table is None:
        body = {
            "case_id": case_id,
            "status": "failed",
            "figure": {"files": {}, "stats": {}},
            "data_mapping": [],
            "verification": {"passed": False},
            "sources": [{"kind": "diagnostic", "note": d} for d in diagnostics],
            "uncertainty": [{"kind": "error",
                             "note": "no tabular source data could be loaded"}],
            "change_records": [{"step": "data loading", "action": "failed"}],
            "output_contract_resolution": [],
        }
        _write(body, output_dir)
        return body

    # spec
    if explicit_spec is not None:
        spec, serr = figure_spec._coerce_spec(explicit_spec, table["header"])
        if spec is not None:
            spec_diag = ["explicit --spec"]
        else:
            spec, spec_diag = figure_spec.infer_spec(
                table, task_md, json.dumps(case, ensure_ascii=False))
            spec_diag.append("--spec invalid (%s); fell back to inference" % serr)
    else:
        spec, spec_diag = figure_spec.load_spec(input_dir, case, task_md, table)
    diagnostics.extend(spec_diag)

    # draw
    fr = chart_engine.build_figure(table, spec, output_dir, prefix="figure1")

    # assemble result.json (fills output_contract fields)
    body = contract.build_result(case, case_id, table, spec, fr, diagnostics,
                                 work_dir, output_dir)
    _write(body, output_dir)

    # convenience audit files (runtime artifacts, not package files)
    try:
        with open(os.path.join(output_dir, "data_mapping.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(fr.get("mapping", []), fh, ensure_ascii=False, indent=2)
        with open(os.path.join(output_dir, "source_table.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(table, fh, ensure_ascii=False, indent=2, default=str)
    except Exception as exc:
        body.setdefault("uncertainty", []).append(
            {"kind": "warning", "note": "audit files: %s" % exc})

    return body


def _write(body, output_dir):
    path = os.path.join(output_dir, "result.json")
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(body, fh, ensure_ascii=False, indent=2, default=str)
    except Exception as exc:
        # last-resort: still leave *something* valid
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"status": "failed", "error": str(exc)}, fh)
        except Exception:
            pass