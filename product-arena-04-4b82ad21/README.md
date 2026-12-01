**Public repository:** <https://github.com/chalkA22y/zzu-bohrium-skills/tree/main/product-arena-04-4b82ad21>

# intro-related-work

A deterministic, offline Skill for writing an **Introduction and Related Work**
that keeps every fact and citation traceable. It is built for the Harbor /
Bohrium writing challenge, but the pipeline is reusable for any paper draft that
ships source materials plus reference metadata.

## Why this exists

A general chat model can produce fluent prose, but it often:

- lists papers one by one instead of grouping and comparing them;
- states a “research gap” that is not derived from the cited work;
- writes contributions that do not match the paper's figures or results;
- adds citations that are not in the supplied library;
- leaves no way to check which sentence came from which source.

This skill replaces that with a deterministic pipeline: parse → bind → group →
derive gap → align contributions → assemble → self-check. Every output sentence
has a provenance row, and unsupported items are flagged instead of invented.

## Capability boundary (not a benchmark)

| Capability | Generic chat model | Reference manager | This skill |
|---|---|---|---|
| Claim→citation binding, per sentence | not guaranteed | no | explicit + lexical, recorded in `provenance` |
| Route grouping with recorded basis | ad hoc | no | `groups[*].basis` + comparison table |
| Gap derived from cited limitations | often asserted | no | `gap_derivation[*].evidence_refs` or flagged |
| Contribution ↔ figure/table/result/method | often mismatched | no | `contribution_alignment[*].evidence_details` |
| Offline, deterministic, reproducible | no | partial | 0 model requests, fresh-copy hash verified |
| Metadata sanity checks | no | some | `reference_quality` (DOI/duplicate/year) |

The columns describe typical behaviour, not measured scores; the only measured
numbers in this package are in `RESULTS.md` and `evidence/`.

## Quick start

Requires Python 3.10+ and **only the standard library**. No pip install, no
network, no GPU. The pipeline itself makes **0 model requests**.

```bash
# 1) actually run the pipeline (this is the skill; describing it is not)
python3 src/reproduce.py \
  --case examples/example_case/case.json \
  --task examples/example_case/task.md \
  --out /tmp/skill_out

# 2) read the deterministic draft and the structured result
cat /tmp/skill_out/draft.md
python3 -m json.tool /tmp/skill_out/result.json | head -40
```

Platform mode uses the defaults (works from any cwd because the script resolves
its own root):

```bash
python3 /skills/weekly-skill/src/reproduce.py   # /input/case.json -> /app/output/result.json
```

Re-run the self-tests and the one-command check:

```bash
python3 src/reproduce.py --self-test   # SELF-TEST OK 21/21
bash verify.sh                         # self-test + example + package limits
```

`parse.status` (`ok`/`partial`/`failed`) answers whether the input was readable;
`case_status` (`complete`/`incomplete`/`blocked`/`failed`) answers whether every
required contract answer is present and evidence-verified. Handled inputs exit
`0`; missing files, empty text, scanned PDFs and unknown formats are reported in
the result instead of crashing. Review the draft with `references/checklist.md`.

## Repository layout

```text
SKILL.md                  entry description for the agent platform
src/reproduce.py          real CLI entry point
scripts/
  schema.py               schema-tolerant case loading; PDF/DOCX/text reading
  textutil.py             tokenisation, sentence split, similarity
  analysis.py             facts, citation binding, grouping, gaps, contributions
  drafting.py             manuscript + provenance + LaTeX
  pipeline.py             orchestration and result.json contract
  metrics.py              reproducible structural metrics
  validate.py             self-check rules
  baseline.py             naive no-skill proxy (not an LLM)
  compare.py              skill vs baseline structural comparison
references/               method, schema, styles, failure modes, metrics, checklist, benchmark, grouping template
SUMMARY.md                one-page overview for reviewers
verify.sh                 one-command self-test + example + package checks
examples/                 synthetic runnable example + empty-input edge case
evidence/                 real run logs and results from this package
RESULTS.md                measured results and comparison
AUDIT.md                  rubric-by-rubric self-audit with evidence pointers
arm_manifest.json         machine-readable resource manifest
```

## What it produces

`result.json` with all contract fields, plus `draft.md` (editable manuscript),
`draft.tex` (LaTeX skeleton), `provenance.json`, `citation_coverage.json`,
`qa_report.json`, `comparison_matrix.md` (internal check, separate from the
submission-ready draft), and `run_manifest.json` (sizes + SHA-256). It also carries
`parse` (input readability), `case_status` (contract completion), `answers` (each
with `{page, quote}`), `document_structure`, `verification` (actual pass/fail
checks), `missing_information`, `output_contract_resolution`, `works`,
`citation_map`, `missing_fields`, `reference_quality`, `format_compliance` and
`authorial_synthesis`.

The manuscript has four connected sections: research background opening on a
concrete problem, related work grouped by method route with a route-level
synthesis and pairwise comparisons, research gap derived from cited limitations,
and contributions aligned to supplied evidence with quoted figure/table/result/method
snippets.

## Supported inputs

- Text: `.txt`, `.md`, `.tex`, `.csv`, `.json`, `.yaml`
- PDF with a text layer: uses `pdftotext` / `pypdf` / `pdfminer` when present,
  then a dependency-free FlateDecode/string parser
- DOCX (`word/document.xml`)
- BibTeX: `.bib` files or `bibtex` strings in `case.json`
- Materials listed in `case.json` or placed as sibling files
- Reference metadata: authors, year, title, venue, DOI, abstract, notes, tags,
  method/route, problem, data/evaluation, limitations
- Citation styles: IEEE/numeric and APA/Harvard/author-year (extensible)

See `references/case_schema.md` for every accepted alias.

## Honest limitations

- It does **not** search the web or verify a DOI against a publisher.
- It does **not** OCR scanned PDFs; it reports an unreadable-material anomaly.
- The stdlib PDF fallback leaves line-break hyphenation (``embed- dings``) and may
  include front matter; there is no CID/ToUnicode mapping or layout reconstruction.
- It does **not** translate; when target and source languages differ it flags this.
- It reuses source sentences (extractive). Rewriting for journal voice remains a
  human step.
- Grouping and lexical binding are heuristics with confidence labels; each group
  records its grouping basis so the split is auditable.
- The naive baseline in `scripts/baseline.py` is a structural proxy, **not** the
  platform's base Agent. `scripts/compare.py --baseline-json <file>` can score the
  platform's own base-Agent result with the same metrics for a true comparison.

## Tests / evidence

```bash
# normal example
python3 src/reproduce.py --case examples/example_case/case.json \
  --task examples/example_case/task.md --out /tmp/ex

# graceful degradation
python3 src/reproduce.py --case examples/edge_case/case.json \
  --task examples/example_case/task.md --out /tmp/edge

# reproducible structural comparison
python3 scripts/compare.py --case examples/example_case/case.json \
  --task examples/example_case/task.md --out /tmp/compare

# fair comparison against an external baseline result.json (same metrics)
python3 scripts/compare.py --case examples/example_case/case.json \
  --baseline-json /path/to/base_agent_result.json --out /tmp/fair
```

All numbers cited in `RESULTS.md` come from the runs stored under `evidence/`.

## Maintenance

- Version: 1.1.0
- Python: 3.10.6 tested
- No external dependencies, no symlinks, no generated caches
- Keep files UTF-8 text and under the package limits
