# Results and evidence

All numbers below come from runs performed in this workspace. Each section names
the command and the file under `evidence/` that contains the raw output. No
platform score, hidden-case result or elapsed model time is claimed; the platform
supplies its own cases and comparison. The Agent-decomposition example uses
hand-written example claims (marked as such), so no model-run log is fabricated.

Environment: Linux, Python 3.10.6, `pypdf 7.2.0` used as the PDF extractor.
Example source: open-access arXiv:1809.06532v1 (10 pages), SHA-256
`1fc89a328f149cba9509ff05b24c314abb73611d896f9d5a5f137affa998da7c`.

## 1. End-to-end example run

Command (also in `evidence/run_example.txt`):

```bash
python3 src/reproduce.py --input-dir examples --case examples/case.json \
  --task examples/task.md --out examples/expected/result.example.json \
  --workdir /tmp/nanopub_final2
```

Observed stdout (`evidence/run_example.txt`, exit code 0):

```json
{"status": "success", "case_id": "example-1809.06532", "assertions": 124,
 "metrics": {"assertion_count": 124, "mean_claim_words": 23.13,
 "max_claim_words": 68, "single_relation_ratio": 1.0,
 "direct_evidence_ratio": 0.524, "verbatim_quote_ratio": 1.0,
 "minimal_sufficient_ratio": 0.968, "provenance_fields_present": "5/6",
 "question_coverage": "5/5", "question_answers_with_assertion_support": 5,
 "evidence_pages": [1,2,3,4,5,6,7]}}
```

Run facts from `examples/expected/result.example.json`:

| Item | Value |
|-|-|
| Status | `success` |
| Pages / sentences / paragraphs | 10 / 251 / 31 |
| Canonical characters | 69,177 |
| Canonical text SHA-256 | `79fd34be524d2571cc7eedb6d4d76342b514be3ce7a223a9be79f858d9520501` |
| Assertions | 124 |
| Mean / max claim words | 23.13 / 68 |
| Single-relation ratio | 1.0 |
| Direct evidence ratio | 0.524 |
| Verbatim quote ratio | 1.0 |
| Minimal-sufficient ratio | 0.968 |
| Evidence pages | 1-7 |
| Questions answered extractively | 5 / 5 |
| Answers linked to supporting assertions | 5 / 5 |

Provenance extracted from the actual PDF: title
`Nanopublications: A Growing Resource of Provenance-Centric Scientific Linked Data`,
15 authors, year 2018, arXiv `1809.06532v1`. DOI is `null` and listed in
`provenance.not_reported` because the paper's own DOI was not on page 1; a
figure/caption DOI was deliberately not used.

Quality flags (`quality_report.flag_counts`): `QC_OVERBROAD` 18,
`QC_LONG_EVIDENCE` 4, `QC_CAUSAL_INDIRECT` 1. There were **0**
`QC_EVIDENCE_NOT_FOUND` and 0 `QC_DUPLICATE` flags.

## 2. Independent verification

Command:

```bash
python3 scripts/verify.py --result examples/expected/result.example.json \
  --input-dir examples --out evidence/verify_example.json
```

Exit code 0. Key fields in `evidence/verify_example.json`:

| Check | Result |
|-|-|
| `verdict` | `pass` |
| `text_hash_match` | true |
| `source_reproduced` | true |
| `source_sha256_match` | true |
| `assertions` | 124 |
| `quote_found` | 124 |
| `offset_match` | 124 |
| `page_match` | 124 |
| `support.subject_checks` / passed | 118 / 118 |
| `support.object_checks` / passed | 123 / 123 |
| `support.relation_checks` / passed | 124 / 124 |
| `support.verdict` | `pass` |
| `failures` | `[]` |

Every one of the 124 evidence quotes is an exact substring of the canonical text,
every offset reproduces its quote, and every page number matches the offset
range. The `support` block additionally re-checks that supplied subjects/objects
appear in the quote or containing sentence and that the relation cue is not the
opposite of the stored relation; all checks pass. The Agent result re-checks
20/20 subject, object and relation checks. A stdlib schema/invariant check on the same file
(`scripts/schema_check.py`, output `evidence/schema_check_example.json`) reports
`verdict: pass`, 124 assertions, 0 errors and 0 warnings. It also checks
paragraph/sentence index offsets, unique ids, answer→assertion references,
`agent_workflow`, `override_report` and confidence ranges; this stricter check
caught and fixed a dangling answer→assertion reference in `replace` mode.

