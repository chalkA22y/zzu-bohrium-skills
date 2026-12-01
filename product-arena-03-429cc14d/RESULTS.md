# RESULTS — measured, reproducible evidence

All numbers below come from runs executed in this workspace and stored under
`evidence/`. They are not hidden-case scores and are not platform benchmark
results. Environment: Linux, `python3 --version` = Python 3.10.6, stdlib only.

## 1. Demo case (`examples/case_demo`)
Synthetic demonstration: a Chinese manuscript with a figure/table/equation
section (`\ref`/`\eqref` and 图1/表1/公式(1)), 9 bibliography records with a
published/preprint duplicate, a Chinese/English title pair, a distinct same-author
record, a deliberately malformed record, `[@key]` placeholders and a numeric
citation. Evidence: `evidence/run_demo/result.json`, `.log`,
`manuscript.edited.md`, `references.formatted.md`.

Run: `python3 src/reproduce.py --input examples/case_demo --output evidence/run_demo`
Status: `parse.status=ok`, `case_status=complete` (top-level `status=complete`).

| metric | value |
|-|-|
| input reference records | 9 |
| canonical records after dedup | 7 |
| merged groups | 2 (merged records: 2) |
| citations in output | 6 |
| citations inserted by skill | 4 |
| existing markers synchronized | 2 |
| dangling citations | 0 |
| numbering continuous | true |
| cross-reference definitions | 5 |
| cross-reference occurrences | 6 |
| cross-references resolved | 6 |
| cross-references unresolved | 0 |
| cross-reference passes / converged | 2 / true |
| citation-marker style consistent | true |
| fields filled during merge | 1 (kind: `url`, from the preprint into the merged record) |
| key fields present (DOI/volume/issue/pages) | 17 of 28 |
| key fields lost in dedup | 0 |
| claim→source pairs | 6 total: 5 matched, 0 weak, 1 unsupported-by-text-overlap (flagged) |
| reference metadata checks | 7 checked: 5 ok, 1 warning, 1 error (invalid DOI in the seeded record) |
| output manuscript length | 1630 chars |

Dedup groups (from `deduplication.merged_groups`):
- `alphafold2021` + `alphafold_preprint` via `different_doi_but_same_work_version`
  (title similarity 1.0, shared author; different DOIs).
- `vaswani2017` + `transformer_cn` via `chinese_english_title_pair`.

Protected non-merge (from `deduplication.decisions`): `alphafold2021` and
`jumper_review_2021` are both Jumper 2021 with different DOIs but distinct titles,
so the decision is `protected_distinct_work` with the reason recorded in
`evidence`; they are **not** merged.

Renumbering example (from `change_records`): the manuscript's numeric `[4]`
resolved to the 4th input record (`rosettafold2021`, because index 3 is the
preprint) and was renumbered to `[3]` after deduplication; the `[@he2016resnet]`
placeholder became `[4]`. In-text markers and the rebuilt 7-entry list are
consistent (`dangling_citation_count = 0`, `numbering_continuous = true`).

Cross-reference evidence (from `result.json.cross_references` and
`change_records`): `\ref{fig:pipeline}` → `figure:1` and `\eqref{eq:loss}` →
`equation:1` each produce a `resolve_cross_reference` change record; plain
`图1`/`表1`/`公式(1)` all resolve against their caption definitions. Resolution
converges in 2 passes (a label table is built on pass 1 and read on pass 2, like a
LaTeX `.aux` compile) with 0 unresolved.

Traceability snapshot in `result.json.evidence`: manuscript
`7bb04cce…f6c2` → output `82b255b4…156b`, reference list `0584a534…3e58`,
case.json `948d3f77…cefc`. The bibliography snapshot is `bibliography_sha256`
over the normalized 9-record list plus `bibliography_ids` and
`bibliography_entry_count` (see the file for the exact hash). This lets a
reviewer pin the exact bibliography used even if the source file changes.

## 2. Baseline vs skill on the same case (reproducible)
Command: `python3 scripts/run_eval.py --input examples/case_demo --output evidence/eval_demo`
Evidence: `evidence/eval_demo/comparison.md`, `comparison.json`.

**The baseline is this package's deterministic naive control** (no dedup, no
insertion, no renumbering, no cross-reference resolution; it only formats the
list). It is **not** the official base-agent run; the platform's own comparison
remains authoritative. Both outputs are scored by the same `scripts/audit.py`.

