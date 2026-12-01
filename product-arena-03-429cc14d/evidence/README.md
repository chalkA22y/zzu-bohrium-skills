# Evidence provenance

Every file here was produced by running the scripts in this package from
the package root (Python 3.10.6, Linux). No numbers were typed in by hand before the
run; RESULTS.md quotes these files.

| file | produced by |
|-|-|
| `run_demo.txt`, `run_demo/result.json`, `run_demo/manuscript.edited.md`, `run_demo/references.formatted.md`, `run_demo/references.enw.txt` | `python3 src/reproduce.py --input examples/case_demo --output evidence/run_demo` |
| `eval_demo/comparison.md`, `eval_demo/comparison.json` | `python3 scripts/run_eval.py --input examples/case_demo --output evidence/eval_demo` |
| `run_demo_online/result.json`, `run_demo_online/online_doi.json` | `python3 src/reproduce.py --input examples/case_demo --output evidence/run_demo_online --online` |
| `selftest.txt` | `python3 scripts/selftest.py` |
| `check_package.txt` | `python3 scripts/check_package.py --run` |
| `fresh_copy_test.txt` | clean-copy test described in DONE.md |

Notes:
- `run_demo/result.json` now also contains `cross_references` (5 definitions /
  6 references / 6 resolved / 0 unresolved, converged in 2 passes) and
  `marker_style`; `coverage` itemizes the six actions.
- `selftest.txt` covers 27 generated cases including `latex_xref` (multi-pass
  convergence incl. appendix), `broken_xref` (flagged, not converged),
  `mixed_marker_style` (inconsistent style detected), `endnote_apa`, `cnki_gb`,
  `footnote_style`, `ambiguous_author_year`, `renumber_reorder` (reorder/delete
  renumbering), `database_variant` (DOI URL/case/field differences),
  `manuscript_ref_order` (manuscript-list vs bibliography order),
  `large_manuscript` (40 refs/citations), `caption_citation` (caption `[n]`
  renumbered), `body_starts_with_marker` (body `[n]` at line start not dropped),
  `ref_heading_variant` (`参考文献（References）` recognized),
  `appendix_after_refs` (trailing appendix preserved), `named_style_ieee`
  (unsupported style echoes token), `corrupt_case_json`, `scanned_pdf` and
  `numbering_conflict`; `xref_checks`, `reliability_checks`, `format_checks`,
  `renumber_checks`, `scale_checks` and `style_checks` are all true.
- `run_demo_online/online_doi.json` is written by the same `--online` run and now
  includes `record_year`, `crossref_year` and `year_match` per resolved DOI.
- `run_demo/result.json` also records field completion
  (`deduplication.merged_groups[].filled_fields`, `key_fields_lost`) and a
  bibliography snapshot (`evidence.bibliography_sha256`).
- The online run depends on Crossref and is not deterministic; its `not_found`
  entries are reported verbatim. The offline default is deterministic.
- The baseline in `eval_demo/` is this package's naive control, **not** the
  platform's official base agent.
- The demo case is synthetic. No hidden evaluation case or official score is
  represented here.
