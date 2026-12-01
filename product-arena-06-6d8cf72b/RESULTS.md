# RESULTS — measured runs and evidence (v1.1.0)

All numbers below were produced by the commands shown, in this workspace, and
the raw outputs are saved under `evidence/`. No platform benchmark score is
claimed; the hidden official cases were not available to this submission.

Environment: Python 3.10.6, with locally installed `pymupdf 1.28.2` and
`reportlab` for generating test PDFs. The skill itself only requires the
standard library.

## 1. End-to-end demo (markdown example)

```bash
python3 src/reproduce.py --input examples --output evidence/example_run
python3 scripts/validate.py \
  --result evidence/example_run/result.json \
  --extraction evidence/example_run/extraction.json
```

Measured (`evidence/example_run.txt`, `evidence/score_skill.json`):

| Metric | Value |
|---|---|
| exit code | 0 |
| status | `success` |
| evidence items | 18 |
| anchors verified (verbatim) | 18 / 18 |
| anchors position-checked | 18 / 18 |
| core field coverage | 6 / 6 (+ `preconditions`) |
| distinct_field_ratio | 1.0 |
| section_alignment | 1.0 (9 detected headings, 9 outline sections) |
| card items anchored | 18 / 18 |
| traceable_claims | 1.0 |
| figures/tables anchors | 0 (this synthetic note has no captions) |
| verification block | present (machine vs human split) |
| golden regression `--expect` | `expect=ok` (`examples/expected_result.example.json`) |

The note follows the paper's own order: Front matter → Abstract → 1
Introduction → 2 Materials and Methods → 3 Results → 4 Discussion → 5
Limitations → 6 Conclusion → References. `preconditions` captures the
Discussion caveat that "the mechanism may depend on the template's mandatory
fields ... because the two features were bundled in one condition".

## 2. PDF path (2-page generated PDF)

```bash
python3 examples/make_demo_pdf.py /tmp/pdfcase/paper.pdf
python3 src/reproduce.py --input /tmp/pdfcase --output evidence/pdf_run
python3 scripts/validate.py \
  --result evidence/pdf_run/result.json --extraction evidence/pdf_run/extraction.json
```

Measured (`evidence/pdf_run.txt`, `evidence/comparison_pdf.json`):

| Metric | Value |
|---|---|
| extractor | `pymupdf` |
| pages | 2 |
| status | `success` |
| evidence items | 20 |
| anchors verified / position-checked | 20 / 20 |
| section_alignment | 1.0 |
| core field coverage | 6 / 6 (+ `preconditions`) |

Section page ranges are retained across the page break (Limitations ends on
page 2), so anchors carry exact 1-based pages.

## 3. Built-in PDF fallback (no external library)

```bash
PAPERTOOL_PDF_BACKEND=builtin \
  python3 src/reproduce.py --input /tmp/pdfcase --output evidence/pdf_builtin_run
python3 scripts/validate.py \
  --result evidence/pdf_builtin_run/result.json \
  --extraction evidence/pdf_builtin_run/extraction.json
```

Measured (`evidence/pdf_builtin_run.txt`): extractor `builtin`, 2 pages, status
`success`, 20 evidence items, **20 / 20 verified**, with an
`approximate_page_map` uncertainty flag.

## 4. Same-input comparison vs a deterministic proxy baseline

`scripts/baseline.py` is a deliberately naive generic summarizer: first 8 body
sentences copied into all six fields, no outline, no anchors. It is a
**reproducible offline proxy**, not the platform's base Agent.

```bash
python3 scripts/baseline.py --input examples --output evidence/baseline_run
```

Measured (`evidence/comparison.json`; same example and same extracted text):

| Metric | Proxy baseline | Skill | Delta |
|---|---|---|---|
| field_coverage | 1.000 | 1.000 | 0.000 |
| distinct_field_ratio | 0.167 | 1.000 | +0.833 |
| section_alignment | 0.000 | 1.000 | +1.000 |
| evidence_items | 0 | 18 | +18 |
| anchor_verified_rate | 0.000 | 1.000 | +1.000 |
| card_item_anchored | 0.000 | 1.000 | +1.000 |
| traceable_claims | 0.000 | 1.000 | +1.000 |

The same comparison on the 2-page PDF case is in `evidence/comparison_pdf.json`
with identical deltas (skill: 20 evidence, 20/20, alignment 1.0; baseline: 0
evidence, 0.0 alignment).