| metric (lower is better) | baseline | skill | delta | reduction |
|-|-|-|-|-|
| duplicate reference records | 2 | 0 | -2 | 100.0% |
| dangling numeric citations | 0 | 0 | 0 | — |
| unresolved placeholders | 0 | 0 | 0 | — |
| raw placeholder markers left | 1 | 0 | -1 | 100.0% |
| claim sentences without a citation | 1 | 0 | -1 | 100.0% |
| entries missing required fields | 1 | 1 | 0 | 0.0% |
| unresolved cross-references | 2 | 0 | -2 | 100.0% |
| **manual-fix estimate** | **7** | **1** | **-6** | **85.7%** |

`numbering_continuous`: baseline `false`, skill `true`.
`citation_marker_style_consistent`: baseline `true`, skill `true` (both inputs use
inline markers; the mixed-style detection is exercised in the self-test below).

`manual_fix_estimate` is defined in `scripts/audit.py` as duplicates + dangling +
unresolved placeholders + raw placeholders left + unresolved author-year + claims
without citation + entries with missing required fields + unrendered
cross-references + inconsistent marker style. It is an objective proxy for "how
many things a person must repair", not a wall-clock timing claim. Missing-field
count is unchanged because the skill correctly reports the seeded malformed record
instead of hiding it.

## 3. Optional online verification (real Crossref, may vary by network)
Command: `python3 src/reproduce.py --input examples/case_demo --output evidence/run_demo_online --online`
Evidence: `evidence/run_demo_online/online_doi.json`.

| record | DOI status | HTTP | title match | record year | Crossref year | year match |
|-|-|-|-|-|-|-|
| alphafold2021 | found | 200 | 1.0 | 2021 | 2021 | true |
| he2016resnet | found | 200 | 1.0 | 2016 | 2016 | true |
| rosettafold2021 | found | 200 | 1.0 | 2021 | 2021 | true |
| vaswani2017 | not_found | 404 | — | 2017 | — | — |
| fake_entry_2020 | not_found | 404 | — | 2020 | — | — |
| jumper_review_2021 | not_found | 404 | — | 2021 | — | — |

`not_found` is reported verbatim. It does **not** by itself prove fabrication
(the seeded ACM-style DOI is simply not in Crossref). The malformed record was
already flagged offline by DOI syntax and missing-author checks. For resolved
records the year is also compared (`year_match`); a differing year raises
`doi_year_mismatch` in `uncertainty` (none in this run: all three resolved
records match on both title and year). `online_doi.json` is now written by the
pipeline from the live run, so it cannot drift from `result.json`.

Note: Crossref rate-limits repeated lookups; if it returns HTTP 429 the record is
reported as `error` verbatim, not as found.

## 4. Robustness (reproducible self-test)
Command: `python3 scripts/selftest.py`; evidence: `evidence/selftest.txt`.
It generates its own fixtures in a temp directory (27 cases).

| case | status | result.json | citations | xref unresolved | xref passes / converged | marker style |
|-|-|-|-|-|-|-|
| bibtex_apa | ok | true | 2 | 0 | 1 / true | true |
| ris_gb | ok | true | 1 | 0 | 1 / true | true |
| endnote_apa (EndNote `%0/%A/%T`) | ok | true | 1 | 0 | 1 / true | true |
| cnki_gb (CNKI-style `[J]` list) | ok | true | 1 | 0 | 1 / true | true |
| pdf_manuscript | ok | true | 1 | 0 | 1 / true | true |
| docx_manuscript | ok | true | 1 | 0 | 1 / true | true |
| latex_xref (figure/table/equation/appendix) | ok | true | 1 | 0 | 2 / true | true |
| broken_xref | partial | true | 1 | 2 | 1 / false | true |
| mixed_marker_style | ok | true | 2 | 0 | 1 / true | false |
| footnote_style (脚注) | ok | true | 1 | 0 | 1 / true | true |
| ambiguous_author_year (same name+year) | ok | true | 1 | 0 | 1 / true | true |
| renumber_reorder (`[3]` then `[1]`, one deleted) | ok | true | 2 | 0 | 1 / true | true |
| database_variant (DOI URL + field diff) | ok | true | 1 | 0 | 1 / true | true |
| manuscript_ref_order (`[1]` points to list item 1, not bib item 1) | ok | true | 1 | 0 | 1 / true | true |
| large_manuscript (40 refs, 40 citations) | ok | true | 40 | 0 | 1 / true | true |
| caption_citation (`[1]` in a figure caption renumbered) | ok | true | 2 | 0 | 1 / true | true |
| body_starts_with_marker (body line begins with `[2]`) | ok | true | 2 | 0 | 1 / true | true |
| ref_heading_variant (`参考文献（References）`) | ok | true | 1 | 0 | 1 / true | true |
| appendix_after_refs (appendix tail preserved) | ok | true | 1 | 0 | 1 / true | true |
| named_style_ieee (unsupported style echoes token) | ok | true | 1 | 0 | 1 / true | true |
| numbering_conflict (`[9]` out of range) | partial | true | 0 | 0 | 1 / true | true |
| corrupt_case_json (invalid JSON) | partial | true | 0 | 0 | 1 / true | true |
| scanned_pdf (no text layer) | partial | true | 0 | 0 | — | — |
| refs_only (no manuscript) | partial | true | 0 | 0 | — | — |
| manuscript_only (no bibliography) | partial | true | 0 | 0 | 1 / true | true |
| malformed_bibtex | partial | true | 0 | 0 | 1 / true | true |
| empty_dir | failed | true | 0 | 0 | — | — |

