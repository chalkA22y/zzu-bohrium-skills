# Baseline vs Skill (same case, same auditor)

Input: `examples/case_demo`

| metric | baseline | skill | delta (skill-baseline) | reduction % |
|-|-|-|-|-|
| duplicate reference records | 2 | 0 | -2 | 100.0 |
| dangling numeric citations | 0 | 0 | 0 | None |
| unresolved placeholders | 0 | 0 | 0 | None |
| raw placeholder markers left | 1 | 0 | -1 | 100.0 |
| claim sentences without a citation | 1 | 0 | -1 | 100.0 |
| entries missing required fields | 1 | 1 | 0 | 0.0 |
| unresolved cross-references | 2 | 0 | -2 | 100.0 |
| manual-fix estimate | 7 | 1 | -6 | 85.7 |

numbering_continuous: baseline=False, skill=True
citation_marker_style_consistent: baseline=True, skill=True
cross_reference_occurrences: baseline=6, skill=6

manual_fix_estimate: baseline=7, skill=1, reduction=85.7%

Lower is better. Formula for manual_fix_estimate is defined in scripts/audit.py:
duplicates + dangling + unresolved placeholders + raw placeholders left + unresolved author-year + claims without citation + entries with missing fields + unrendered cross-references + inconsistent citation-marker style.

The baseline is this package's naive control, NOT the official base agent.
