#!/usr/bin/env python3
"""Compare skill pipeline vs a naive no-skill proxy on one case.

Usage:
  python3 scripts/compare.py --case examples/example_case/case.json \
      --task examples/example_case/task.md --out /tmp/compare
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from baseline import build_baseline  # noqa: E402
from metrics import compute_metrics  # noqa: E402
from pipeline import run  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--task", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--baseline-json", default=None,
                    help="optional external baseline result.json (e.g. the platform base-Agent "
                         "output) scored with the same metric definitions for a fair comparison")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    skill = run(Path(args.case), Path(args.task) if args.task else None, out / "skill")
    if args.baseline_json:
        with open(args.baseline_json, encoding="utf-8") as fh:
            base = json.load(fh)
        base["baseline_kind"] = f"external result.json: {args.baseline_json}"
    else:
        base = build_baseline(Path(args.case), Path(args.task) if args.task else None)
    sm, bm = compute_metrics(skill), compute_metrics(base)
    keys = ["sections_nonempty", "claim_count", "claims_with_citation", "citation_binding_rate",
            "provenance_rows", "provenance_coverage", "reference_coverage", "gaps_with_evidence",
            "gap_evidence_rate", "contributions_with_evidence", "contribution_alignment_rate",
            "has_change_log", "uncertainty_items"]
    rows = []
    for k in keys:
        sv, bv = sm.get(k), bm.get(k)
        if isinstance(sv, float) and isinstance(bv, float):
            delta = round(sv - bv, 4)
        elif isinstance(sv, (int, bool)) and isinstance(bv, (int, bool)):
            delta = round(float(sv) - float(bv), 4)
        else:
            delta = None
        rows.append({"metric": k, "baseline": bv, "skill": sv, "delta": delta})
    comparison = {
        "case_id": skill.get("case_id"),
        "baseline_kind": base.get("baseline_kind"),
        "metrics": rows,
        "metric_definitions": (
            "All metrics are computed by scripts/metrics.py from a result.json; definitions are "
            "listed in references/quality_metrics.md. Both sides are scored by the same function on "
            "the same input, so the delta is reproducible."
        ),
        "skill_status": skill.get("status"),
        "note": "When --baseline-json is given, the baseline is the platform's own base-Agent "
                "result.json scored with identical metrics (true fair comparison). Otherwise the "
                "baseline is an automated naive-concatenation proxy, not an LLM. Structural metrics "
                "only; no fabricated quality scores.",
    }
    (out / "comparison.json").write_text(json.dumps(comparison, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["| metric | baseline | skill | delta |", "|-|-|-|-|"]
    for r in rows:
        lines.append(f"| {r['metric']} | {r['baseline']} | {r['skill']} | {r['delta']} |")
    (out / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