PDF/DOCX extractor checks: `pdf.text_ok = true`, `docx.text_ok = true`.
`all_result_json_written = true` for all twenty-seven, i.e. no crash and an honest
status even for the empty input, invalid JSON, a scanned PDF and a numbering
conflict. `numbering_conflict` shows `dangling = 1` (the out-of-range `[9]` is
flagged, not silently kept); `ambiguous_author_year` records
`ambiguous_author_year_count = 1` because two different works share name+year;
`renumber_reorder` shows `[3]` then `[1]` renumbered by first appearance with the
now-uncited record appended (`uncited = 1`, `numbering_continuous = true`);
`database_variant` merges 2 records to 1 when the same DOI arrives as a URL
prefix with different capitalization and fewer fields; `manuscript_ref_order`
has a manuscript reference list whose order differs from the bibliography, and
`[1]` correctly resolves to the list's entry (Gamma), not the bibliography's
first record (`first_source = ["gamma"]`); `large_manuscript` processes 40
references and 40 citations with continuous numbering and 0 dangling;
`caption_citation` shows a citation inside a figure caption renumbered together
with the body (`[1]` in the caption becomes `[2]` after the body takes `[1]`),
while no new citation is inserted into the caption; `body_starts_with_marker`
confirms a body paragraph that begins with `[2]` is still processed (both
citations resolved, not dropped as a reference-list line); `ref_heading_variant`
shows a `参考文献（References）` heading is recognized, so the old list is replaced
(`replace_reference_section` change record) rather than duplicated;
`appendix_after_refs` has an appendix section after the reference list and its
text survives the rebuild (`appendix_after_refs_preserved = true`), so rebuilding
the list no longer truncates trailing sections; `named_style_ieee` requests an
unsupported named style and the result echoes the token `ieee` (rendered with the
GB/T layout) instead of dumping the whole task string into `target_style`.

Cross-reference assertions in the same log (`xref_checks`):
`latex_resolved_all = true`, `latex_converged = true`, `latex_multipass = true`,
`broken_flagged = true`, `broken_not_converged = true`,
`mixed_style_flagged = true`.
Reliability assertions (`reliability_checks`): `corrupt_json_no_crash = true`,
`scanned_pdf_no_crash = true`, `numbering_conflict_flagged = true`.
Format assertions (`format_checks`): `endnote_parsed = true`,
`endnote_export_written = true`, `cnki_parsed = true`,
`footnote_rendered = true`, `ambiguous_author_year_flagged = true`.
Renumber/dedup assertions (`renumber_checks`): `reorder_renumbered = true`,
`database_variant_deduped = true`, `appendix_xref_resolved = true`,
`manuscript_ref_order_respected = true`, `caption_citation_renumbered = true`,
`body_marker_processed = true`, `ref_heading_variant_replaced = true`,
`appendix_after_refs_preserved = true`.
Scale assertion (`scale_checks`): `large_manuscript_ok = true`.
Style assertion (`style_checks`): `named_style_token = true`.

