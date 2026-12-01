#!/usr/bin/env python3
"""Real entry point for the lit-kg-evidence skill.

Examples
--------
Platform run (defaults):
    python src/reproduce.py
    # reads /input/case.json, writes /app/output/result.json

Local / fresh-copy self test:
    python src/reproduce.py --case examples/demo_case/input/case.json --out /tmp/kg_out

The script is pure standard-library Python and has no network or model calls.
Exit codes: 0 = result.json written (even for honest partial/failed scientific
status), 2 = the case file itself could not be found.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT_FLAG = os.path.join("kgraph", "__init__.py")


def _find_scripts():
    """Locate the directory that contains the ``kgraph`` package.

    The development tree, a fully copied package, and the platform ARM bundle
    (``outputs/scripts`` + a top-level ``src/reproduce.py``) all have different
    relative layouts, so probe a candidate list instead of assuming one.
    """
    cands = []
    env_dir = os.environ.get("SKILL_SCRIPTS")
    if env_dir:
        cands.append(env_dir)
    cands += [
        os.path.join(ROOT, "scripts"),             # development / skill package
        os.path.join(ROOT, "outputs", "scripts"),  # ARM bundle layout
        os.path.join(ROOT, "results", "scripts"),  # platform mirror copy
        os.path.join(HERE, "scripts"),
        os.path.join(os.getcwd(), "scripts"),
        os.path.join(os.getcwd(), "outputs", "scripts"),
    ]
    anc = HERE
    for _ in range(4):
        parent = os.path.dirname(anc)
        if not parent or parent == anc:
            break
        anc = parent
        cands.append(os.path.join(anc, "scripts"))
        cands.append(os.path.join(anc, "outputs", "scripts"))
        cands.append(os.path.join(anc, "results", "scripts"))
    seen = []
    for c in cands:
        c = os.path.abspath(c)
        if c in seen:
            continue
        seen.append(c)
        if os.path.isfile(os.path.join(c, SCRIPT_FLAG)):
            return c, seen
    return None, seen


SCRIPTS, SCRIPT_CANDIDATES = _find_scripts()
if SCRIPTS is None:  # fall back to the development location for a clear later error
    SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)


def _failed_result(case_path, reason, status="failed"):
    """Minimal but complete result for an unreadable/missing case file.

    The contract is to always leave a structured result.json and exit 0 even when
    the case itself is absent, so the caller can inspect the reason instead of
    receiving a bare stack trace / non-zero exit.
    """
    case_id = os.path.splitext(os.path.basename(case_path))[0] or "unknown"
    try:
        with open(case_path, "r", encoding="utf-8") as fh:
            obj = json.load(fh)
        if isinstance(obj, dict):
            for key in ("case_id", "caseId", "id", "slug", "name"):
                val = obj.get(key)
                if isinstance(val, str) and val.strip():
                    case_id = val.strip()
                    break
    except (OSError, ValueError):
        pass
    return {
        "skill": {"name": "lit-kg-evidence", "version": "1.1.0"},
        "case_id": case_id,
        "status": status,
        "run_status": {"status": status, "reason": reason},
        "parse": {"status": ("failed" if status == "failed" else "partial"),
                  "reason": reason, "paragraphs_total": 0, "papers_parsed": 0},
        "case_status": ("failed" if status == "failed" else "incomplete"),
        "case_status_reason": reason,
        "missing_information": [],
        "answers": [],
        "document_structure": {},
        "verification": [],
        "output_contract_resolution": {},
        "mirrored_fields": [],
        "task": {"task_md_present": False, "task_md_sha256": "", "task_excerpt": "",
                 "case_keys": []},
        "input_summary": {"case_path": os.path.basename(case_path), "input_dir": "",
                          "files": [], "papers": [], "manifest_records": 0},
        "reading_result": {"papers": [], "graph_stats": {
            "node_count": 0, "edge_count": 0, "entity_type_counts": {},
            "relation_type_counts": {}, "merge_decision_count": 0,
            "conflict_count": 0, "not_merged_count": 0, "unresolved_edge_count": 0,
            "edge_conflict_count": 0}},
        "coverage": {"required_entity_types": ["RESEARCHER", "MATERIAL", "METHOD",
                                               "TASK", "METRIC", "CONCLUSION"],
                     "not_observed_entity_types": [], "note": "no papers parsed"},
        "graph": {"nodes": [], "edges": [], "schema": {
            "node_types": ["PAPER", "RESEARCHER", "MATERIAL", "METHOD", "TASK",
                           "METRIC", "DATASET", "CONCLUSION", "CONCEPT"],
            "relation_types": ["USES", "USED_FOR", "BASED_ON", "OUTPERFORMS",
                               "COMPARES_WITH", "SUPPORTS", "CONTRADICTS", "PROPOSES",
                               "EVALUATES_WITH", "ACHIEVES"],
            "evidence_fields": ["source_id", "paper_id", "paragraph_id", "locator",
                                "quote", "id_source", "evidence_strength",
                                "attribution", "condition", "cue", "voice"]}},
        "entities": [], "relations": [], "queries": [], "sources": [],
        "evidence": {"note": "case.json was not found; nothing was parsed.",
                     "paragraph_index": {}, "source_files": []},
        "alignment": {"merge_decisions": [], "conflicts": [], "not_merged": [],
                      "unresolved_edges": [], "edge_conflicts": []},
        "incremental_update": {"policy": "no papers processed", "papers_processed": [],
                               "steps": []},
        "uncertainty": [reason],
        "limitations": ["未找到 case.json，无法读取任何论文材料；未推断或补造内容。"],
        "change_records": [],
        "provenance": {"script": "src/reproduce.py", "pipeline_version": "1.1.0",
                       "deterministic": True, "model_requests": 0,
                       "generated_at_utc": "",
                       "missing_case_path": case_path},
        "output_contract": {},
        "missing_fields": [],
        "answer": {"papers": [], "graph_stats": {"node_count": 0, "edge_count": 0}},
        "knowledge_graph": {"nodes": [], "edges": []},
        "artifacts": {"written": []},
    }


def _write_result(path, result):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)


def _demo_case_path():
    bases = [os.path.dirname(SCRIPTS), os.path.dirname(os.path.dirname(SCRIPTS))]
    for base in bases:
        cand = os.path.join(base, "examples", "demo_case", "input", "case.json")
        if os.path.exists(cand):
            return cand
    return None


def _run_self_test():
    checks = []

    def add(name, fn):
        try:
            checks.append((name, bool(fn())))
        except Exception:
            checks.append((name, False))

    add("scripts_dir_found",
        lambda: bool(SCRIPTS) and os.path.isfile(os.path.join(SCRIPTS, SCRIPT_FLAG)))
    build_result = None
    pdftext = None
    try:
        from kgraph.build import build_result as _build
        from kgraph import pdftext as _pdftext
        build_result, pdftext = _build, _pdftext
        checks.append(("pipeline_imports", True))
    except Exception:
        checks.append(("pipeline_imports", False))
    demo = _demo_case_path()
    add("demo_case_found", lambda: bool(demo))

    if demo and build_result is not None:
        result = build_result(demo, None, write_exports=False)
        nodes = result["graph"]["nodes"]
        edges = result["graph"]["edges"]
        pidx = result["evidence"]["paragraph_index"]

        def norm(text):
            return re.sub(r"\s+", " ", text or "").strip()

        add("status_success", lambda: result["status"] == "success")
        add("has_nodes", lambda: len(nodes) >= 10)
        add("has_edges", lambda: len(edges) >= 1)
        add("node_evidence", lambda: all(
            any(s.get("source_id") and s.get("paragraph_id") and s.get("quote")
                for s in n.get("sources", []))
            for n in nodes if n["type"] != "PAPER"))
        add("edge_quotes_verifiable", lambda: all(
            norm(e["quote"].rstrip("\u2026")) in norm(
                pidx.get("%s#%s" % (e["source_id"], e["paragraph_id"]), {}).get("text", ""))
            for e in edges))
        add("queries_ge3", lambda: len(result["queries"]) >= 3)
        add("has_undetermined_query", lambda: any(
            "undetermined_total" in (q.get("result") or {}) for q in result["queries"]))
        add("alignment_recorded", lambda: (
            len(result["alignment"]["merge_decisions"]) >= 1
            and len(result["alignment"]["conflicts"]) >= 1))
        add("incremental_steps", lambda: len(result["incremental_update"]["steps"]) == 2)
        add("coverage_present", lambda: "not_observed_entity_types" in result.get("coverage", {}))
        add("parse_and_case_status", lambda: (
            result.get("parse", {}).get("status") == "ok"
            and result.get("case_status") == "complete"))
        add("answers_and_verification", lambda: (
            len(result.get("answers") or []) > 0
            and len(result.get("verification") or []) >= 5
            and all(c.get("status") == "pass" for c in result.get("verification") or [])))
        add("pdftext_module", lambda: pdftext is not None and callable(pdftext.extract_blocks))

    passed = sum(1 for _, ok in checks if ok)
    for name, ok in checks:
        print("  %s  %s" % ("ok" if ok else "FAIL", name))
    print("SELF-TEST %s %d/%d" % ("OK" if passed == len(checks) else "FAILED",
                                  passed, len(checks)))
    return 0 if passed == len(checks) else 1


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Evidence-bound literature knowledge graph builder")
    parser.add_argument("--case", default=os.environ.get("KG_CASE", "/input/case.json"),
                        help="path to case.json (default: /input/case.json)")
    parser.add_argument("--in", dest="in_path", default=None,
                        help="alias for --case (input case.json)")
    parser.add_argument("--out", default=os.environ.get("KG_OUT", "/app/output"),
                        help="output directory (default: /app/output)")
    parser.add_argument("--self-test", action="store_true",
                        help="run bundled checks and print SELF-TEST OK n/n")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    parser.add_argument("--json", dest="json_path", default=None,
                        help="also write a machine-readable copy of result.json here")
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 if the result is not success or has uncertainty")
    parser.add_argument("--budget", type=float,
                        default=float(os.environ.get("KG_BUDGET", "900")),
                        help="soft time budget in seconds (default 900)")
    parser.add_argument("--no-exports", action="store_true",
                        help="only write result.json, skip dot/mermaid/csv exports")
    args = parser.parse_args(argv)

    if args.self_test:
        return _run_self_test()

    if args.version:
        try:
            from kgraph import __version__ as version
        except Exception:
            version = "unknown"
        print("lit-kg-evidence %s" % version)
        return 0

    case_path = args.in_path or args.case
    out_dir = args.out

    if not os.path.exists(case_path):
        reason = ("未找到 case.json：%s。已写出失败结果，未读取任何材料，也未补造内容。"
                  % case_path)
        print("WARNING: case file not found: %s" % case_path, file=sys.stderr)
        print("Hint: pass --case <path/to/case.json>", file=sys.stderr)
        result = _failed_result(case_path, reason)
        try:
            _write_result(os.path.join(out_dir, "result.json"), result)
        except OSError as exc:
            print("WARNING: could not write failure result: %s" % exc, file=sys.stderr)
        print("case_id=%s status=failed nodes=0 edges=0 queries=0" % result["case_id"])
        return 0

    try:
        from kgraph.build import build_result
    except Exception as exc:  # pragma: no cover - import diagnostics
        print("error: E3: failed to import pipeline: %s: %s"
              % (type(exc).__name__, exc), file=sys.stderr)
        print("searched scripts: %s" % "; ".join(SCRIPT_CANDIDATES), file=sys.stderr)
        return 3

    # Budget protection: leave a usable partial result on disk before heavy work.
    try:
        _write_result(os.path.join(out_dir, "result.json"),
                      _failed_result(case_path,
                                     "处理中：已先落盘 partial 结果（预算保护）。",
                                     status="partial"))
    except OSError as exc:
        print("WARNING: could not pre-write partial result: %s" % exc, file=sys.stderr)

    timed_out = False
    old_handler = None
    if args.budget and args.budget > 0 and hasattr(signal, "SIGALRM"):
        def _on_alarm(signum, frame):
            raise TimeoutError("time budget exhausted")
        old_handler = signal.signal(signal.SIGALRM, _on_alarm)
        signal.alarm(max(1, int(args.budget)))

    try:
        result = build_result(case_path, out_dir, write_exports=not args.no_exports)
    except TimeoutError:
        timed_out = True
        result = _failed_result(
            case_path, "时间预算 %.0fs 用尽，已保留 partial 结果与已写出的导出。" % args.budget,
            status="partial")
    except Exception as exc:  # never leak a stack trace to the platform
        reason = "管线处理输入时发生异常：%s: %s" % (type(exc).__name__, exc)
        print("error: E3: %s" % reason, file=sys.stderr)
        result = _failed_result(case_path, reason)
    finally:
        if old_handler is not None:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old_handler)

    target = os.path.join(out_dir, "result.json")
    try:
        _write_result(target, result)
    except OSError as exc:
        print("WARNING: could not write result.json to %s: %s" % (target, exc),
              file=sys.stderr)

    if args.json_path:
        try:
            _write_result(args.json_path, result)
        except OSError as exc:
            print("WARNING: could not write --json copy: %s" % exc, file=sys.stderr)

    stats = result["reading_result"]["graph_stats"]
    print("case_id=%s status=%s nodes=%d edges=%d queries=%d" % (
        result["case_id"], result["status"], stats["node_count"],
        stats["edge_count"], len(result["queries"])))
    print("result=%s" % target)

    if timed_out:
        return 1
    if args.strict and (result.get("status") != "success" or result.get("uncertainty")):
        print("strict: result is not success or has uncertainty; exit 1", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
