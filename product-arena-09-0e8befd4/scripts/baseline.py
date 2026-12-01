#!/usr/bin/env python3
"""Naive paragraph-level baseline used ONLY for a reproducible ablation.

This is not the platform's base agent and its output is not an official score.
It models the common failure mode described in the task: put an entire
paragraph into a single 'assertion' field, cite the paragraph, and skip
subject/relation/object decomposition.  Running it on the same source under the
same provenance extractor isolates the effect of the skill's granularity and
evidence-binding steps.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from scripts import nanopub, provenance as prov_mod, textseg  # noqa: E402
from scripts.pdf_text import extract_pages  # noqa: E402

SECTIONS = {"abstract", "summary", "results", "result", "analysis",
            "discussion", "conclusion", "conclusions"}


def build(case, task_text, materials):
    case_id = case.get("case_id") or (materials[0].stem if materials else "unknown")
    path = materials[0]
    info = extract_pages(path)
    doc = textseg.build_document(info["pages"])
    prov = prov_mod.extract_provenance(path, info["pages"], doc, case_id)
    assertions = []
    n = 0
    for para in doc["paragraphs"]:
        if (para["section"] or "").lower() not in SECTIONS:
            continue
        if len(para["text"].split()) < 15:
            continue
        n += 1
        assertions.append({
            "id": f"BASE-{n:04d}",
            "assertion": {
                "text": para["text"],
                "subject": None,
                "relation": None,
                "object": None,
                "qualifiers": {},
            },
            "evidence": {
                "quote": para["text"],
                "page": para["page"],
                "section": para["section"],
                "char_start": None,
                "char_end": None,
                "evidence_type": "paragraph",
            },
            "confidence": {"score": 0.5, "basis": "no explicit basis"},
            "source": {"title": prov.get("title"), "authors": prov.get("authors"),
                       "year": prov.get("year"), "doi": prov.get("doi"),
                       "version": prov.get("version")},
        })
    return {
        "schema_version": nanopub.SCHEMA_VERSION,
        "result_type": "paragraph_baseline",
        "case_id": case_id,
        "status": "success" if assertions else "partial",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "provenance": prov,
        "document": {"page_count": doc["page_count"], "char_length": len(doc["text"]),
                     "sentence_count": len(doc["sentences"]),
                     "text": doc["text"], "pages": [
                         {"number": p["number"], "start": p["start"], "end": p["end"]}
                         for p in doc["pages"]]},
        "assertions": assertions,
        "question_answers": [],
        "note": "Naive paragraph-level baseline for ablation; not an official evaluation result.",
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--case", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    input_dir = Path(args.input_dir)
    case_path = Path(args.case) if args.case else input_dir / "case.json"
    case = json.loads(case_path.read_text()) if case_path.exists() else {}
    task_path = input_dir / "task.md"
    task = task_path.read_text(encoding="utf-8") if task_path.exists() else ""
    mats = nanopub.discover_inputs(input_dir, case)
    if not mats:
        print("no material found", file=sys.stderr)
        return 2
    result = build(case, task, mats)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"baseline_assertions": len(result["assertions"]),
                      "case_id": result["case_id"], "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
