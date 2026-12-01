#!/usr/bin/env python3
"""Fair same-input comparison of two result.json files.

This is the harness for the "use gain" rubric item.  It compares any two runs
that were produced from the *same* source and checks that they really are the
same input before reporting a delta, so a comparison cannot silently use a
different paper.  Metrics are computed by the same code used by `compare.py`.

Typical use:

  # naive paragraph baseline vs. the skill
  python3 scripts/compare_runs.py --left evidence/baseline_example.json \\
      --right examples/expected/result.example.json \\
      --left-label naive_paragraph --right-label skill_v1 --out evidence/comparison_fair.json

  # deterministic-only skill vs. the same skill after Agent decomposition
  python3 scripts/compare_runs.py --left examples/expected/result.example.json \\
      --right examples/expected/result.agent.example.json \\
      --left-label skill_auto --right-label skill_plus_agent --out evidence/comparison_agent.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from scripts import compare  # noqa: E402

METRIC_DEFINITIONS = {
    "assertion_count": "number of assertion objects in result.json",
    "mean_claim_words": "mean whitespace tokens in assertion.text",
    "max_claim_words": "maximum whitespace tokens in assertion.text",
    "overlong_claims_gt50w": "number of assertions whose text has > 50 words",
    "single_relation_ratio": "share of assertions that do not split into >1 relation-bearing clause",
    "subject_relation_object_ratio": "share of assertions with non-empty subject, relation and object",
    "schema_completeness": "share of required assertion fields (text, subject, relation, object, quote, page, offsets, confidence score+basis, source title) that are non-empty",
    "verbatim_quote_ratio": "share of evidence.quote strings that are exact substrings of document.text",
    "char_offsets_present_ratio": "share of assertions with integer char_start and char_end",
    "page_present_ratio": "share of assertions with a non-null page",
    "evidence_locatable_ratio": "share of assertions whose quote is in the text AND page and offsets are present",
    "provenance_fields_present": "count of non-null provenance fields among title, authors, year, doi, source_sha256, version",
    "question_answers_with_evidence": "number of question answers with both an answer and evidence candidates",
    "locator_fields_total": "total number of auto-filled evidence-locator fields across all assertions (quote, char_start, char_end, page, section, paragraph_id, sentence_id, source_id)",
    "mean_locator_fields_per_assertion": "locator_fields_total divided by assertion_count; a proxy for manual field-entry work removed",
    "distinct_evidence_pages": "number of distinct pages that evidence spans point to",
}


def _fairness(left, right):
    ld = (left.get("document") or {})
    rd = (right.get("document") or {})
    lp = (left.get("provenance") or {})
    rp = (right.get("provenance") or {})
    lh, rh = ld.get("text_sha256"), rd.get("text_sha256")
    lt, rt = ld.get("text"), rd.get("text")
    if lh and rh:
        same_doc = lh == rh
    elif isinstance(lt, str) and isinstance(rt, str):
        same_doc = (lt == rt and bool(lt))
    else:
        same_doc = False
    checks = {
        "same_case_id": bool(left.get("case_id")) and left.get("case_id") == right.get("case_id"),
        "same_document": same_doc,
        "same_document_sha256": bool(lh) and lh == rh,
        "same_source_sha256": bool(lp.get("source_sha256"))
        and lp.get("source_sha256") == rp.get("source_sha256"),
    }
    checks["fair"] = (checks["same_case_id"] and checks["same_document"]
                      and checks["same_source_sha256"])
    return checks


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--left", required=True)
    ap.add_argument("--right", required=True)
    ap.add_argument("--left-label", default="left")
    ap.add_argument("--right-label", default="right")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    left = json.loads(Path(args.left).read_text(encoding="utf-8"))
    right = json.loads(Path(args.right).read_text(encoding="utf-8"))
    ml, mr = compare.metrics(left), compare.metrics(right)
    keys = [k for k in ml if k in mr and isinstance(ml[k], (int, float))]
    rows = [{"metric": k, "left": ml[k], "right": mr[k],
             "delta_right_minus_left": round(mr[k] - ml[k], 3)} for k in keys]
    fair = _fairness(left, right)
    md = [f"| metric | {args.left_label} | {args.right_label} | delta |", "|-|-|-|-|"]
    md += [f"| {r['metric']} | {r['left']} | {r['right']} | {r['delta_right_minus_left']} |"
           for r in rows]
    payload = {
        "case_id": right.get("case_id") or left.get("case_id"),
        "left_label": args.left_label,
        "right_label": args.right_label,
        "fairness": fair,
        "note": ("Same-input comparison harness. Fairness is checked from case_id, "
                 "document.text_sha256 and provenance.source_sha256. This is an "
                 "internal reproducible comparison; only the platform can run the "
                 "official base-Agent vs. skill-Agent contrast."),
        "metrics": {"left": ml, "right": mr, "rows": rows},
        "metric_definitions": METRIC_DEFINITIONS,
        "markdown_table": "\n".join(md),
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
    print(payload["markdown_table"])
    print("\nfair:", fair)
    return 0 if fair["fair"] else 1


if __name__ == "__main__":
    sys.exit(main())