## 3. Agent decomposition pass (the granularity step)

The rubric's first requirement is that a conclusion be split into several
individually checkable assertions, not stuffed into one field. Rule-only
splitting is a recall floor; the Agent does the semantic splitting.

Commands (raw output in `evidence/agent_workflow_example.json`):

```bash
python3 scripts/agent_prep.py --result examples/expected/result.example.json \
  --out /tmp/worklist.json
python3 scripts/agent_validate.py --result examples/expected/result.example.json \
  --claims examples/agent/claims_override.example.json --out /tmp/agent_validate.json
python3 src/reproduce.py --input-dir examples --case examples/case.json \
  --task examples/task.md --out /tmp/agent_result.json --workdir /tmp/agent_work \
  --overrides examples/agent/claims_override.example.json
```

Measured facts:

| Item | Value |
|-|-|
| Candidate sentences selected | 169 |
| Batches / decomposition requests | 12 |
| Total request budget (incl. overhead) | 20 (hard cap 64; `fits: true`) |
| Model calls made by `agent_prep.py` | 0 |
| Example claims validated | 20 accepted, 0 rejected, 0 needs_repair |
| Validator mean words / single-relation ratio | 11.0 / 1.0 |
| Export (`mode: replace`) assertions | 20 |
| Pipeline assertions replaced | 124 |
| `verify.py` on Agent result | `pass`, 20/20 quotes+offsets+pages |
| `schema_check.py` on Agent result | `pass`, 0 errors, 0 warnings |

The 20 example claims in `examples/agent/claims_override.example.json` are
**hand-written** to exercise the workflow and the gate; this document does not
claim they came from a model run. The 20 claims now cover the evidence for all
five example questions (pages 1-4 and 6), so
`question_answers_with_assertion_support` is 5/5 for the Agent export.

## 4. Reproducible same-input comparisons

Two comparisons use the fair harness `scripts/compare_runs.py`, which checks the
two runs share the same `case_id`, the same `document.text` and the same
`provenance.source_sha256` before reporting a delta. Metric definitions are
written into the JSON output.

### 4a. Naive paragraph baseline vs. skill

Command:

```bash
python3 scripts/baseline.py --input-dir examples --case examples/case.json \
  --out evidence/baseline_example.json
python3 scripts/compare.py --skill examples/expected/result.example.json \
  --baseline evidence/baseline_example.json \
  --out evidence/comparison_example.json
```

| metric | baseline | skill | delta |
|-|-|-|-|
| assertion_count | 4 | 124 | +120 |
| mean_claim_words | 190.0 | 23.13 | -166.87 |
| max_claim_words | 293 | 68 | -225 |
| overlong_claims_gt50w | 4 | 2 | -2 |
| single_relation_ratio | 0.0 | 1.0 | +1.0 |
| subject_relation_object_ratio | 0.0 | 1.0 | +1.0 |
| schema_completeness | 0.545 | 1.0 | +0.455 |
| verbatim_quote_ratio | 1.0 | 1.0 | 0.0 |
| char_offsets_present_ratio | 0.0 | 1.0 | +1.0 |
| page_present_ratio | 1.0 | 1.0 | 0.0 |
| evidence_locatable_ratio | 0.0 | 1.0 | +1.0 |
| locator_fields_total | 12 | 992 | +980 |
| mean_locator_fields_per_assertion | 3.0 | 8.0 | +5.0 |
| distinct_evidence_pages | 4 | 7 | +3 |
| provenance_fields_present | 5 | 5 | 0 |
| question_answers_with_evidence | 0 | 5 | +5 |

`locator_fields_total` counts the auto-filled locator fields (quote, char offsets,
page, section, paragraph id, sentence id, source id). The skill fills 8 per
assertion versus 3 in the paragraph baseline, so the manual "go back to the
original and fill in the fields" work is removed rather than merely described.

