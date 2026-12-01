#!/usr/bin/env python3
"""Phase 1 of the agent workflow: build a bounded decomposition worklist.

This step is deterministic and uses **no** model calls.  It reads a
`result.json` produced by `src/reproduce.py`, selects the sentences that are
worth decomposing, and packs them into at most `--max-requests` batches so the
executing Agent can split them into atomic claims within a fixed model-request
budget.  The Agent then writes a `claims_override.json`; `scripts/agent_validate.py`
and the verbatim-quote gate in `src/reproduce.py` check every claim.

The point of the budget is that decomposition is done by the Agent (a language
model), which is what produces genuinely "single, checkable" assertions, while
the deterministic code only prepares inputs and validates outputs.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from scripts import claim_extract  # noqa: E402


def _load(result_path: Path):
    result = json.loads(result_path.read_text(encoding="utf-8"))
    doc = result.get("document", {})
    text = doc.get("text") or ""
    sentences = doc.get("sentence_index")
    if not sentences:
        raise SystemExit(
            "result.json has no document.sentence_index; regenerate it with the "
            "current src/reproduce.py"
        )
    return result, text, sentences


def _eligible(result, sentences):
    """Mirror the deterministic extractor's exclusion rules."""
    text = result["document"]["text"]
    abstract_starts = [s["start"] for s in sentences
                       if (s.get("section") or "").lower() in ("abstract", "summary")]
    first_abstract = min(abstract_starts) if abstract_starts else -1
    out = []
    for s in sentences:
        section = (s.get("section") or "body").lower()
        if section in claim_extract.SKIP_SECTIONS:
            continue
        if s["page"] == 1 and first_abstract >= 0 and s["start"] < first_abstract:
            continue
        stext = text[s["start"]:s["end"]].strip()
        if len(stext) < 40 or len(stext.split()) < 6:
            continue
        if stext[:1] in (".", ",", ";", ":", ")", "]", "}"):
            continue
        if stext.lower().startswith(("figure", "table", "fig.", "tab.")):
            continue
        if len(stext) > 20:
            alpha = sum(c.isalpha() or c.isspace() for c in stext) / len(stext)
            if alpha < 0.60:
                continue
        if any(tok in stext for tok in ("@prefix", "rdf:", "xsd:", "prov:", "obo:")):
            continue
        out.append(s)
    return out


def _pack(eligible, text, max_requests, max_sentences=15, words_per_request=1200):
    total_words = sum(len(text[s["start"]:s["end"]].split()) for s in eligible)
    if not eligible:
        return [], 0
    by_words = math.ceil(total_words / words_per_request)
    by_sentences = math.ceil(len(eligible) / max_sentences)
    n_batches = max(1, min(max_requests, max(by_words, by_sentences)))
    target = max(1, math.ceil(len(eligible) / n_batches))
    batches = []
    for i in range(0, len(eligible), target):
        chunk = eligible[i:i + target]
        if not chunk:
            continue
        batches.append(chunk)
    out = []
    for bi, chunk in enumerate(batches, 1):
        sents = []
        wc = 0
        for s in chunk:
            st = text[s["start"]:s["end"]]
            wc += len(st.split())
            sents.append({
                "sentence_id": s["id"],
                "page": s["page"],
                "section": s.get("section") or "body",
                "paragraph_id": s.get("paragraph_id"),
                "char_start": s["start"],
                "char_end": s["end"],
                "text": st,
            })
        out.append({"batch_id": f"B{bi:03d}", "word_count": wc, "sentences": sents})
    return out, total_words


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the atomic-decomposition worklist.")
    ap.add_argument("--result", required=True, help="result.json from src/reproduce.py")
    ap.add_argument("--out", default=None)
    ap.add_argument("--max-requests", type=int, default=40,
                    help="hard cap on decomposition model requests (default 40)")
    args = ap.parse_args(argv)

    result, text, sentences = _load(Path(args.result))
    eligible = _eligible(result, sentences)
    batches, total_words = _pack(eligible, text, args.max_requests)

    # Budget leaves room for planning, question answering, retries and grading.
    decomposition = len(batches)
    overhead = {
        "plan_and_selection": 1,
        "question_answering": 1,
        "retry_and_repair": max(2, math.ceil(decomposition * 0.3)),
        "validation_and_fixes": 2,
    }
    total_budget = decomposition + sum(overhead.values())
    payload = {
        "case_id": result.get("case_id"),
        "source_file": result.get("provenance", {}).get("source_file"),
        "document_text_sha256": result.get("document", {}).get("text_sha256"),
        "candidate_sentence_count": len(eligible),
        "candidate_word_count": total_words,
        "batch_count": decomposition,
        "request_budget": {
            "decomposition_requests": decomposition,
            "overhead": overhead,
            "total_model_requests": total_budget,
            "hard_limit": 64,
            "fits": total_budget <= 64,
        },
        "model_calls_made_by_this_script": 0,
        "instruction": (
            "For each batch, read the sentences and emit ONE object per atomic "
            "claim. Each claim must be a single subject-relation-object statement "
            "that can be judged true or false alone, keep its conditions and "
            "quantities, and cite a minimal verbatim quote (an exact substring of "
            "the sentence). Write all claim objects into claims_override.json "
            "with mode 'replace' when every batch was processed, else 'augment'. "
            "Run scripts/agent_validate.py before the final reproduce.py call."
        ),
        "batches": batches,
    }
    text_out = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text_out, encoding="utf-8")
    summary = {k: payload[k] for k in ("case_id", "candidate_sentence_count",
                                       "batch_count", "request_budget")}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
