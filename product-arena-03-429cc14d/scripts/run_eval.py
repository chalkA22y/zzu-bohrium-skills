"""Run the naive baseline and the skill on the SAME case and emit a comparison.

This makes the usage-gain section reproducible. The official comparison is still
the platform's base-agent vs skill-agent run; this script is our own control.
"""
import json
import os
import sys

from baseline import run_baseline
from pipeline import run_case

METRIC_KEYS = [
    ("duplicate_reference_records", "duplicate reference records", "lower"),
    ("dangling_numeric_citations", "dangling numeric citations", "lower"),
    ("unresolved_placeholders", "unresolved placeholders", "lower"),
    ("raw_placeholders_remaining", "raw placeholder markers left", "lower"),
    ("claims_without_citation", "claim sentences without a citation", "lower"),
    ("entries_with_missing_required_fields", "entries missing required fields", "lower"),
    ("unresolved_cross_references", "unresolved cross-references", "lower"),
    ("manual_fix_estimate", "manual-fix estimate", "lower"),
]


def compare(input_dir, out_root):
    base_dir = os.path.join(out_root, "baseline")
    skill_dir = os.path.join(out_root, "skill")
    base = run_baseline(input_dir, base_dir)
    skill = run_case(input_dir, skill_dir)
    bm, sm = base["metrics"], skill["audit"]
    rows = []
    for key, label, direction in METRIC_KEYS:
        b, s = bm.get(key), sm.get(key)
        delta = (s - b) if isinstance(b, (int, float)) and isinstance(s, (int, float)) else None
        pct = (round((b - s) / b * 100, 1) if direction == "lower" and isinstance(b, (int, float))
               and b not in (0, None) and isinstance(s, (int, float)) else None)
        rows.append({"metric": key, "label": label, "baseline": b, "skill": s,
                     "delta_skill_minus_baseline": delta,
                     "reduction_percent": pct if direction == "lower" else None})
    bcont, scont = bm.get("numbering_continuous"), sm.get("numbering_continuous")
    comparison = {
        "input_dir": input_dir,
        "note": ("Baseline is the package's deterministic naive control, not the official "
                 "base agent. Both pipelines read the same case and are scored by the same "
                 "scripts/audit.py. Lower is better for all listed defect metrics."),
        "rows": rows,
        "numbering_continuous": {"baseline": bcont, "skill": scont},
        "citation_marker_style_consistent": {
            "baseline": bm.get("citation_marker_style_consistent"),
            "skill": sm.get("citation_marker_style_consistent")},
        "cross_reference_occurrences": {
            "baseline": bm.get("cross_reference_occurrences"),
            "skill": sm.get("cross_reference_occurrences")},
        "baseline_manual_fix_estimate": bm.get("manual_fix_estimate"),
        "skill_manual_fix_estimate": sm.get("manual_fix_estimate"),
        "reduction_percent": (round((bm["manual_fix_estimate"] - sm["manual_fix_estimate"])
                                    / bm["manual_fix_estimate"] * 100, 1)
                              if bm.get("manual_fix_estimate") else None),
    }
    with open(os.path.join(out_root, "comparison.json"), "w", encoding="utf-8") as fh:
        json.dump(comparison, fh, ensure_ascii=False, indent=2)
    md = ["# Baseline vs Skill (same case, same auditor)", "",
          f"Input: `{input_dir}`", "",
          "| metric | baseline | skill | delta (skill-baseline) | reduction % |",
          "|-|-|-|-|-|"]
    for r in rows:
        md.append(f"| {r['label']} | {r['baseline']} | {r['skill']} | "
                  f"{r['delta_skill_minus_baseline']} | {r['reduction_percent']} |")
    md += ["", f"numbering_continuous: baseline={bcont}, skill={scont}",
           f"citation_marker_style_consistent: baseline="
           f"{bm.get('citation_marker_style_consistent')}, skill="
           f"{sm.get('citation_marker_style_consistent')}",
           f"cross_reference_occurrences: baseline="
           f"{bm.get('cross_reference_occurrences')}, skill="
           f"{sm.get('cross_reference_occurrences')}", "",
           f"manual_fix_estimate: baseline={bm.get('manual_fix_estimate')}, "
           f"skill={sm.get('manual_fix_estimate')}, "
           f"reduction={comparison['reduction_percent']}%", "",
           "Lower is better. Formula for manual_fix_estimate is defined in scripts/audit.py:",
           "duplicates + dangling + unresolved placeholders + raw placeholders left + "
           "unresolved author-year + claims without citation + entries with missing fields "
           "+ unrendered cross-references + inconsistent citation-marker style.",
           "", "The baseline is this package's naive control, NOT the official base agent."]
    with open(os.path.join(out_root, "comparison.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    return comparison


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    inp, out = "/input", "/app/output/eval"
    i = 0
    while i < len(argv):
        if argv[i] in ("--input", "-i") and i + 1 < len(argv):
            inp = argv[i + 1]; i += 2
        elif argv[i] in ("--output", "-o") and i + 1 < len(argv):
            out = argv[i + 1]; i += 2
        else:
            i += 1
    c = compare(inp, out)
    print(json.dumps(c, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
