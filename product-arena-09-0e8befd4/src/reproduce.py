#!/usr/bin/env python3
"""Real entry point for the nanopublication reading skill.

Usage (platform):
    python3 src/reproduce.py            # reads /input, writes /app/output/result.json

Usage (local / example):
    python3 src/reproduce.py --input-dir examples --case examples/case.json \
        --task examples/task.md --out /tmp/result.json

The script always attempts to write a valid result.json, even for missing or
scanned input.  Exit code is 0 when a result file was written (including honest
partial/failed statuses); 1 only for an unexpected internal exception.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import signal
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def _find_scripts_root():
    """Locate the directory that contains the `scripts` package.

    The platform copies the entry point to the bundle top level (`src/`) while
    the skill code lives under `outputs/` (mirrored to `results/`).  We use a
    package import (`from scripts import ...`), so the directory to add to
    sys.path is the *parent* of `scripts`, not `scripts` itself.
    """
    cands = []
    env_dir = os.environ.get("SKILL_SCRIPTS")
    if env_dir:                                     # explicit override first
        cands.append(env_dir)
        cands.append(os.path.dirname(os.path.abspath(env_dir)))
    cands += [
        str(ROOT),                                  # dev dir / skill package
        os.path.join(str(ROOT), "outputs"),         # ARM bundle layout
        os.path.join(str(ROOT), "results"),         # platform mirror copy
        str(HERE),
        os.path.join(str(HERE), "outputs"),
        os.path.join(str(HERE), "results"),
        os.getcwd(),
        os.path.join(os.getcwd(), "outputs"),
        os.path.join(os.getcwd(), "results"),
    ]
    anc = str(HERE)
    for _ in range(4):                              # fallback: walk up 4 levels
        parent = os.path.dirname(anc)
        if not parent or parent == anc:
            break
        anc = parent
        cands += [anc, os.path.join(anc, "outputs"), os.path.join(anc, "results")]

    searched, seen = [], set()
    for c in cands:
        if not c:
            continue
        c = os.path.abspath(c)
        if c in seen:
            continue
        seen.add(c)
        searched.append(os.path.join(c, "scripts"))
        if os.path.isfile(os.path.join(c, "scripts", "__init__.py")):
            return c, searched
    return None, searched


SCRIPTS_ROOT, SEARCHED = _find_scripts_root()
if SCRIPTS_ROOT is None:
    sys.stderr.write("Could not locate the `scripts` package. Searched:\n")
    for p in SEARCHED:
        sys.stderr.write("  " + p + "\n")
    sys.exit(2)
if SCRIPTS_ROOT not in sys.path:
    sys.path.insert(0, SCRIPTS_ROOT)

from scripts import nanopub  # noqa: E402

VERSION = "1.2.0"


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _read_text(path: Path):
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def _atomic_write(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def _self_test():
    """Run the bundled selftest + robustness suites and print exact counts."""
    import subprocess
    suites = []
    for script in ("selftest.py", "robustness_test.py"):
        path = os.path.join(SCRIPTS_ROOT, "scripts", script)
        try:
            proc = subprocess.run([sys.executable, path], capture_output=True,
                                  text=True, timeout=300)
            data = json.loads(proc.stdout) if proc.stdout else {}
        except Exception as exc:
            suites.append((script, 0, 0, 1, str(exc)))
            continue
        cases = data.get("cases", [])
        passed = sum(1 for c in cases if c.get("ok"))
        suites.append((script, passed, len(cases), proc.returncode, ""))
    total = sum(s[2] for s in suites)
    passed = sum(s[1] for s in suites)
    ok = total > 0 and passed == total and all(s[3] == 0 for s in suites)
    print(f"SELF-TEST OK {passed}/{total}" if ok else f"SELF-TEST FAILED {passed}/{total}")
    for script, p, t, rc, err in suites:
        print(f"  {script}: {p}/{t} (exit {rc})" + (f" {err}" if err else ""))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Extract nanopublication-style assertions with evidence.")
    ap.add_argument("--version", action="version", version=f"nanopub-reading {VERSION}")
    ap.add_argument("--self-test", action="store_true",
                    help="run bundled selftest + robustness tests; prints SELF-TEST OK n/n")
    ap.add_argument("--input-dir", "--in", dest="input_dir",
                    default=os.environ.get("NANOPUB_INPUT", "/input"))
    ap.add_argument("--case", default=None, help="case.json path (default <input-dir>/case.json)")
    ap.add_argument("--task", default=None, help="task.md path (default <input-dir>/task.md)")
    ap.add_argument("--out", default=os.environ.get("NANOPUB_OUT", "/app/output/result.json"))
    ap.add_argument("--workdir", default=os.environ.get("NANOPUB_WORK", "/app/work"))
    ap.add_argument("--overrides", default=None, help="optional claims_override.json")
    ap.add_argument("--max-claims", type=int, default=400)
    ap.add_argument("--json", metavar="PATH", default=None,
                    help="also write a machine-readable copy of result.json")
    ap.add_argument("--timeout", type=int, default=0,
                    help="wall-clock timeout seconds (0 = disabled)")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 unless status is success")
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()

    started = time.time()
    input_dir = Path(args.input_dir)
    case_path = Path(args.case) if args.case else input_dir / "case.json"
    task_path = Path(args.task) if args.task else input_dir / "task.md"
    out_path = Path(args.out)
    workdir = Path(args.workdir)

    case = _read_json(case_path) if case_path.exists() else {}
    # If the platform pre-created a skeleton result with an explicit contract
    # resolution, honour its `field` names instead of inferring them.
    pre = _read_json(out_path) if out_path.exists() else {}
    if isinstance(pre.get("output_contract_resolution"), list) and not case.get("output_contract_resolution"):
        case["output_contract_resolution"] = pre["output_contract_resolution"]
    task_text = _read_text(task_path) if task_path.exists() else ""

    warnings = []
    if not case_path.exists():
        warnings.append(f"case file not found: {case_path}")
    if not task_path.exists():
        warnings.append(f"task file not found: {task_path}")

    # Write a partial placeholder before heavy work so a crashed/timed-out run
    # still leaves a valid result file on disk.
    stub = {
        "schema_version": nanopub.SCHEMA_VERSION,
        "result_type": "nanopublication_bundle",
        "case_id": case.get("case_id") or "unknown-case",
        "pdf_engine": None,
        "parse": {"status": "partial", "pdf_engine": None, "pages": 0},
        "case_status": "incomplete",
        "missing_information": [],
        "verification": [],
        "document_structure": {},
        "output_contract_resolution": [],
        "status": "partial",
        "status_detail": {"code": "partial",
                          "parse_status": "partial", "case_status": "incomplete",
                          "reason": "run in progress; placeholder written before heavy work",
                          "human_takeover": "Inspect the final result; rerun if this placeholder remains."},
        "generated_at": _now(), "assertions": [], "question_answers": [],
        "provenance": {}, "sources": [], "document": {}, "quality_report": {},
        "uncertainties": [{"item": "runtime", "status": "partial",
                            "detail": "placeholder written before extraction"}],
        "metrics": {}, "change_records": [],
        "agent_workflow": {"phase1_scaffold": False, "phase2_agent_decomposition": False,
                           "required": True},
    }
    try:
        _atomic_write(out_path, stub)
    except Exception:
        pass

    def _on_timeout(signum, frame):
        raise TimeoutError(f"wall-clock timeout after {args.timeout}s")

    alarm_set = False
    if args.timeout and hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, _on_timeout)
        signal.alarm(args.timeout)
        alarm_set = True

    try:
        materials = nanopub.discover_inputs(input_dir, case)
        embedded = nanopub._embed_text_from_case(case) if not materials else None
        result = nanopub.build_result(
            case, task_text, materials,
            case_id=None, embed_text=embedded,
        )
        result["run"] = {
            "entry_point": "src/reproduce.py",
            "skill_version": "1.2.0",
            "python": platform.python_version(),
            "started_at": started and datetime.fromtimestamp(started, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "finished_at": _now(),
            "duration_seconds": round(time.time() - started, 3),
            "argv": sys.argv[1:],
            "case_path": str(case_path),
            "task_path": str(task_path),
            "materials": [p.name for p in materials],
            "warnings": warnings,
        }

        override_path = Path(args.overrides) if args.overrides else None
        if override_path is None:
            for cand in (workdir / "claims_override.json", out_path.parent / "claims_override.json"):
                if cand.exists():
                    override_path = cand
                    break
        if override_path and override_path.exists():
            ovd = nanopub.load_override_document(override_path)
            if ovd is not None:
                nanopub.apply_overrides(result, ovd["claims"],
                                        result.get("document", {}).get("text", ""),
                                        mode=ovd["mode"])
                result["run"]["overrides"] = str(override_path)
                result["run"]["override_mode"] = result.get("override_report", {}).get("effective_mode", ovd["mode"])
                if result.get("assertions"):
                    result["status"] = "success"
                    result["status_detail"]["code"] = "success"
                    result["status_detail"]["reason"] = (
                        "Assertions produced (deterministic plus verified Agent overrides).")
                elif result.get("status") == "success":
                    result["status"] = "partial"
                    result["status_detail"]["code"] = "partial"

                # Overrides change the assertion ids, so rebuild answer->assertion
                # links against the final assertion set (avoids dangling ids).
                doc = result.get("document") or {}
                text = doc.get("text") or ""
                sents = [{**s, "text": text[s["start"]:s["end"]]}
                         for s in doc.get("sentence_index", [])]
                questions = nanopub.extract_questions(task_text, case)
                result["question_answers"] = nanopub.answer_questions(
                    {"sentences": sents}, questions, result.get("assertions", []))
                result.setdefault("metrics", {})["question_answers_with_assertion_support"] = sum(
                    1 for a in result["question_answers"] if a.get("supporting_assertion_ids"))

        if result["run"].get("overrides"):
            result["agent_workflow"] = {
                "phase1_scaffold": True,
                "phase2_agent_decomposition": True,
                "required": False,
                "mode": result["run"].get("override_mode"),
                "accepted_agent_claims": result.get("override_report", {}).get("accepted", 0),
            }
        else:
            result["agent_workflow"] = {
                "phase1_scaffold": True,
                "phase2_agent_decomposition": False,
                "required": True,
                "reason": ("Deterministic claims are a fallback; run the Agent decomposition "
                           "pass for single-statement granularity."),
                "next_command": ("python3 scripts/agent_prep.py --result <this result.json> "
                                 "--out <workdir>/agent_batches.json"),
                "budget_total_model_requests": 64,
                "note": ("Read agent_batches.json, write claims_override.json, run "
                         "scripts/agent_validate.py, then rerun src/reproduce.py with "
                         "--overrides."),
            }

        _atomic_write(out_path, result)
        log = {
            "generated_at": result["generated_at"],
            "case_id": result["case_id"],
            "status": result["status"],
            "metrics": result.get("metrics", {}),
            "assertion_count": len(result.get("assertions", [])),
            "question_answers": len(result.get("question_answers", [])),
            "out": str(out_path),
            "agent_workflow": result.get("agent_workflow"),
            "run": result["run"],
        }
        _atomic_write(out_path.parent / "run_log.json", log)
        if args.workdir:
            try:
                workdir.mkdir(parents=True, exist_ok=True)
                _atomic_write(workdir / "result.json", result)
            except Exception:
                pass

        if args.json:
            _atomic_write(Path(args.json), result)
        print(json.dumps({
            "status": result["status"],
            "case_id": result["case_id"],
            "assertions": len(result.get("assertions", [])),
            "metrics": result.get("metrics", {}),
            "out": str(out_path),
        }, ensure_ascii=False))
        if alarm_set:
            signal.alarm(0)
        if args.strict and result["status"] != "success":
            return 1
        return 0
    except Exception as exc:  # pragma: no cover - defensive
        if 'alarm_set' in dir() and alarm_set:
            signal.alarm(0)
        timeout = isinstance(exc, TimeoutError)
        err = {
            "schema_version": nanopub.SCHEMA_VERSION,
            "result_type": "nanopublication_bundle",
            "case_id": case.get("case_id") or (materials[0].stem if 'materials' in dir() and materials else "unknown-case"),
            "status": "failed",
            "status_detail": {"code": "failed",
                              "reason": (f"timeout: {exc}" if timeout else f"internal error: {exc}"),
                              "human_takeover": "Inspect the placeholder/final result and rerun."},
            "generated_at": _now(),
            "assertions": [],
            "question_answers": [],
            "uncertainties": [{"item": "runtime", "status": "error", "detail": str(exc)}],
            "error": {"type": type(exc).__name__, "message": str(exc),
                      "traceback_tail": traceback.format_exc().splitlines()[-8:]},
            "run": {"argv": sys.argv[1:], "python": platform.python_version()},
        }
        try:
            _atomic_write(out_path, err)
        except Exception:
            pass
        print(f"error: {'timeout' if timeout else 'internal'}: {exc}", file=sys.stderr)
        return 1 if timeout else 3


if __name__ == "__main__":
    sys.exit(main())
