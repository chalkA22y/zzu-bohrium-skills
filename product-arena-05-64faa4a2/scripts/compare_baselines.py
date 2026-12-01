#!/usr/bin/env python3
"""Run skill + local baselines on the bundled example and emit a real comparison.

Output: evidence/baseline_vs_skill.json (numbers are produced by this run, not typed).
The baseline is a local control, NOT the platform's hidden base agent.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG_ROOT / "scripts"))

from weekly_skill.pipeline import run  # noqa: E402
from baseline_naive import build as build_baseline  # noqa: E402
from score_result import score  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=str(PKG_ROOT / "examples" / "case.json"))
    ap.add_argument("--task", default=str(PKG_ROOT / "examples" / "task.md"))
    ap.add_argument("--out", default=str(PKG_ROOT / "evidence" / "baseline_vs_skill.json"))
    ap.add_argument("--workdir", default=None)
    args = ap.parse_args(argv)
    case, task = Path(args.case), Path(args.task)

    tmp = Path(args.workdir) if args.workdir else Path(tempfile.mkdtemp(prefix="wkcompare_"))
    tmp.mkdir(parents=True, exist_ok=True)

    skill = run(case, task, tmp / "skill")
    b_task = build_baseline(case, task, tmp / "baseline_task_only", "task_only")
    b_dump = build_baseline(case, task, tmp / "baseline_raw_dump", "raw_dump")
    b_flat = build_baseline(case, task, tmp / "baseline_flat_extract", "flat_extract")

    report = {
        "note": ("Local reproducible control. 'baseline_task_only' never reads materials; "
                 "'baseline_raw_dump' concatenates raw text without extraction. "
                 "These are NOT the platform's hidden base-agent results."),
        "case": str(case),
        "skill": score(skill),
        "baseline_task_only": score(b_task),
        "baseline_raw_dump": score(b_dump),
        "baseline_flat_extract": score(b_flat),
        "runs": {
            "skill_result": str(tmp / "skill" / "result.json"),
            "baseline_task_only_result": str(tmp / "baseline_task_only" / "result.json"),
            "baseline_raw_dump_result": str(tmp / "baseline_raw_dump" / "result.json"),
            "baseline_flat_extract_result": str(tmp / "baseline_flat_extract" / "result.json"),
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    cols = ["coverage_categories", "traceability_rate", "parameter_rows", "traced_facts",
            "gaps", "conflicts", "completeness_score", "provenance_score",
            "number_traceability_rate", "model_requests"]
    print(f"{'condition':22s} " + " ".join(f"{c[:14]:>14s}" for c in cols))
    for name in ("skill", "baseline_task_only", "baseline_flat_extract", "baseline_raw_dump"):
        row = report[name]
        print(f"{name:22s} " + " ".join(f"{str(row.get(c)):>14s}" for c in cols))
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
