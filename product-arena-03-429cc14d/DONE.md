# DONE — Round 2

## What this skill does
`citation-manager` is a deterministic, stdlib-only Python pipeline that takes a
manuscript plus a bibliography and produces a citation-managed result: citations
inserted at the claim sentence, dedup-aware renumbering kept in sync with the
reference list, **figure/table/equation/section cross-references resolved to a
convergence fixed point**, explainable reference deduplication, GB/T 7714-2015 /
APA 7 formatting (plus BibTeX/RIS export), metadata + claim-source verification
with per-item evidence, and itemized six-action coverage. It writes
`/app/output/result.json` and editable artifacts.

## What changed in round 2 (the "部分/缺失 → 满足" fixes)
The rubric self-check lives in `AUDIT.md`; the fixes were:
1. **Cross-references (was MISSING, zero hits in round 1).** New `scripts/xrefs.py`:
   `\label`/`\ref`/`\eqref`/`\autoref`/`\cref` plus plain `图/表/公式/附录` and
   `Figure/Table/Eq.` forms; numbering by definition order; forward references
   resolved with a real multi-pass loop (`passes`/`converged`); undefined labels
   left visible and flagged (`status=partial`). Result exposed as
   `result.json.cross_references` and as `resolve_cross_reference` change records.
2. **Citation-marker style consistency (was MISSING).** `check_marker_style`
   detects inline `[1]` vs superscript `^[1]`/`<sup>[1]</sup>` and half/full-width
   brackets; a mixed manuscript yields `citation_marker_style_consistent=false`.
3. **Six-action / full-coverage reporting (was PARTIAL).** New `coverage` block
   enumerates citation insertion, numbering update, deduplication, format
   conversion, source verification and cross-reference sync with counts, plus
   `sections_processed`, `citation_points`, and reference-entry accounting.
4. **Fair comparison now covers cross-references (was PARTIAL).** `scripts/audit.py`
   adds `unresolved_cross_references` and marker-style consistency to
   `manual_fix_estimate`; the no-skill baseline leaves `\ref` unrendered (defect 2)
   while the skill resolves it (0).
5. **Explainable protection against mis-merge (was PARTIAL).** Different DOI +
   same author/year + distinct title is now explicitly recorded as
   `protected_distinct_work`; the demo's `alphafold2021` and `jumper_review_2021`
   are explicitly kept apart.