The comparison is also run on the **real 15-page arXiv paper** with the same
input and the same parsed text (`evidence/comparison.json` key `real_paper`):

| Metric | Proxy baseline | Skill |
|---|---|---|
| distinct_field_ratio | 0.167 | 1.000 |
| section_alignment | 0.000 | 1.000 |
| evidence_items | 0 | 21 |
| anchor_verified_rate | 0.000 | 1.000 |
| traceable_claims | 0.000 | 1.000 |

Interpretation: the proxy baseline technically "covers" six fields but writes
the same text into all of them and has no traceability; the skill produces
field-specific content where every claim carries a verifiable source anchor.
This is a fair same-input structural comparison, not a claim about the official
hidden cases.

## 5. Semantic enrichment is gated by verbatim matching

A `semantic.json` (kept at `evidence/semantic_run/semantic.json`) was supplied
with one real quote, one fabricated quote, and one precondition quote:

```bash
python3 src/reproduce.py --input examples --output evidence/semantic_run
```

Measured (`evidence/semantic_run.txt`):

| Item | Result |
|---|---|
| real quote (`The anchored-claim proportion was 0.82 ...`) | accepted, `metrics.semantic_accepted = 2` |
| fabricated quote (`The authors used a quantum telescope.`) | rejected, reason "quote 未能在任何原文 block 中逐字匹配" |
| final anchors verified | 21 / 21 (19 deterministic + 2 accepted) |

## 6. Degradation behaviour (all exit code 0)

| Fixture | Observed status | Uncertainty |
|---|---|---|
| empty directory | `unable` | `runtime` (no readable material) |
| blank PDF | `unable` | `low_text` (0 chars, asks for OCR) |
| corrupt PDF bytes | `unable` | `low_text` (0 chars after all backends) |
| DOCX (small paper) | `success` | none (1 page, 10 evidence) |
| AES-256 encrypted PDF (no password) | `unable` | `encrypted` (no bypass) |
| only `task.md` + unsupported `.doc` | `unable` | `unsupported_format` names `paper.doc`; `task.md` not read as the paper |
| only `task.md` (metadata) | `unable` | `runtime` (no material), not a summary of the task |
| valid paper + unsupported `.png` | `success` | `unsupported_format` lists the ignored image |
| malformed `case.json` | `success` | parse error recorded in `input.case._parse_error` |
| referenced figure/table without caption | `success` | `missing_figures_tables` lists labels |
| equation references present | `success` | `formula_not_parsed` (content not parsed) |

Logs: `evidence/degrade_*.log`, encrypted + missing-figure/formula cases in
`evidence/robustness_extra.txt`.

## 7. Efficiency

Deterministic pipeline, measured in this workspace with `time.time()` around
the subprocess:

| Input | elapsed | model requests |
|---|---|---|
| `examples/` (markdown) | 0.094 s | 0 |
| 15-page real arXiv PDF | 0.613 s | 0 |

One process, one command; the optional semantic step is the only part that
would consume a model budget.

## 8. Real public paper generalization (not redistributed)

Public arXiv PDF `1706.03762` ("Attention Is All You Need", 15 pages). The PDF
is not shipped (binary resource); only the run log is kept.

```bash
python3 src/reproduce.py --input /tmp/realpaper --output /tmp/realpaper_out
python3 scripts/validate.py \
  --result /tmp/realpaper_out/result.json --extraction /tmp/realpaper_out/extraction.json
```

Measured (`evidence/real_paper_run.txt`, `evidence/anchor_audit.txt`):

| Metric | Value |
|---|---|
| extractor / pages / blocks | `pymupdf` / 15 / 58 |
| status | `success` |
| evidence items | 21 (16 prose claims + 5 figure/table captions) |
| anchors verified / position-checked | 21 / 21 |
| outline headings | 26 |
| detected hierarchy | 1–7 plus 3.1–3.5, 6.1–6.3 and nested 3.2.x (`level`/`parent_id` preserved: 3 → 3.2 → 3.2.1) |
| figures/tables | 5 captions anchored: Figure 1, Table 1–4 |
| recovered meta | title "Attention Is All You Need"; year 2017 (arXiv id); 6 authors |
| knowledge points | 8 (body only, deduped; e.g. WSJ, Transformer, Attention) |
| field counts | RQ 2, data 3, methods 3, findings 3, conclusions 1, limitations 3, preconditions 3 |
| verification | 4 machine-checkable statements + 3 human-required statements |

