#!/usr/bin/env python3
"""Real entry point for the intro-related-work skill.

Platform defaults:
  input : /input/case.json, /input/task.md
  output: /app/output/result.json

Local use:
  python3 src/reproduce.py --case examples/example_case/case.json \
      --task examples/example_case/task.md --out /tmp/skill_out
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _find_scripts():
    cands = []
    env_dir = os.environ.get("SKILL_SCRIPTS")
    if env_dir:                                    # explicit override, highest priority
        cands.append(env_dir)
    cands += [
        os.path.join(ROOT, "scripts"),             # development dir / skill package
        os.path.join(ROOT, "outputs", "scripts"),  # ARM bundle layout
        os.path.join(ROOT, "results", "scripts"),  # platform mirror copy
        os.path.join(HERE, "scripts"),
        os.path.join(os.getcwd(), "scripts"),
        os.path.join(os.getcwd(), "outputs", "scripts"),
    ]
    anc = HERE
    for _ in range(4):                             # fallback: up to 4 levels up
        parent = os.path.dirname(anc)
        if not parent or parent == anc:
            break
        anc = parent
        cands.append(os.path.join(anc, "scripts"))
        cands.append(os.path.join(anc, "outputs", "scripts"))
        cands.append(os.path.join(anc, "results", "scripts"))
    for c in cands:
        if os.path.isfile(os.path.join(c, "pipeline.py")):
            return c
    print("[intro-related-work] scripts directory not found; searched:", file=sys.stderr)
    for c in cands:
        print("  " + c, file=sys.stderr)
    return None


SCRIPTS = _find_scripts() or os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from pipeline import run, SKILL_VERSION  # noqa: E402

VERSION = SKILL_VERSION


def _write_partial(out_dir: Path, case_path: Path) -> None:
    """Write a status=partial result before the heavy work, so a killed run still
    leaves an honest result on disk (the final run overwrites it)."""
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        placeholder = {
            "case_id": case_path.stem or "unknown",
            "status": "incomplete",
            "case_status": "incomplete",
            "parse": {"status": "partial", "materials": 0, "facts": 0, "page_count": 1},
            "skill": {"name": "intro-related-work", "version": VERSION},
            "notes": "Placeholder written before processing; overwritten by the final result.",
            "manuscript": {"sections": {}}, "provenance": [],
            "citation_coverage": {"items": [], "orphan_citations": []},
            "uncertainty": [], "change_log": [], "human_confirmation": [],
            "material_gaps": [], "anomalies": [], "missing_fields": [],
        }
        (out_dir / "result.json").write_text(json.dumps(placeholder, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _self_test() -> int:
    import tempfile
    checks = []

    def ck(name, cond):
        checks.append((name, bool(cond)))

    case = {
        "case_id": "self-test", "language": "en", "citation_style": "ieee",
        "materials": [{"id": "M1", "text": (
            "Graph models are limited on unseen scaffolds. "
            "We propose a calibrated encoder for molecular graphs. "
            "Our results show lower error on scaffold splits. "
            "This work is limited to one dataset.")}],
        "references": [
            {"id": "R1", "authors": "A. Rivera, M. Chen", "year": "2021",
             "title": "Message passing for molecules", "venue": "J. Example",
             "doi": "10.5555/st.0001", "method": "graph neural network",
             "problem": "property regression", "data_eval": "random split",
             "limitations": "Evaluation uses random splits only."},
            {"id": "R2", "authors": "H. Nakamura, J. Silva", "year": "2020",
             "title": "Uncertainty for molecules", "venue": "J. Example",
             "doi": "10.5555/st.0002", "method": "probabilistic uncertainty",
             "problem": "calibration", "data_eval": "calibration error",
             "limitations": "Ensembles increase inference cost."},
        ],
        "contributions": ["We propose a calibrated encoder for molecular graphs.",
                          "We show lower error on scaffold splits."],
        "gaps": ["Cross-split calibration is rarely reported."],
        "figures": [{"label": "Figure 1", "title": "Architecture",
                     "caption": "Calibrated encoder."}],
    }
    try:
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "case.json"
            cp.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            res = run(cp, None, Path(td) / "out", write_artifacts=False)
            res2 = run(cp, None, Path(td) / "out2", write_artifacts=False)
        sec = res.get("manuscript", {}).get("sections", {})
        draft = res.get("draft", "")
        claims = [c for v in sec.values() if isinstance(v, dict) for c in (v.get("claims") or [])]
        ck("version", bool(VERSION))
        ck("case_id", res.get("case_id") == "self-test")
        ck("status", res.get("status") in ("complete", "incomplete", "blocked", "failed") and res.get("status") == res.get("case_status"))
        ck("four_sections", all(k in sec for k in ("background", "related_work", "research_gap", "contributions")))
        ck("background_text", bool(str((sec.get("background") or {}).get("text", "")).strip()))
        ck("route_groups", bool((sec.get("related_work") or {}).get("groups")))
        ck("provenance_rows", len(res.get("provenance") or []) > 0)
        ck("claims_in_draft", all(c.get("text", "") in draft for c in claims))
        ck("reference_coverage", res.get("metrics", {}).get("reference_coverage") == 1.0)
        ck("works_ledger", len(res.get("works") or []) == len(case["references"]))
        ck("citation_map", len(res.get("citation_map") or []) == len(case["references"]))
        ck("gap_derivation", bool(res.get("gap_derivation")))
        ck("contribution_alignment", len(res.get("contribution_alignment") or []) == len(case["contributions"]))
        ck("authorial_synthesis", isinstance(res.get("authorial_synthesis"), list))
        ck("reference_quality_checks", len((res.get("reference_quality") or {}).get("checks_run", [])) == 6)
        ck("format_compliance", (res.get("format_compliance") or {}).get("word_count", 0) > 0)
        ck("missing_fields_list", isinstance(res.get("missing_fields"), list))
        ck("draft_headings", all(f"## {i}." in draft for i in range(1, 5)))
        ck("qa_passed", bool((res.get("quality_checks") or {}).get("passed")))
        ck("deterministic", res.get("draft") == res2.get("draft"))
        ck("no_traceback_path", "error:" not in draft)
    except Exception as exc:
        checks.append(("self_test_exception", False))
        print(f"SELF-TEST FAILED 0/{len(checks)}: {type(exc).__name__}: {exc}")
        return 1
    ok = sum(1 for _, v in checks if v)
    n = len(checks)
    if ok == n:
        print(f"SELF-TEST OK {ok}/{n}")
        return 0
    print(f"SELF-TEST FAILED {ok}/{n}")
    for name, passed in checks:
        if not passed:
            print("  FAIL " + name)
    return 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Generate an evidence-backed introduction and related-work draft.")
    parser.add_argument("--case", "--in", dest="case", default="/input/case.json", help="path to case.json")
    parser.add_argument("--task", default="/input/task.md", help="path to task.md")
    parser.add_argument("--out", default="/app/output", help="output directory or result.json path")
    parser.add_argument("--json", dest="json_out", default=None, help="also write a machine-readable result copy here")
    parser.add_argument("--strict", action="store_true", help="exit 1 if the run has warnings/anomalies or is not ok")
    parser.add_argument("--timeout", type=float, default=900.0, help="budget in seconds (placeholder is written before work)")
    parser.add_argument("--no-artifacts", action="store_true", help="only write result.json")
    parser.add_argument("--self-test", action="store_true", help="run deterministic self-tests and print SELF-TEST OK n/n")
    parser.add_argument("--version", action="version", version=f"intro-related-work {VERSION}")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    case_path = Path(args.case)
    task_path = Path(args.task) if args.task else None
    out_dir = Path(args.out)
    if out_dir.suffix.lower() == ".json":
        out_dir = out_dir.parent

    _write_partial(out_dir, case_path)

    if not case_path.exists():
        fallback = {
            "case_id": case_path.stem or "unknown",
            "status": "failed",
            "case_status": "failed",
            "parse": {"status": "failed", "materials": 0, "facts": 0, "page_count": 1},
            "error": f"case input not found: {case_path}",
            "skill": {"name": "intro-related-work", "version": VERSION},
            "manuscript": {"sections": {}},
            "provenance": [], "citation_coverage": {"items": [], "orphan_citations": []},
            "uncertainty": [{"kind": "missing_case_file", "detail": str(case_path)}],
            "change_log": [], "human_confirmation": [],
            "material_gaps": [{"kind": "missing_case_file", "detail": str(case_path)}],
            "anomalies": [{"kind": "missing_case_file", "detail": str(case_path)}],
            "missing_fields": ["case_input: missing"],
            "notes": "No case input; no content fabricated.",
        }
        (out_dir / "result.json").write_text(json.dumps(fallback, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"error: input: case input not found: {case_path}")
        return 0

    try:
        result = run(case_path, task_path, out_dir, write_artifacts=not args.no_artifacts)
    except Exception as exc:  # never crash with a traceback on malformed inputs
        out_dir.mkdir(parents=True, exist_ok=True)
        fallback = {
            "case_id": case_path.stem or "unknown",
            "status": "failed",
            "case_status": "failed",
            "parse": {"status": "failed", "materials": 0, "facts": 0, "page_count": 1},
            "error": f"{type(exc).__name__}: {exc}",
            "skill": {"name": "intro-related-work", "version": VERSION},
            "manuscript": {"sections": {}},
            "provenance": [], "citation_coverage": {"items": [], "orphan_citations": []},
            "uncertainty": [{"kind": "unexpected_error", "detail": str(exc),
                             "action": "inspect the input files; no content was fabricated"}],
            "change_log": [], "human_confirmation": [],
            "material_gaps": [{"kind": "unexpected_error", "detail": str(exc)}],
            "anomalies": [{"kind": "unexpected_error", "detail": str(exc)}],
            "missing_fields": ["internal: unexpected_error"],
            "notes": "The pipeline hit an unexpected input and stopped safely; no content was fabricated.",
        }
        (out_dir / "result.json").write_text(json.dumps(fallback, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"error: internal: {type(exc).__name__}: {exc}")
        return 0

    if args.json_out:
        try:
            Path(args.json_out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            print(f"error: output: cannot write --json target: {exc}")
            return 2

    if result.get("status") == "failed" and result.get("error"):
        print(f"error: input: {result.get('error')}")
    else:
        m = result.get("metrics", {})
        print(f"[intro-related-work] case_id={result.get('case_id')} status={result.get('status')}")
        print(f"[intro-related-work] sections={m.get('sections_nonempty')}/4 "
              f"claims={m.get('claim_count')} cite_binding={m.get('citation_binding_rate')} "
              f"provenance={m.get('provenance_rows')} ref_coverage={m.get('reference_coverage')} "
              f"gap_evidence={m.get('gap_evidence_rate')} contrib_aligned={m.get('contribution_alignment_rate')}")
        print(f"[intro-related-work] parse.status={result.get('parse', {}).get('status')} "
              f"case_status={result.get('case_status')} "
              f"missing_information={len(result.get('missing_information', []))}")
        res = result.get("output_contract_resolution") or []
        ver = result.get("verification") or {}
        print(f"[intro-related-work] contract={sum(1 for x in res if x.get('resolved'))}/{len(res)} "
              f"answers={ver.get('verified')}/{ver.get('checked')}")
        for c in ver.get("checks", []):
            print(f"[intro-related-work] check {c.get('name')}={'PASS' if c.get('passed') else 'FAIL'} "
                  f"({c.get('detail')})")
        print(f"[intro-related-work] result={out_dir / 'result.json'}")
        print(f"[intro-related-work] qa={result.get('quality_checks', {}).get('summary')}")

    if args.strict:
        anomalies = result.get("anomalies") or []
        if result.get("case_status") != "complete" or anomalies:
            print(f"error: strict: status={result.get('status')} anomalies={len(anomalies)}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
