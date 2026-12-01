#!/usr/bin/env python3
"""A deliberately naive, reproducible 'generic summary' baseline.

This is NOT the platform's base Agent. It is a deterministic proxy used only to
quantify what the pipeline adds on the same input: it emits one flat summary and
copies it into every card field, with no section alignment and no anchors.
"""
import os
import sys
import json
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import papertool  # noqa: E402

FIELDS = ["research_question", "data", "methods", "findings", "conclusions", "limitations"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    a = ap.parse_args(argv)
    os.makedirs(a.output, exist_ok=True)
    case, task_text = papertool.load_case(a.input)
    files = papertool.discover_inputs(a.input)
    if not files:
        result = {
            "case_id": papertool.guess_case_id(case, a.input),
            "baseline": "generic-first-sentences",
            "status": "unable",
            "status_reason": "no readable material",
            "reading_result": {"paper_card": {}, "outline": []},
            "evidence": [],
        }
    else:
        primary = files[0]
        for p in files:
            if p.lower().endswith(".pdf"):
                primary = p; break
        pages, backend, warnings = papertool.extract_document(primary)
        sections, blocks, sw, gtext = papertool.build_structure(pages)
        flat = " ".join(b["text"] for b in blocks if b["canonical"] not in papertool.STOP_CANON)
        sents = papertool.split_sentences(flat)
        summary = " ".join(sents[:8])[:1200]
        card = {f: ([{"text": summary, "confidence": "low", "evidence_id": None,
                      "anchor": None}] if summary else []) for f in FIELDS}
        result = {
            "case_id": papertool.guess_case_id(case, a.input),
            "baseline": "generic-first-sentences",
            "status": "success" if summary else "unable",
            "status_reason": "flat summary; no section alignment, no field separation, no anchors",
            "input": {"source_files": [{"path": os.path.basename(primary), "backend": backend}],
                      "pages": len(pages), "extractor": backend},
            "reading_result": {
                "paper_meta": papertool.guess_meta(pages, sections, blocks, gtext),
                "paper_card": card,
                "outline": [],
                "knowledge_points": [],
            },
            "evidence": [],
            "uncertainty": [],
            "sources": [{"path": os.path.basename(primary), "backend": backend}],
            "change_records": [{"step": "baseline_generic_summary", "note": "first 8 sentences copied to all fields"}],
        }
    with open(os.path.join(a.output, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("baseline wrote %s/result.json (status=%s)" % (a.output, result["status"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