This run exposed and fixed two real weaknesses: section number/title split
across lines, and table rows mistaken for headings. A later pass also removed a
false research-question hit from a method subsection by location gating, so the
final research question is taken from the Abstract/Introduction. Cross-field
de-duplication now prevents one sentence from filling two card fields, and
figure/table captions are excluded from card fields (they remain separate
anchors), so the example card has no cross-field duplicate sentences.

## 9. Extra robustness (all exit code 0)

Raw output: `evidence/robustness_extra.txt`.

| Case | Result |
|---|---|
| two-column PDF (generated `make_demo_pdf.py ... twocol`) | `success`, 19/19, correct order: Abstract → 1 Introduction → 2 Methods → 3 Results → 4 Discussion → 5 Limitations → 6 Conclusion → References |
| very long text (13× repeated paper, 61 kB) | `success`, 130 blocks, max block 869 chars, 20/20 |
| Chinese-language paper (UTF-8) | `success`, Chinese outline 摘要/引言/材料与方法/结果/讨论/局限/结论, 17/17 |
| Chinese TXT encoded as GB18030 (non-UTF-8) | `success`, decoded correctly, Chinese outline, 4/4 |
| HTML input | `success`, extractor `html`, 7 sections, 18/18 |
| TXT input | `success`, extractor `text`, 9 sections, 20/20 |
| encrypted PDF | `unable`, `uncertainty.kind=encrypted` |
| equations referenced but not parsed | `success`, `metrics.formula_references=6`, `uncertainty.kind=formula_not_parsed` |
| real paper figures 2–5 referenced without captions | `success`, `metrics.missing_figure_table_labels=4`, `uncertainty.kind=missing_figures_tables` |

## 10. Anchor accuracy audit

`scripts/validate.py` now checks not only that each quote is a verbatim block
substring, but also that `page`, `section`, `section_id`, `paragraph` and the
`char_start:char_end` slice agree with the cited block. It can print evenly
sampled anchors for human review.

```bash
python3 scripts/validate.py --result R --extraction E --spot-check 6
```

Measured (`evidence/anchor_audit.txt`):

| Case | verbatim | position |
|---|---|---|
| example | 18/18 | 18/18 |
| PDF | 20/20 | 20/20 |
| two-column | 19/19 | 19/19 |
| real arXiv paper | 21/21 | 21/21 |

Six sampled anchors per case were read back against their block text; see
`AUDIT.md` for the inspected table.

## 11. Reuse: search and compare produced notes

```bash
python3 scripts/query.py --result evidence/example_run/result.json --pattern "anchor|limitation"
python3 scripts/score_notes.py --compare evidence/example_run/result.json /tmp/realpaper_out/result.json
```

Raw output: `evidence/reuse.txt`. This makes the finished note retrievable by
field/anchor and lets several paper cards be compared side by side.

## 11b. Question answering ("回答问题，也给出依据")

A copy of the example with five questions in `case.json` (research question,
data/participants, findings, limitations, "Summarize the paper"):

| Question | Answered from | Anchor |
|---|---|---|
| What is the research question? | `research_question` | p1 §Abstract |
| What data and participants were used? | `data` | p1 §Materials and Methods |
| What were the main findings? | `findings` | p1 §Results |
| What are the limitations? | `limitations` | p1 §Limitations |
| Summarize the paper. | `conclusions` | p1 §Abstract |

Measured: `metrics.answers=5`, every answer carries an `evidence_id` + anchor,
no unanswered questions. Raw output appended to `evidence/reuse.txt`. When no
explicit question exists, `answers=[]` (so the plain example is unchanged).

## 11c. Human-readable note export

`python3 src/reproduce.py --input ... --output ... --markdown` additionally
writes `notes.md`: paper card bullets with `p§¶` anchors, answers, hierarchical
section outline, knowledge points, figure/table captions and the verification
split. Measured on the example (with Q&A): `notes.md` written and its card
bullets match the JSON (same text, same evidence ids). Raw snippet appended to
`evidence/reuse.txt`.

## 12. What is not measured

- No official platform base-Agent vs Skill-Agent score exists in this package;
  the platform produces that itself.
- The proxy baseline is not an LLM agent; it is a deterministic characterization
  of a "flat summary" so the structural delta is reproducible offline.
- OCR is not bundled; scanned/image-only PDFs return `unable` and ask for OCR.
- Figure/table *captions* are anchored, but table cells and figure pixels are not
  parsed into structured data.
- Hidden real-world PDFs of every type were not available; handling is
  implemented and exercised on the cases listed above.