## 5. Cross-reference and innovation evidence (what a plain pass cannot easily do)
- **Linked renumbering**: numeric `[4]` → `[3]` while the same manuscript's
  placeholder → `[4]`, with the list rebuilt in first-citation order;
  `numbering_continuous = true` and `dangling = 0` in
  `evidence/run_demo/result.json`.
- **Manuscript-list-aware numeric resolution**: when the manuscript carries its
  own `[n]` reference list, `[n]` is matched to that list (DOI/title) before
  renumbering, not blindly to bibliography input order
  (`manuscript_ref_map`, self-test `manuscript_ref_order`).
- **Figure/table caption citations stay synchronized**: existing `[n]` markers
  inside a caption are renumbered with the body, while new citations are never
  inserted into a caption (self-test `caption_citation`).
- **Cross-reference fixed point**: `\ref`/`\eqref` resolved to numbers and the
  loop reports `passes = 2`, `converged = true`; a missing label stays visible
  and is flagged (`broken_xref` self-test).
- **Marker-style consistency**: mixed inline `[1]` + superscript `^[2]` is
  detected (`mixed_marker_style`, `citation_marker_style_consistent = false`)
  while a uniform manuscript stays `true`.
- **Explainable dedup with protection**: the two merged groups carry criteria and
  pairwise evidence; the same-author different-work pair is explicitly kept
  separate (`protected_distinct_work`).
- **Field completion is measured, not assumed**: the merged AlphaFold record
  records `fields_filled = {url: [alphafold_preprint]}` (1 field filled),
  `key_fields_lost = 0`, and key-field presence `17/28` in
  `deduplication` / `coverage.six_actions.format_conversion`.
- **Bibliography snapshot for traceability**: `evidence.bibliography_sha256`
  (plus `bibliography_ids`, `bibliography_entry_count`) pins the exact normalized
  bibliography, alongside input/output manuscript hashes.
- **Claim-level source matching with basis**: e.g. the AlphaFold2/CASP14 sentence
  matched with `keyword_hits = ["AlphaFold2","CASP14"]` and shared terms
  `alphafold2, casp14, …`; stored per citation, not just a label.
- **Cross-language matching**: a small bilingual glossary lets a Chinese claim
  match an English title (`ris_gb` test goes from no match to 1 citation).
- **Format round-trip breadth**: parses BibTeX, RIS, CSL-JSON, EndNote `.enw`
  (`%0/%A/%T/...`), CNKI-style `[J]` lists and generic text; exports BibTeX,
  RIS and EndNote `.enw` (`references.enw.txt`). Self-test `endnote_apa`/`cnki_gb`
  prove parsing; `endnote_export_written = true` proves the export.
- **Three citation forms**: numeric `[n]`, author-year `(Smith, 2020)`, and
  footnote `[^n]` with a `[^n]:` note list (`footnote_style` self-test, rendered
  in `manuscript.edited.md`). Ambiguous author-year (same name+year, different
  works) is flagged `ambiguous_author_year` instead of guessed.
- **PDF/DOCX ingestion** via stdlib (`docio.py`), verified above, with explicit
  warnings for scans/CID fonts.

## 6. What has NOT been measured (honest gaps)
- The three official hidden cases were not available and were not simulated.
- No official base-agent vs skill-agent run was performed here; section 2 is our
  own deterministic control only.
- No large-scale performance benchmark (only the demo and small fixtures).
- No OCR for scanned PDFs; complex CID-font CJK PDFs may extract little text and
  are flagged rather than reconstructed.
- Online DOI results depend on Crossref and will vary; the default offline mode
  does not resolve DOIs and says so in `uncertainty`.
- Non-GB/T/APA named styles fall back to the GB/T layout.
- Cross-reference numbering is by definition order / printed caption; custom
  `\setcounter` schemes are not interpreted.
- Footnote style renders `[^n]` markers plus a `[^n]:` note list at the end of
  the document (endnote layout); true per-page footnote typography is not laid out.
- EndNote support covers the tagged `.enw` text format, not the binary `.enl`
  library file.

## 7. Reproduce
```bash
python3 src/reproduce.py --input examples/case_demo --output /tmp/demo
python3 scripts/run_eval.py --input examples/case_demo --output /tmp/eval
python3 scripts/selftest.py
python3 scripts/check_package.py --run
```
