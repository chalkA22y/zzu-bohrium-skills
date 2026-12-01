"""Naive baseline control (NOT the platform's base agent).

This is a reproducible "do the minimum" pipeline: keep the manuscript untouched,
keep every bibliography record (no deduplication, no renumbering, no insertion),
and just format the list. It exists only so the skill's improvement can be
measured with the same auditor on the same input. The platform's own
skill-vs-base-agent comparison remains authoritative.
"""
import json
import os
import sys

from caseio import load_case
from dedupe import deduplicate
from styles import format_reference
from audit import audit
from export import to_bibtex, to_ris
from textutil import sha256_text


def run_baseline(input_dir, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    case = load_case(input_dir)
    entries = case["references"]
    manuscript = case["manuscript"]
    style = case["style"]
    # count redundancy without removing it
    _, report, _, _ = deduplicate(entries)
    duplicate_count = len(entries) - report["canonical_entry_count"]

    lines = []
    for i, e in enumerate(entries):
        num = i + 1 if style not in ("apa", "author_year") else None
        text = format_reference(e, style, num)
        lines.append(f"[{num}] {text}" if num else text)
    refs_md = "# References\n\n" + "\n\n".join(lines) + "\n" if lines else "# References\n\n(none)\n"

    metrics = audit(manuscript, entries, duplicate_count=duplicate_count, style=style)
    result = {
        "case_id": case["case_id"],
        "pipeline": "naive_baseline_control",
        "note": ("Deterministic naive control written by this package. It is NOT the "
                 "official base-agent run; it performs no dedup, insertion or renumbering."),
        "status": "ok" if manuscript and entries else "partial",
        "target_style": style,
        "manuscript": manuscript,
        "metrics": metrics,
        "audit": metrics,
        "manuscript_sha256": sha256_text(manuscript) if manuscript else None,
        "outputs": {"manuscript": "manuscript.baseline.md",
                    "references": "references.baseline.md"},
    }
    with open(os.path.join(output_dir, "manuscript.baseline.md"), "w", encoding="utf-8") as fh:
        fh.write(manuscript or "")
    with open(os.path.join(output_dir, "references.baseline.md"), "w", encoding="utf-8") as fh:
        fh.write(refs_md)
    with open(os.path.join(output_dir, "references.baseline.bib"), "w", encoding="utf-8") as fh:
        fh.write(to_bibtex(entries))
    with open(os.path.join(output_dir, "references.baseline.ris"), "w", encoding="utf-8") as fh:
        fh.write(to_ris(entries))
    with open(os.path.join(output_dir, "baseline_result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    return result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    inp, out = "/input", "/app/output/baseline"
    i = 0
    while i < len(argv):
        if argv[i] in ("--input", "-i") and i + 1 < len(argv):
            inp = argv[i + 1]; i += 2
        elif argv[i] in ("--output", "-o") and i + 1 < len(argv):
            out = argv[i + 1]; i += 2
        else:
            i += 1
    r = run_baseline(inp, out)
    print(json.dumps({"pipeline": r["pipeline"], "metrics": r["metrics"]},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
