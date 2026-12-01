#!/usr/bin/env python3
"""Phase 2 of the agent workflow: validate Agent-written claims before export.

The Agent (a language model) does the atomic decomposition; this script does the
mechanical checks the rubric cares about, with no model calls:

  * the quote is an exact substring of `document.text` (anti-fabrication);
  * the quote resolves to char offsets and a page;
  * a controlled relation id is supplied or can be resolved from a cue;
  * subject and object are non-empty;
  * granularity: not overlong, a single relation, no compound causal clause;
  * consistency: negation vs. positive relation, figure/table-only support.

It never edits claims. It reports which ones the export gate would accept and
which would be rejected, so the Agent can repair them before the final run.
`src/reproduce.py` re-applies the same verbatim gate, so validation is not a
substitute for the gate.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from scripts import nanopub, quality, relations  # noqa: E402


def validate(result, claims):
    text = (result.get("document") or {}).get("text") or ""
    valid_rel = {r["id"]: r for r in relations.RELATIONS}
    items = []
    for i, ov in enumerate(claims, 1):
        if not isinstance(ov, dict):
            items.append({"index": i, "status": "rejected",
                          "reasons": ["claim is not an object"]})
            continue
        quote = (ov.get("quote") or ov.get("evidence_quote") or "").strip()
        claim_text = (ov.get("claim") or ov.get("text") or quote).strip()
        reasons, warnings = [], []
        if not quote:
            reasons.append("missing quote")
        elif quote not in text:
            reasons.append("quote is not a verbatim substring of document.text")
        rel = None
        if ov.get("relation") in valid_rel:
            rel = valid_rel[ov["relation"]]
        else:
            found = relations.find_relation(claim_text) or relations.find_relation(quote)
            if found:
                rel = found[0]
            else:
                reasons.append("no valid relation id and no resolvable relation cue")
        subject = (ov.get("subject") or "").strip()
        obj = (ov.get("object") or "").strip()
        if not subject:
            warnings.append("subject not supplied; the export gate will infer it")
        if not obj:
            warnings.append("object not supplied; the export gate will infer it")
        start = text.find(quote) if quote else -1
        page = nanopub._page_at(result, start) if start >= 0 else None
        section, para, sent = (nanopub._locator_at(result, start)
                               if start >= 0 else (None, None, None))
        context = quote + " " + (nanopub._sentence_context(result, text, start)
                                 if start >= 0 else "")
        flags = (nanopub._override_quality_flags(claim_text, quote, rel, subject, obj, context)
                 if rel else [])
        hard_flags = [f for f in flags if f in ("QC_COMPOUND_CLAIM", "QC_EVIDENCE_CONFLICT",
                                                "QC_RELATION_TYPE_REVIEW", "QC_SUBJECT_CONFLICT",
                                                "QC_OBJECT_CONFLICT")]
        status = "rejected" if reasons else ("needs_repair" if hard_flags else "accepted")
        items.append({
            "index": i,
            "status": status,
            "claim": claim_text,
            "word_count": len(claim_text.split()),
            "quote_length": len(quote),
            "relation_id": rel["id"] if rel else None,
            "subject": subject or None,
            "object": obj or None,
            "page": page,
            "section": section,
            "paragraph_id": para,
            "sentence_id": sent,
            "char_start": start if start >= 0 else None,
            "char_end": (start + len(quote)) if start >= 0 else None,
            "reasons": reasons,
            "warnings": warnings + flags,
        })

    n = len(items)
    accepted = [x for x in items if x["status"] == "accepted"]
    bad = [x for x in items if x["status"] == "rejected"]
    repair = [x for x in items if x["status"] == "needs_repair"]
    words = [x["word_count"] for x in items if x.get("word_count")]
    def ratio(pred):
        return round(sum(1 for x in items if pred(x)) / n, 3) if n else 0.0
    summary = {
        "submitted": n,
        "accepted": len(accepted),
        "needs_repair": len(repair),
        "rejected": len(bad),
        "mean_claim_words": round(sum(words) / len(words), 2) if words else None,
        "single_relation_ratio": ratio(lambda x: "QC_COMPOUND_CLAIM" not in x.get("warnings", [])),
        "verbatim_quote_ratio": ratio(lambda x: x["status"] != "rejected"
                                       and "quote is not a verbatim" not in " ".join(x.get("reasons", []))),
        "minimal_sufficient_ratio": ratio(lambda x: (x.get("quote_length") or 10**6) <= 320
                                          and bool(x.get("subject")) and bool(x.get("object"))),
        "verdict": "pass" if n and not bad and not repair else ("empty" if not n else "needs_fix"),
    }
    return {
        "case_id": result.get("case_id"),
        "document_text_sha256": (result.get("document") or {}).get("text_sha256"),
        "summary": summary,
        "items": items,
        "next_step": ("Write accepted claims to claims_override.json with mode "
                      "'replace' if every batch was covered, then rerun "
                      "src/reproduce.py and scripts/verify.py."),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate Agent-written claims.")
    ap.add_argument("--result", required=True)
    ap.add_argument("--claims", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    result = json.loads(Path(args.result).read_text(encoding="utf-8"))
    doc = nanopub.load_override_document(Path(args.claims))
    if doc is None:
        print("could not parse claims file", file=sys.stderr)
        return 1
    report = validate(result, doc["claims"])
    report["declared_mode"] = doc["mode"]
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(payload, encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0 if report["summary"]["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
