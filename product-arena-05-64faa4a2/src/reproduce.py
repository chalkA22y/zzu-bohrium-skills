#!/usr/bin/env python3
"""Real entry point for the weekly-skill methods/experiments writer.

Usage:
  python3 src/reproduce.py --case /input/case.json --task /input/task.md --out /app/output
  python3 src/reproduce.py                 # platform defaults (/input, /app/output)
  python3 src/reproduce.py --case examples/case.json --task examples/task.md --out /tmp/run

Exit codes: 0 = result.json written (success or honest partial), 2 = fatal write error.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _script_candidates():
    cands = []
    env_dir = os.environ.get("SKILL_SCRIPTS")
    if env_dir:                                    # explicit override, highest priority
        cands.append(os.path.abspath(env_dir))
    cands += [
        os.path.join(ROOT, "scripts"),             # development dir / skill package
        os.path.join(ROOT, "outputs", "scripts"),  # ARM bundle layout
        os.path.join(ROOT, "results", "scripts"),  # platform's second mirror
        os.path.join(HERE, "scripts"),
        os.path.join(os.getcwd(), "scripts"),
        os.path.join(os.getcwd(), "outputs", "scripts"),
    ]
    anc = HERE
    for _ in range(4):                             # fallback: walk up to 4 levels
        parent = os.path.dirname(anc)
        if not parent or parent == anc:
            break
        anc = parent
        cands.append(os.path.join(anc, "scripts"))
        cands.append(os.path.join(anc, "outputs", "scripts"))
        cands.append(os.path.join(anc, "results", "scripts"))
    out = []
    for c in cands:                                # de-duplicate, keep order
        if c not in out:
            out.append(c)
    return out


_CANDIDATES = _script_candidates()
SCRIPTS = next((c for c in _CANDIDATES
                if os.path.isfile(os.path.join(c, "weekly_skill", "pipeline.py"))), None)
if not SCRIPTS:
    print("ERROR: cannot find weekly_skill/pipeline.py. Searched:", file=sys.stderr)
    for c in _CANDIDATES:
        print("  - " + c, file=sys.stderr)
    raise SystemExit(2)

PKG_ROOT = Path(os.path.dirname(SCRIPTS))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from weekly_skill.pipeline import run, SKILL_NAME, SKILL_VERSION  # noqa: E402


def _default_case() -> Path:
    p = Path("/input/case.json")
    if p.exists():
        return p
    return PKG_ROOT / "examples" / "case.json"


def _default_task(case: Path) -> Path:
    p = Path("/input/task.md")
    if p.exists():
        return p
    if case.parent.name == "examples":
        return case.parent / "task.md"
    return case.parent / "task.md"


def _default_out() -> Path:
    env = os.environ.get("WEEKLY_SKILL_OUTPUT_DIR")
    if env:
        return Path(env)
    p = Path("/app/output")
    if p.parent.exists():
        return p
    return Path.cwd() / "output"


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, f"error: 2: {message}\n")


def _self_test() -> int:
    import re
    import tempfile
    from weekly_skill.extract import canon, classify_key
    from weekly_skill.pipeline import _contract_keys
    from score_result import score

    tmp = Path(tempfile.mkdtemp(prefix="weekly_self_test_"))
    case = PKG_ROOT / "examples" / "case.json"
    task = PKG_ROOT / "examples" / "task.md"
    if not case.exists():
        print("SELF-TEST FAILED 0/1")
        print("  FAIL examples/case.json not found")
        return 1
    r = run(case, task if task.exists() else None, tmp / "out")
    ms = (r.get("manuscript") or {}).get("content", "")
    facts = r.get("source_map") or []
    prov = r.get("provenance_check") or {}
    sc = score(r)
    checks = [
        ("modules import", True),
        ("canon lr alias", canon("lr") == "learning_rate"),
        ("classify parameter", classify_key("batch_size") == "parameter"),
        ("classify dataset", classify_key("dataset") == "dataset"),
        ("contract list", _contract_keys(["a", "b"]) == ["a", "b"]),
        ("contract properties", _contract_keys({"properties": {"x": {}}}) == ["x"]),
        ("case_id present", bool(r.get("case_id"))),
        ("honest status", r.get("status") in {"success", "partial", "failed"}),
        ("six coverage keys", set((r.get("coverage") or {}).keys()) >=
         {"steps", "experimental_setup", "parameters", "datasets", "baselines",
          "reproducibility_and_limitations"}),
        ("parameter rows", len(r.get("parameter_table") or []) > 0),
        ("rows sourced", all(p.get("source_id") and p.get("locator")
                             for p in (r.get("parameter_table") or []))),
        ("facts present", len(facts) > 0),
        ("facts re-verified", prov.get("failed") == 0 and prov.get("verified") == len(facts)),
        ("gaps well formed", all(g.get("category") and g.get("question") and g.get("severity")
                                 for g in (r.get("gaps") or []))),
        ("conflict candidates", all(c.get("candidates") for c in (r.get("conflicts") or []))),
        ("citations present", bool(re.search(r"\[S[^\]]+:[^\]]+\]", ms))),
        ("steps present", len(r.get("steps") or []) > 0),
        ("limitations present", len(r.get("limitations") or []) > 0),
        ("commands present", len(r.get("commands") or []) > 0),
        ("number audit clean", sc.get("numeric_tokens_unsourced") == 0),
        ("uncertainty object", isinstance(r.get("uncertainty"), dict)),
        ("repro checklist 12", len(r.get("repro_checklist") or []) == 12),
        ("parse status split", (r.get("parse") or {}).get("status") in {"ok", "partial", "failed"}),
        ("case status split", r.get("case_status") in {"complete", "incomplete", "blocked", "failed"}),
        ("verification >=5", len(r.get("verification") or []) >= 5),
        ("document structure", isinstance(r.get("document_structure"), dict)
         and "page_count" in r["document_structure"]),
        ("answers have page+quote", bool(r.get("answers"))
         and all("page" in a and "quote" in a for a in r["answers"])),
        ("change log", len(r.get("change_log") or []) > 0),
    ]
    passed = sum(1 for _, ok in checks if ok)
    total = len(checks)
    if passed == total:
        print(f"SELF-TEST OK {passed}/{total}")
        return 0
    print(f"SELF-TEST FAILED {passed}/{total}")
    for name, ok in checks:
        if not ok:
            print("  FAIL " + name)
    return 1


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv=None) -> int:
    ap = _Parser(description="Source-grounded methods/experiments section writer")
    ap.add_argument("--case", default=None, help="path to case.json (default /input/case.json)")
    ap.add_argument("--in", dest="case_in", default=None, help="alias for --case (file or directory)")
    ap.add_argument("--task", default=None, help="path to task.md (default /input/task.md)")
    ap.add_argument("--out", default=None,
                    help="output directory, or a .json path for result.json (default /app/output)")
    ap.add_argument("--title", default=None, help="override manuscript title")
    ap.add_argument("--format", default=None, choices=["markdown", "latex", "docx", "pptx"])
    ap.add_argument("--latex", action="store_true", help="also emit manuscript.tex")
    ap.add_argument("--json", dest="json_copy", default=None,
                    help="also write the machine-readable result to this path")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 if the result has warnings (machine-strict mode)")
    ap.add_argument("--timeout", type=float, default=900.0,
                    help="accepted for contract compatibility; the pipeline is bounded")
    ap.add_argument("--self-test", action="store_true", help="run built-in checks and print OK n/n")
    ap.add_argument("--version", action="store_true", help="print skill name and version")
    args = ap.parse_args(argv)

    if args.version:
        print(f"{SKILL_NAME} {SKILL_VERSION}")
        return 0
    if args.self_test:
        return _self_test()

    case_arg = args.case or args.case_in
    case = Path(case_arg) if case_arg else _default_case()
    if case.is_dir():
        case = case / "case.json"
    task = Path(args.task) if args.task else _default_task(case)

    out_arg = Path(args.out) if args.out else _default_out()
    out_file = out_arg if out_arg.suffix.lower() == ".json" else None
    out = out_arg.parent if out_file else out_arg

    # Timeout/failure protection: put an honest partial result on disk first.
    placeholder = {"case_id": case.stem if case else "unknown", "status": "partial",
                   "missing_fields": [],
                   "warnings": ["pre-run placeholder; overwritten by the real result"]}
    try:
        _write_json(out_file or (out / "result.json"), placeholder)
    except Exception as exc:
        print(f"error: 2: cannot write output: {exc}")
        return 2

    class _TimedOut(BaseException):
        pass

    def _on_alarm(signum, frame):
        raise _TimedOut()

    old_handler = None
    if hasattr(signal, "SIGALRM"):
        old_handler = signal.signal(signal.SIGALRM, _on_alarm)
        signal.alarm(max(1, int(args.timeout)))
    try:
        result = run(case, task if task.exists() else None, out, title=args.title,
                     fmt=args.format, emit_latex=args.latex)
    except _TimedOut:
        fallback = {"case_id": case.stem if case else "unknown", "status": "partial",
                    "error": f"timeout after {args.timeout:g}s; partial result kept",
                    "missing_fields": [],
                    "uncertainty": {"level": "high",
                                    "manual_confirmation_required": ["run timed out; inspect partial result"]}}
        try:
            _write_json(out / "result.json", fallback)
            if out_file:
                _write_json(out_file, fallback)
        except Exception:
            print(f"error: 3: timeout after {args.timeout:g}s", file=sys.stderr)
            return 3
        print(f"error: 3: timeout after {args.timeout:g}s", file=sys.stderr)
        return 3
    except Exception as exc:
        fallback = {"case_id": case.stem if case else "unknown", "status": "failed",
                    "error": str(exc), "missing_fields": [],
                    "uncertainty": {"level": "high",
                                    "manual_confirmation_required": ["engine crashed; inspect error"]}}
        try:
            _write_json(out / "result.json", fallback)
            if out_file:
                _write_json(out_file, fallback)
        except Exception:
            print(f"error: 3: {exc}")
            return 3
        print(f"error: 3: {exc}")
        return 3
    finally:
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)
            if old_handler is not None:
                signal.signal(signal.SIGALRM, old_handler)

    if out_file:
        _write_json(out_file, result)
    if args.json_copy:
        try:
            _write_json(Path(args.json_copy), result)
        except Exception as exc:
            print(f"error: 2: cannot write --json copy: {exc}")
            return 2

    summary = {
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "result_json": str(out_file or (out / "result.json")),
        "artifacts": [a.get("path") for a in result.get("artifacts", [])],
        "parameters": len(result.get("parameter_table", [])),
        "traced_facts": len(result.get("source_map", [])),
        "gaps": len(result.get("gaps", [])),
        "conflicts": len(result.get("conflicts", [])),
        "missing_fields": result.get("missing_fields", []),
        "model_requests": result.get("runtime", {}).get("model_requests"),
        "elapsed_seconds": result.get("runtime", {}).get("elapsed_seconds"),
        "parse_status": (result.get("parse") or {}).get("status"),
        "case_status": result.get("case_status"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if args.strict and (result.get("warnings") or []):
        print("error: 1: strict mode: result contains warnings", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