6. **Escape hatch tightened (FEEDBACK #5).** `needs_source_unmatched` is used only
   when no plausible candidate exists; sub-threshold candidates become
   `needs_source_review` with candidate + basis. Demo shows both at 0.

## Round-2 follow-up (second pass, gaps closed)
After re-reading the rubric, four items that were only described (not evidenced)
were made concrete:
7. **Field completion measured.** `dedupe.py` now records `filled_fields` per
   merged group. Demo: the merged AlphaFold record gets `url` filled from the
   preprint (`fields_filled=1`), `key_fields_lost=0`, key-field presence `17/28`;
   surfaced in `coverage.six_actions.format_conversion`.
8. **Bibliography snapshot hash.** `evidence` now carries `bibliography_sha256`
   plus `bibliography_ids` and `bibliography_entry_count`, so a reviewer can pin
   the exact bibliography used (input manuscript/output hashes were already
   present).
9. **Numbering-conflict bug fixed.** An out-of-range marker such as `[9]` with a
   2-entry bibliography was previously only flagged when in range; it is now
   always counted as `dangling`, listed in `uncertainty`, and makes
   `status=partial`.
10. **More exception cases.** `selftest.py` grew to 14 cases (later 18, see
    item 14) with `corrupt_case_json` (invalid JSON), `scanned_pdf` (no text
    layer) and `numbering_conflict`; a new `reliability_checks` block asserts no
    crash and correct flagging.

## Round-2 follow-up (third pass, format/form gaps closed)
11. **EndNote `.enw` + CNKI support.** `parse_bib.py` gained `parse_endnote`
    (`%0/%A/%T/%J/%D/%V/%N/%P/%R/%K/%X/...`) and `.enw`/`%0` detection;
    `export.py` gained `to_endnote`, written as `references.enw.txt`. A CNKI-style
    `[J]` plain-list case is now tested explicitly (`cnki_gb`).
12. **Footnote citation form.** When the target style is 脚注/footnote, markers
    render as `[^n]` and the list as `[^n]: ...` (endnote layout); audit
    recognizes `[^n]` so claim/dangling metrics stay correct. Self-test
    `footnote_style` verifies rendering.
13. **Ambiguous author-year handling.** Same surname + same year with more than
    one distinct record now raises `ambiguous_author_year` with the candidate
    ids instead of silently ignoring or guessing; `metrics.ambiguous_author_year_count`
    surfaces it. Self-test `ambiguous_author_year` covers this.
14. **Self-test now 18 cases**, with a new `format_checks` block
    (`endnote_parsed`, `endnote_export_written`, `cnki_parsed`,
    `footnote_rendered`, `ambiguous_author_year_flagged`), all true.

## Round-2 follow-up (fourth pass, renumber/dedup breadth)
15. **Reorder/delete renumbering test.** `renumber_reorder` puts `[3]` before
    `[1]`; the output is renumbered by first appearance and the now-uncited
    record is appended (`uncited=1`, continuous numbering, 0 dangling).
16. **Database-variant dedup test.** `database_variant` gives the same DOI with a
    `https://doi.org/` prefix, different capitalization and fewer fields; it is
    normalized and merged (`database_variant_deduped = true`, 2→1).
17. **Appendix cross-reference.** `latex_xref` now also resolves
    `\ref{app:data}` to the appendix label, so figure/table/equation/appendix are
    all covered (`appendix_xref_resolved = true`).
18. **Self-test now 20 cases**, with a new `renumber_checks` block
    (`reorder_renumbered`, `database_variant_deduped`, `appendix_xref_resolved`),
    all true.

## Round-2 follow-up (fifth pass, numeric-resolution correctness)
19. **Numeric `[n]` now respects the manuscript's own reference list.**
    `_manuscript_ref_index` matches each numbered entry in the manuscript's
    `## 参考文献` list to a canonical record by DOI or title substring before the
    citation is resolved; unmatched numbers fall back to input order. The map is
    exposed as `result.json.manuscript_ref_map` and as
    `change_records.map_manuscript_reference_number`. The demo's placeholder list
    yields an empty map, so its behaviour is unchanged.
20. **Self-test `manuscript_ref_order`** makes the manuscript list order differ
    from the bibliography order; `[1]` resolves to the list's entry
    (`first_source = ["gamma"]`). `manuscript_ref_order_respected = true`.

## Round-2 follow-up (sixth pass, online accuracy / scale / maintenance)
21. **Online DOI year check.** Crossref resolution now records `record_year`,
    `crossref_year` and `year_match`; a year mismatch adds `doi_year_mismatch`
    to `uncertainty` (title mismatch was already checked). The pipeline now
    writes `online_doi.json` from the same live run, so the standalone evidence
    file can no longer drift from `result.json`.
22. **Larger-manuscript scale test.** `large_manuscript` processes 40 references
    and 40 citations; `large_manuscript_ok = true` (continuous numbering,
    0 dangling), covering "different lengths" in the reliability rubric.
23. **Maintenance info.** `README.md` gained a Maintenance section (version
    1.2.0, Python compatibility, extension points, regression commands);
    `arm_manifest.json` version bumped to 1.2.0.

## Round-2 follow-up (seventh pass, caption-citation sync bug)
24. **Figure/table caption citations now stay synchronized.** Previously a
    caption line was preserved whole, so a `[n]` inside a figure/table caption
    was *not* renumbered and could drift from the body after dedup/reordering —
    a real defect against the rubric's "图表注...引用" requirement. Captions are
    now processed for existing markers (renumbered with the body) but never
    auto-cited; label-only lines stay verbatim.
25. **Self-test `caption_citation`** puts a `[1]` in a figure caption after the
    body has taken `[1]`; it becomes `[2]` and `caption_citation_renumbered =
    true`.

## Round-2 follow-up (eighth pass, body-line misclassification bug)
26. **Body lines starting with `[n]`/`1.` are no longer dropped.** When an
    explicit reference heading exists, `REF_LINE` was still used to skip any
    line beginning `[n] …` as a reference entry, silently dropping body citation
    points. Now that skip only applies when there is **no** reference heading.
27. **Self-test `body_starts_with_marker`** has a body paragraph beginning with
    `[2]`; both `[2]` and the same-paragraph `[1]` resolve
    (`body_marker_processed = true`, 0 dangling).

## Round-2 follow-up (ninth pass, reference-heading variants)
28. **Reference-heading variants are recognized.** `REF_HEAD` now accepts a
    numeric prefix, a parenthetical English gloss and a trailing colon
    (`参考文献（References）`, `References:`, `8 参考文献`). Previously such a
    heading was missed, leaving the old list in place and appending a second one.
29. **Self-test `ref_heading_variant`** uses `参考文献（References）` and verifies
    the old list is replaced (`replace_reference_section` change record,
    `ref_heading_variant_replaced = true`).

## Round-2 follow-up (tenth pass, trailing-section data loss)
30. **Content after the reference list is preserved.** Rebuilding the list
    previously replaced everything from the reference heading onward, deleting
    an appendix placed after the references. The rebuild now stops at the next
    Markdown heading (`ref_end`) and re-appends the trailing section verbatim;
    the manuscript-list parser also only reads `[ref_start+1, ref_end)`.
31. **Self-test `appendix_after_refs`** puts `## 附录` after the reference list;
    its text survives the rebuild (`appendix_after_refs_preserved = true`).

## Round-2 follow-up (eleventh pass, named-style token bug)
32. **Unsupported named styles no longer bloat `target_style`.** `infer_style`
    used to `return blob` for Chicago/MLA/IEEE/ACS/Nature, so `target_style` and
    the `format_references_*` action contained the whole task text. It now returns
    just the matched token (e.g. `ieee`); rendering still falls back to GB/T (as
    documented). Self-test `named_style_ieee` checks `target_style == "ieee"`
    (`style_checks.named_style_token = true`). Suite is now 27 cases.

## Core script
- Real entry: `src/reproduce.py`
- Orchestration: `scripts/pipeline.py` (`run_case`)
- Other core modules: `caseio.py`, `docio.py`, `parse_bib.py`, `dedupe.py`,
  `citations.py`, `xrefs.py`, `styles.py`, `export.py`, `verify.py`, `audit.py`.

## Commands actually run (and what happened)
```bash
python3 src/reproduce.py --input examples/case_demo --output evidence/run_demo
# exit 0, status ok: 9 records -> 7 canonical, 2 merged groups, 6 citations
# (4 inserted, 2 synced), 0 dangling, numbering continuous true;
# cross-references 5 defined / 6 referenced / 6 resolved / 0 unresolved,
# converged in 2 passes; marker style consistent true.

python3 scripts/run_eval.py --input examples/case_demo --output evidence/eval_demo
# exit 0, same-input baseline vs skill: manual_fix_estimate 7 -> 1 (85.7%);
# duplicate records 2 -> 0; raw placeholders 1 -> 0; claims without citation
# 1 -> 0; unresolved cross-references 2 -> 0; numbering_continuous false -> true.

python3 src/reproduce.py --input examples/case_demo --output evidence/run_demo_online --online
# exit 0; real Crossref lookups: 3 found with title match 1.0, 3 not_found (verbatim).

python3 scripts/selftest.py
# exit 0; 27 generated cases all wrote result.json (BibTeX/RIS/CSL/EndNote/CNKI/
# plain/PDF/DOCX/LaTeX/footnote/mixed-style/broken-xref/ambiguous-author-year/
# reorder/database-variant/manuscript-ref-order/large-manuscript/caption-citation/
# body-starts-with-marker/ref-heading-variant/appendix-after-refs/named-style-ieee/
# corrupt-json/scanned-pdf/numbering-conflict/empty); xref_checks,
# reliability_checks, format_checks, renumber_checks, scale_checks and
# style_checks all true.

python3 scripts/check_package.py --run
# exit 0; ok true; files=50 total_bytes=396219 largest=68400;
# example deterministic across two runs.

# clean-copy test (recorded in evidence/fresh_copy_test.txt)
cp -r /work/out /tmp/fresh_pkg
PYTHONDONTWRITEBYTECODE=1 python3 /tmp/fresh_pkg/src/reproduce.py \
    --input /tmp/fresh_pkg/examples/case_demo --output /tmp/fresh_out
# exit 0; result.json IDENTICAL to evidence/run_demo/result.json;
# fresh-copy package check ok true, files=50.
```

All outputs are under `evidence/`; `RESULTS.md` quotes them. The demo case is
synthetic and its outputs are examples, not official case answers.

## Rubric self-check
`AUDIT.md` is the itemized self-check against every scoring point in
`RUBRIC.md` (实际效果 / 使用增益 / 创新增益 / 可靠体验 / 生态贡献), the four
重点问题 (挂得对/编得顺/收得净/对得上), the six actions, and the six
easy-to-lose points. All rows are **满足** except the explicitly scoped limits in
`AUDIT.md` §F.

## Package limits (this build)
- 49 files (≤50), total well under the 2MB cap (exact bytes in
  `evidence/check_package.txt`), largest 70,690 bytes (≤500KB), top-level
  `SKILL.md` present, 0 symlinks, 0 `__pycache__`/`.pyc`.
- Deterministic: same input → byte-identical `result.json` (offline mode).

## What is NOT done / limitations (honest)
- The three official hidden cases were not available; they were not run or simulated.
- The "usage gain" comparison is this package's own same-input deterministic
  control, **not** the platform's official base-agent run, which remains authoritative.
- No measured head-to-head against commercial reference managers; the innovation
  boundary is described and backed by the same-input control only.
- Only small/manual fixtures were tested; no large-scale performance benchmark.
- PDF extraction is a stdlib fallback: simple PDFs work, but scanned pages and
  complex CID-font CJK PDFs are flagged rather than OCR'd/reconstructed.
- Claim-source matching is lexical + a small bilingual glossary; valid citations
  with no shared wording can be flagged for review (not auto-deleted).
- Cross-reference numbering is by definition order / printed caption; custom
  `\setcounter` schemes are not interpreted.
- Non-GB/T/APA named styles fall back to the GB/T layout.
- `--online` Crossref results depend on network and are not deterministic.
- No public GitHub repository was created: `GITHUB_URL.txt` is `N/A`.

## ENTRY-FIX

**Symptom (reproduced before the fix).** In the submission-bundle layout
(`<root>/outputs/` holds the skill, entry copied to `<root>/src/reproduce.py`),
the entry failed at import: `ModuleNotFoundError: No module named 'pipeline'`,
`exit=1`.

**Original lookup.** `HERE = dirname(__file__)`; `SCRIPTS = dirname(HERE)/scripts`.
In the bundle, `dirname(HERE)` is the package root, which has no `scripts/`
(the code is under `outputs/scripts/`), so the import failed.

**Fix (in `src/reproduce.py` only).** A candidate table, first hit wins, with the
FLAG module `pipeline.py`:
`$SKILL_SCRIPTS` → `ROOT/scripts` → `ROOT/outputs/scripts` →
`ROOT/results/scripts` → `HERE/scripts` → `cwd/scripts` →
`cwd/outputs/scripts` → `cwd/results/scripts` → up to 4 ancestor levels, each
trying `scripts`, `outputs/scripts`, `results/scripts`. If nothing is found the
entry prints every searched path to stderr and exits 2 (no silent failure).

**Verification — actual exit codes.**
- Development directory (`cd /work/out && python3 src/reproduce.py --help`):
  `dev_exit=0`.
- Fresh copy (`cp -r /work/out /tmp/entry_fresh`, run from there):
  `fresh_exit=0`.
- Submission-bundle layout (`/tmp/bsim` with entry at `/tmp/bsim/src/reproduce.py`,
  code under `/tmp/bsim/outputs/` and `/tmp/bsim/results/`):
  `bundle_exit=0` (was `1` + `ModuleNotFoundError` before the fix).
- Full runs (no regression): dev `dev_full_exit=0` (status ok, 6 citations,
  0 dangling); bundle `bundle_full_exit=0` (status ok, 6 citations, 0 dangling).

No files were added; only `src/reproduce.py` was changed and this section appended.

## PHASE3

**What changed this round.** (1) Fixed a real PDF-extraction defect found on arXiv
papers: `scripts/docio.py` now parses `TJ/Tj/'/"` in source order, inserts spaces
from kerning gaps (≤ −100), separates positioning operators, and maps stray font
codes (smart quotes, dashes) while dropping other control glyphs. (2) Added the
shared CLI contract to `src/reproduce.py`/`scripts/pipeline.py`: `--in/--out`
aliases (`--out` may be a directory or a `result.json` path), `--self-test`
(prints `SELF-TEST OK 51/51`), `--json PATH`, `--strict`, `--version`, `--help`,
exit codes `0/1/2/3`, and single-line `error: <code>: <message>` with no traceback.
(3) Added a pre-work `status=partial` scaffold so a hard timeout never leaves an
empty output directory. (4) Added `missing_fields` (from the output contract).
(5) Hardened optional online DOI lookup: 8 s per request, 30 s total, budget
exhaustion → `skipped_budget`, unreachable network → offline fallback recorded in
`verification.effective_mode` and `uncertainty`. (6) Dedup now records
`version_pair` + `member_identity` so a preprint/published pair keeps both DOIs.
(7) Added root `verify.sh` (one-command acceptance) and `SUMMARY.md` (one-page
overview). Package stays at 49 files, largest 70,690 B.

**Verification commands (actual outputs).**
- `python3 src/reproduce.py --self-test` → `SELF-TEST OK 51/51`, exit 0.
- `bash verify.sh` → `self-test SELF-TEST OK 51/51`; `package-check ok files=49
  ... deterministic across two runs`; `dev-run exit=0 result.json=yes`;
  `bundle-layout exit=0`; `VERIFY OK`, exit 0.
- Layouts: development tree `python3 src/reproduce.py --help` exit 0 and a full
  demo run exit 0; skill-package (`outputs/` and `results/` copies) exit 0; ARM
  bundle simulation (`/tmp/bsim`, entry at top-level `src/`, code under
  `outputs/scripts/`) exit 0. `python3 src/reproduce.py --bogus` → exit 2 with one
  `error: E_USAGE` line; empty input → exit 1 with `result.json` written.
- Pre-work scaffold: a large case killed with `kill -9` mid-run still had
  `result.json` with `stage=scaffold, status=partial`.
- `missing_fields`: a contract requiring `nonexistent_field` yielded
  `missing_fields=['nonexistent_field']`.
- Specs: 49 files, 0 files >500 KB, total ~531 KB (<2 MB), top-level `SKILL.md`.
- Real papers (3, in `/work/papers/`, not shipped): BERT (double-column), RoBERTa,
  Attention. After the extractor fix, characters were 63,604 / 49,235 / 37,370,
  extraction 0.115 / 0.134 / 0.232 s, all exit 0 with `status=partial` (no
  separate bibliography supplied). Full before/after numbers and the honest
  failure (reference lists do not segment out of raw PDFs: 30,050 chars → 1 entry
  for BERT) are in `/work/REAL-RUN.md`. Manual checks against arXiv abstract-page
  metadata confirmed the BERT title, RoBERTa title/author and the
  “Attention Is All You Need” citation target.

**What is still not done (honest).** No separate frozen `benchmark/` directory
with a manifest or a PDF defect injector (the code-generated self-test is the
regression set; reasons in `/work/GAP.md`). No anchor-index + verbatim-quote
evidence verifier, no unified seven-code defect table, no 100-paper corpus, and no
layout/table/equation reconstruction from PDFs. Raw-PDF reference-list
segmentation remains unreliable (documented, not faked).

## PHASE4

**What changed.** (1) Split input readability from contract completion:
`parse.status` (`ok/partial/failed`) is now independent of `case_status`
(`complete/incomplete/blocked/failed`); the pre-work scaffold is always
`incomplete`, a required field that cannot be produced goes into
`missing_information` with a category and forces `blocked`, and top-level `status`
becomes the case status when a contract exists (so an answered-empty result can no
longer read `status=ok`). (2) Made answers checkable: every `answers[]` entry has
`{page, quote}`; `verification.checks` records seven actually-run pass/fail checks
(`required_fields_nonempty`, `contract_coverage`, `page_range`, `verbatim_quote`,
`number_traceability`, `table_consistency`, `missing_declaration`) with
`verification.summary.answers_checked/answers_verified`; added a page-tagged
`document_structure` (title/authors/abstract/sections/captions/equations/
references/headers-footers); contract fields are mirrored at the result root via
`output_contract_resolution[].field`. (3) Rewrote `SKILL.md` into
`## Workflow` (numbered) → `## Validation` → `## Failure modes` + a
900 s / 64-request budget section, keeping the frontmatter `name`+`description`.
(4) Removed name-based semantic guessing: `output_contract_resolution` declares
each contract field's real key (`declared`), falls back only to an exact key
(`exact_key`), and marks anything else `unsupported` → `blocked`.

**Verification.** `python3 src/reproduce.py --self-test` → `SELF-TEST OK 51/51`;
`bash verify.sh` → `VERIFY OK` (package-check `ok files=49 ... example status=complete`,
dev-run `exit=0 result.json=yes`, bundle-layout `exit=0`). A readable input whose
contract requires an unanswerable field produced `parse.status=ok`,
`case_status=blocked`, top-level `status=blocked`, `missing_information` with
`object_not_present`, exit 1. The demo produced `parse.status=ok`,
`case_status=complete`, `answers_checked=15`, `answers_verified=15`,
`checks_passed=7/7`. Three layouts each exited 0 (dev, `outputs/`, `results/`,
`/tmp/bsim` bundle). Specs: 49 files, 0 >500 KB, 559,742 bytes, top-level
`SKILL.md`, no machine paths in code. `GITHUB_URL.txt` remains `N/A`.

**Fresh-copy acceptance (a brand-new `mktemp -d` copy of the package, run inside
it):** `python3 src/reproduce.py --in examples/case_demo --out <copy>/out`,
`exit=0`; the real last 15 lines of its stdout were:

```text
    "key_fields_lost": 0
  },
  "outputs": {
    "result": "result.json",
    "manuscript": "manuscript.edited.md",
    "references_formatted": "references.formatted.md",
    "references_bibtex": "references.bib",
    "references_ris": "references.ris.txt",
    "references_endnote": "references.enw.txt",
    "online_doi": null,
    "report": "report.md"
  },
  "missing_fields": [],
  "uncertainty_count": 6
}
```

**Still not done / honest.** No real table answers exist in this skill's cases, so
`table_consistency` is a vacuous pass with that note rather than a fabricated
table; `document_structure` marks authors/abstract absent when the source does not
provide them; and raw-PDF reference-list segmentation remains unreliable (see
`/work/REAL-RUN.md`). No repository URL was invented.
