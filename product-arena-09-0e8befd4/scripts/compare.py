#!/usr/bin/env python3
"""Compare the skill result with the naive paragraph baseline on the same source.

All metrics are computed from the two JSON files, so the comparison is
reproducible by anyone.  This is an internal ablation, not a platform score.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from scripts.nanopub import is_compound_claim  # noqa: E402

REQUIRED_ASSERTION_FIELDS = [
    "assertion.text", "assertion.subject", "assertion.relation", "assertion.object",
    "evidence.quote", "evidence.page", "evidence.char_start", "evidence.char_end",
    "confidence.score", "confidence.basis", "source.title",
]

# Fields a human would otherwise fill by hand when locating evidence.
LOCATOR_FIELDS = [
    "evidence.quote", "evidence.char_start", "evidence.char_end", "evidence.page",
    "evidence.section", "evidence.paragraph_id", "evidence.sentence_id",
    "evidence.source_id",
]


def _get(obj, dotted):
    cur = obj
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def metrics(result):
    text = (result.get("document") or {}).get("text") or ""
    asserts = result.get("assertions") or []
    n = len(asserts)
    if n == 0:
        return {"assertion_count": 0}

    def words(a):
        return len(((a.get("assertion") or {}).get("text") or "").split())

    def present(a, field):
        v = _get(a, field)
        return v is not None and v != "" and v != {} and v != []

    schema = sum(sum(1 for f in REQUIRED_ASSERTION_FIELDS if present(a, f))
                 / len(REQUIRED_ASSERTION_FIELDS) for a in asserts) / n
    quote_ok = sum(1 for a in asserts
                   if (a.get("evidence") or {}).get("quote")
                   and (a["evidence"]["quote"] in text))
    offsets = sum(1 for a in asserts
                  if isinstance((a.get("evidence") or {}).get("char_start"), int)
                  and isinstance((a.get("evidence") or {}).get("char_end"), int))
    pages = sum(1 for a in asserts if (a.get("evidence") or {}).get("page") is not None)
    triple = sum(1 for a in asserts
                 if present(a, "assertion.subject") and present(a, "assertion.relation")
                 and present(a, "assertion.object"))
    single = sum(1 for a in asserts
                 if (a.get("assertion") or {}).get("relation") is not None
                 and not is_compound_claim((a.get("assertion") or {}).get("text") or ""))
    overlong = sum(1 for a in asserts if words(a) > 50)
    qa = result.get("question_answers") or []
    qa_ok = sum(1 for q in qa if q.get("answer") and q.get("evidence_candidates"))
    prov = result.get("provenance") or {}
    prov_fields = [prov.get(k) for k in ("title", "authors", "year", "doi",
                                         "source_sha256", "version")]
    locator_total = sum(sum(1 for f in LOCATOR_FIELDS if present(a, f)) for a in asserts)
    evidence_pages = {(a.get("evidence") or {}).get("page") for a in asserts
                      if (a.get("evidence") or {}).get("page") is not None}
    return {
        "assertion_count": n,
        "mean_claim_words": round(sum(words(a) for a in asserts) / n, 2),
        "max_claim_words": max(words(a) for a in asserts),
        "overlong_claims_gt50w": overlong,
        "single_relation_ratio": round(single / n, 3),
        "subject_relation_object_ratio": round(triple / n, 3),
        "schema_completeness": round(schema, 3),
        "verbatim_quote_ratio": round(quote_ok / n, 3),
        "char_offsets_present_ratio": round(offsets / n, 3),
        "page_present_ratio": round(pages / n, 3),
        "evidence_locatable_ratio": round(sum(
            1 for a in asserts
            if (a.get("evidence") or {}).get("quote") in text
            and (a.get("evidence") or {}).get("page") is not None
            and isinstance((a.get("evidence") or {}).get("char_start"), int)
        ) / n, 3),
        "provenance_fields_present": sum(1 for v in prov_fields if v),
        "question_answers_with_evidence": qa_ok,
        "locator_fields_total": locator_total,
        "mean_locator_fields_per_assertion": round(locator_total / n, 2),
        "distinct_evidence_pages": len(evidence_pages),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--skill", required=True)
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    skill = json.loads(Path(args.skill).read_text(encoding="utf-8"))
    base = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    ms, mb = metrics(skill), metrics(base)
    keys = [k for k in ms if k in mb and isinstance(ms[k], (int, float))]
    rows = []
    for k in keys:
        rows.append({"metric": k, "baseline": mb[k], "skill": ms[k],
                     "delta": round(ms[k] - mb[k], 3) if isinstance(ms[k], (int, float)) else None})
    payload = {
        "case_id": skill.get("case_id"),
        "note": ("Internal reproducible ablation: baseline is a naive paragraph-level "
                 "extractor bundled with this skill, not the platform's base agent. "
                 "Not an official score."),
        "baseline_metrics": mb,
        "skill_metrics": ms,
        "comparison": rows,
    }
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"| metric | baseline | skill | delta |")
    print("|-|-|-|-|")
    for r in rows:
        print(f"| {r['metric']} | {r['baseline']} | {r['skill']} | {r['delta']} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