The baseline is **bundled in this package** and models the common failure mode
(whole paragraph in one `assertion` field, no subject/relation/object, no
char offsets). It is **not** the platform's base agent; the platform runs that
contrast itself.

### 4b. Deterministic skill vs. same skill plus Agent decomposition

Command (raw output `evidence/agent_workflow_example.json`):

```bash
python3 scripts/compare_runs.py --left examples/expected/result.example.json \
  --right /tmp/agent_result.json --left-label skill_auto \
  --right-label skill_plus_agent --out /tmp/cmp_agent.json
```

| metric | skill_auto | skill_plus_agent | delta |
|-|-|-|-|
| assertion_count | 124 | 20 | -104 |
| mean_claim_words | 23.13 | 11.0 | -12.13 |
| max_claim_words | 68 | 17 | -51 |
| overlong_claims_gt50w | 2 | 0 | -2 |
| single_relation_ratio | 1.0 | 1.0 | 0.0 |
| subject_relation_object_ratio | 1.0 | 1.0 | 0.0 |
| schema_completeness | 1.0 | 1.0 | 0.0 |
| verbatim_quote_ratio | 1.0 | 1.0 | 0.0 |
| evidence_locatable_ratio | 1.0 | 1.0 | 0.0 |
| locator_fields_total | 992 | 160 | -832 |
| mean_locator_fields_per_assertion | 8.0 | 8.0 | 0.0 |
| distinct_evidence_pages | 7 | 5 | -2 |
| provenance_fields_present | 5 | 5 | 0 |
| question_answers_with_evidence | 5 | 5 | 0 |

Fairness check: `same_case_id: true`, `same_document_sha256: true`,
`same_source_sha256: true`, `fair: true`. The gain is granularity precision (the
Agent set is much shorter and has no over-long claim) and it is honest about the
trade-off: it has fewer assertions, because the 20-claim example covers pages
1-4 and 6 (`evidence_pages: [1, 2, 4, 6, 3]` sorted as `[1,2,3,4,6]`) rather
than the whole paper. On a full Agent pass
over all batches with `mode: "replace"` the count scales with coverage;
`mode: "augment"` preserves the deterministic recall if a batch is skipped.

The baseline-vs-Agent comparison is also recorded in
`evidence/agent_workflow_example.json`
(`comparison_baseline_vs_agent`, fairness `true`; the baseline has no
`text_sha256`, so equality was checked on `document.text`).

### Timing

`evidence/timing.json` records 3 repetitions each: skill median **2.732 s**,
naive baseline **2.348 s** (skill is slower because it builds locators and
quality flags), Agent prep **0.062 s**, Agent validation **0.087 s**. All far
below the wall-clock budget; the scripts make **0** model requests.

## 5. Reliability: selftest and robustness

`python3 scripts/selftest.py` (raw output `evidence/selftest_report.json`, exit
code 0, `all_ok: true`):

| Case | Exit | Status | Expected handling | Pass |
|-|-|-|-|-|
| missing input | 0 | `failed` | reason + uncertainties, no crash | yes |
| empty text | 0 | `partial` | no fabricated text | yes |
| scanned PDF (no text layer) | 0 | `partial` | `ocr_required` uncertainty | yes |
| corrupt PDF | 0 | `failed` | extractor fallbacks, no crash | yes |
| override gate | 0 | `success` | 1 verbatim accepted, 1 fabricated rejected | yes |

`python3 scripts/robustness_test.py` (raw output
`evidence/robustness_report.json`, exit code 0, `all_ok: true`):

