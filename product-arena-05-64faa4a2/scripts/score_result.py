#!/usr/bin/env python3
"""Score a result.json on mechanical, reproducible completeness/provenance metrics.

The score is intentionally simple and fully specified in references/scoring_rubric.md.
It does not judge scientific prose quality; it measures whether the six required
elements are present, whether values are structurally sourced, and whether gaps
and conflicts were surfaced.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List

CITATION_RE = re.compile(r"\[S[A-Za-z0-9_]+:[^\]]+\]")
NUM_RE = re.compile(r"(?<![\w.])[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?(?![\w.])")


def _norm_num(t: str) -> str:
    try:
        return f"{float(t):.10g}"
    except Exception:
        return str(t)


def _clean_for_number_audit(ms: str) -> str:
    """Drop headings, citation tags and table separators so section numbers do
    not masquerade as scientific values."""
    text = CITATION_RE.sub(" ", ms)
    lines = []
    for line in text.splitlines():
        st = line.lstrip()
        if st.startswith("#"):
            continue
        if st and set(st.replace("|", "").replace(":", "").replace("-", "").strip()) == set():
            continue
        lines.append(line)
    return "\n".join(lines)


def _number_audit(ms: str, r: Dict[str, Any], params: List[Any],
                  facts: List[Any]) -> Dict[str, Any]:
    """Heuristic: which numbers in the manuscript can be matched to a sourced
    value or to a real derived count? Not a scientific proof, an audit aid."""
    text = _clean_for_number_audit(ms)
    tokens = NUM_RE.findall(text)
    grounded = set()

    def add(v: Any) -> None:
        for t in NUM_RE.findall(str(v)):
            grounded.add(_norm_num(t))

    for p in params:
        if isinstance(p, dict):
            add(p.get("value", ""))
    for f in facts:
        if isinstance(f, dict):
            add(f.get("value", ""))
    coverage = r.get("coverage") or {}
    derived = [len(params), len(facts), len(r.get("gaps") or []),
               len(r.get("conflicts") or []), len(r.get("steps") or []),
               len(r.get("datasets") or []), len(r.get("splits") or []),
               len(r.get("baselines") or []), len(r.get("metrics") or []),
               len(r.get("commands") or []), len(r.get("limitations") or []),
               len(r.get("sources") or []), len(r.get("sections") or [])]
    if isinstance(coverage, dict):
        for v in coverage.values():
            if isinstance(v, dict):
                derived.append(v.get("count", 0))
    for d in derived:
        add(d)
    for src in (r.get("sources") or []):
        if isinstance(src, dict):
            add(src.get("lines", src.get("line_count", 0)))
    section_numbers = {f"3.{i}" for i in range(1, 10)}
    found = [_norm_num(t) for t in tokens if _norm_num(t) not in section_numbers]
    traceable = [t for t in found if t in grounded]
    unsourced = [t for t in found if t not in grounded]
    return {
        "numeric_tokens_audited": len(found),
        "numeric_tokens_traceable": len(traceable),
        "numeric_tokens_unsourced": len(unsourced),
        "number_traceability_rate": round(len(traceable) / len(found), 3) if found else 0.0,
        "unsourced_number_samples": unsourced[:10],
    }


def _manuscript(r: Dict[str, Any]) -> str:
    m = r.get("manuscript")
    if isinstance(m, dict):
        return str(m.get("content", ""))
    if isinstance(m, str):
        return m
    t = r.get("target_artifact")
    if isinstance(t, dict):
        return str(t.get("content", ""))
    return ""


def score(r: Dict[str, Any]) -> Dict[str, Any]:
    ms = _manuscript(r)
    params = r.get("parameter_table") or []
    facts = r.get("source_map") or r.get("provenance") or []
    gaps = r.get("gaps") or []
    conflicts = r.get("conflicts") or []

    cov = r.get("coverage") or {}
    if isinstance(cov, dict) and cov and all(isinstance(v, dict) for v in cov.values()):
        covered = {k: bool(v.get("covered")) for k, v in cov.items()}
    else:
        covered = {
            "steps": bool(r.get("steps")),
            "experimental_setup": bool(r.get("hardware") or r.get("software") or r.get("seeds")),
            "parameters": bool(params),
            "datasets": bool(r.get("datasets") or r.get("splits")),
            "baselines": bool(r.get("baselines")),
            "reproducibility_and_limitations": bool(r.get("commands") or r.get("limitations")),
        }
    cat_count = sum(1 for v in covered.values() if v)
    coverage_ratio = cat_count / 6.0

    sourced = 0
    for p in params:
        if isinstance(p, dict) and p.get("source_id") and p.get("locator"):
            sourced += 1
    traceability_rate = sourced / len(params) if params else 0.0

    citations = CITATION_RE.findall(ms)
    nums = NUM_RE.findall(ms)
    chars = len(ms)
    completeness = round(100 * (0.45 * coverage_ratio
                                + 0.25 * min(sourced / 10.0, 1.0)
                                + 0.30 * min(len(facts) / 20.0, 1.0)), 1)
    provenance = round(100 * traceability_rate, 1)
    gap_detection = len(gaps) + len(conflicts)
    audit = _number_audit(ms, r, params, facts)
    pc = r.get("provenance_check") or {}
    return {
        "coverage_categories": cat_count,
        "coverage_ratio": round(coverage_ratio, 3),
        "coverage_detail": covered,
        "parameter_rows": len(params),
        "parameter_rows_with_source": sourced,
        "traceability_rate": round(traceability_rate, 3),
        "traced_facts": len(facts),
        "gaps": len(gaps),
        "conflicts": len(conflicts),
        "gap_plus_conflict": gap_detection,
        "citation_count": len(citations),
        "numeric_tokens_in_manuscript": len(nums),
        "citations_per_1k_chars": round(1000 * len(citations) / chars, 2) if chars else 0.0,
        "manuscript_chars": chars,
        "completeness_score": completeness,
        "provenance_score": provenance,
        "model_requests": (r.get("runtime") or {}).get("model_requests"),
        "status": r.get("status"),
        "provenance_checked": pc.get("checked"),
        "provenance_verified": pc.get("verified"),
        "provenance_failed": pc.get("failed"),
        "provenance_unchecked": pc.get("unchecked"),
        "provenance_verification_rate": pc.get("verification_rate"),
        **audit,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("result_json")
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--manuscript", default=None,
                    help="audit this manuscript file against the result's sources instead")
    args = ap.parse_args(argv)
    r = json.loads(Path(args.result_json).read_text(encoding="utf-8"))
    if args.manuscript:
        r["manuscript"] = {"content": Path(args.manuscript).read_text(encoding="utf-8")}
    s = score(r)
    text = json.dumps(s, ensure_ascii=False, indent=2)
    if args.json_out:
        Path(args.json_out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