| Case | Check | Pass |
|-|-|-|
| repeated runs | identical text hash, assertion ids and quotes across two runs (124 each) | yes |
| Markdown with figures/tables | 6 assertions, no caption leaked into a claim, sections detected | yes |
| long document | 240 sentences, 240 assertions, 0.19 s, no crash | yes |
| missing metadata fields | authors/year/doi reported in `provenance.not_reported`, never guessed | yes |
| journal-style variants | numbered headings + "Results and Discussion" detected; 4+ claims; no caption leak | yes |
| unsupported format (.docx) | `failed` with reason, exit 0, no crash | yes |
| malformed case.json | result still written, no crash, exit 0 | yes |
| malformed override JSON | override ignored, result still written, exit 0 | yes |
| content-addressed identity | same bytes/different filename → same source hash, version and ids; changed bytes → different hashes | yes |
| duplicate-triple merge | repeated auto claims merge with `merged_from`; duplicate override triples → kept 1, skipped 1 | yes |
| replace with rejected item | degrades to `augment`, keeps deterministic claims, records `degraded_reason` | yes |
| embedded text, no file | `case.json` long text → `success`, `source_kind=inline_text`, assertions present | yes |
| unreachable URL material | `failed` with reason, exit 0, no crash | yes |
| adversarial overrides | 5 accepted, 1 unsupported rejected; `QC_POLARITY_REVIEW`/`QC_EVIDENCE_CONFLICT`, `QC_EVIDENCE_FIGURE_TABLE`, `QC_RELATION_TYPE_REVIEW`, `QC_SUBJECT_CONFLICT` and `QC_OBJECT_CONFLICT` raised | yes |

## 6. What was not done

- No official hidden case was available in this workspace, so no hidden-case
  result is reported.
- No platform base-agent comparison or benchmark score is available here; the
  comparisons above are the included reproducible harness and ablation only.
- OCR is detected but not performed.
- The 20 Agent claims are a hand-written example, not a model transcript; the
  code paths they exercise (prep, validate, gate, replace mode, verify) are real.
- Deterministic extraction is rule-based; the Agent pass is the documented path
  for implicit/nominalised claims and cross-sentence reasoning.

## 7. Fresh-copy validation

The whole package is copied to a fresh directory (with `__pycache__` removed) and
the entry point, verifier, schema check, robustness test and `run_example.sh`
are run from that copy. Results are recorded in `evidence/fresh_copy_test.json`.

## 8. Innovation and verified boundaries

| Mechanism | Where | Evidence in this run |
|-|-|-|
| Agent decomposition pass with bounded batches and script validation | `scripts/agent_prep.py`, `scripts/agent_validate.py`, `src/reproduce.py` | 169 sentences → 12 batches → 20-request budget; 20/20 claims pass validation and verify |
| Longest-cue-first controlled relation mapping, noun cues excluded | `scripts/relations.py`, `references/relations.json` | 124 claims mapped to controlled relation ids; `treatment` (noun) no longer → `TREATS`; schema check validates every id |
| Explicit inherited-subject downgrade instead of inventing a subject | `scripts/claim_extract.py` | `direct_evidence_ratio` 0.524 separates direct from indirect |
| Verbatim-quote gate + relation/subject/object consistency checks | `scripts/nanopub.py::apply_overrides`, `scripts/agent_validate.py` | `selftest_report.json`: real quote accepted, fabricated rejected; `robustness_report.json`: `QC_RELATION_TYPE_REVIEW`, `QC_SUBJECT_CONFLICT`, `QC_OBJECT_CONFLICT` raised; `agent_workflow_example.json`: 20 accepted, 0 rejected |
| Replace/augment modes with duplicate accounting | `scripts/nanopub.py` | `pipeline_assertions_replaced: 124`, `duplicates_skipped` recorded |
| Evidence-bound extractive question answering | `scripts/nanopub.py::answer_questions` | 5/5 questions with page/sentence candidates |
| Independent locator + support verification and fair comparison | `scripts/verify.py`, `scripts/schema_check.py`, `scripts/compare_runs.py` | 124/124 locators pass, 118/123/124 support checks pass; schema cross-ref checks pass; fairness checks on both comparisons |
| Ordered extractor fallbacks + OCR detection | `scripts/pdf_text.py` | scanned PDF → `ocr_required`; corrupt PDF → `failed`, exit 0 |

Boundaries: deterministic extraction has lower recall for implicit claims and
does not resolve coreference; the Agent pass improves granularity but its claims
are still gated, and figure/table-only support is flagged rather than trusted.
OCR is detected, not performed.
