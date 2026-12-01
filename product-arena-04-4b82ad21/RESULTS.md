# Results and Evidence

Every number below comes from a real run stored in `evidence/`. Commands are
reproducible and use only files in this package. No benchmark score, timestamp,
DOI, or external result is fabricated.

## Environment

- Python `3.10.6` (observed with `python3 --version`).
- No third-party packages, no network, no GPU.
- Pipeline is deterministic; a fresh-copy run produced a byte-identical
  `result.json` (SHA-256 below).

## 1. Normal example (`examples/example_case`)

Command:

```bash
python3 src/reproduce.py \
  --case examples/example_case/case.json \
  --task examples/example_case/task.md \
  --out evidence/example_run
```

Observed stdout (`evidence/example_run/stdout.txt`):

```text
[intro-related-work] case_id=example-gnn-molecular status=complete
[intro-related-work] sections=4/4 claims=15 cite_binding=0.6667 provenance=31 ref_coverage=1.0 gap_evidence=0.8333 contrib_aligned=1.0
[intro-related-work] result=evidence/example_run/result.json
[intro-related-work] qa=10/10 checks passed (0 warning, 0 error)
EXIT=0
```

Selected values from `evidence/example_run/result.json` → `metrics`:

| Metric | Value |
|-|-|
| parse.status / case_status | `ok` / `complete` |
| sections present / non-empty | 4 / 4 |
| claims | 15 |
| claims with citation | 10 |
| citation binding rate | 0.6667 |
| provenance rows | 31 |
| provenance coverage | 1.0 |
| reference count / cited | 5 / 5 |
| reference coverage | 1.0 |
| gap items / with evidence | 6 / 5 |
| gap evidence rate | 0.8333 |
| contributions / aligned to evidence | 3 / 3 |
| contribution alignment rate | 1.0 |
| format compliance | 861 words / max 900 (within limit) |
| author synthesis sentences (marked) | 8 |
| reference year span | 2019–2023 |
| method routes / metadata-complete refs | 3 / 5 |
| uncertainty items | 2 |
| anomaly items | 0 |
| self-check | 10/10 passed |

CLI self-test: `python3 src/reproduce.py --self-test` prints `SELF-TEST OK 21/21`. `result.json` also carries `works` (5), `citation_map` (5) and `missing_fields` (0) for this run.

Derived/interpretive sentences are visibly marked `(author synthesis)` in the
draft and listed under `result.authorial_synthesis`; `citation_coverage` also
carries `year_span`, `routes` and `representative_works` for coverage review.

The editable draft used for this run is `evidence/example_run/draft.md`.

## 2. Skill vs no-skill proxy (same case)

Command:

```bash
python3 scripts/compare.py \
  --case examples/example_case/case.json \
  --task examples/example_case/task.md \
  --out evidence/compare_run
```

Observed table (`evidence/compare_run/comparison.md`):

| metric | baseline | skill | delta |
|-|-|-|-|
| sections_nonempty | 4 | 4 | 0.0 |
| claim_count | 0 | 18 | 18.0 |
| claims_with_citation | 0 | 10 | 10.0 |
| citation_binding_rate | 0.0 | 0.6667 | 0.6667 |
| provenance_rows | 0 | 31 | 31.0 |
| provenance_coverage | 0.0 | 1.0 | 1.0 |
| reference_coverage | 0.0 | 1.0 | 1.0 |
| gaps_with_evidence | 0 | 5 | 5.0 |
| gap_evidence_rate | 0.0 | 0.8333 | 0.8333 |
| contributions_with_evidence | 0 | 3 | 3.0 |
| contribution_alignment_rate | 0.0 | 1.0 | 1.0 |
| has_change_log | False | True | 1.0 |
| uncertainty_items | 0 | 2 | 2.0 |

**What this baseline is:** `scripts/baseline.py` is a deterministic naive
concatenation proxy: it copies the first three background sentences, lists
references one per line, uses a generic gap line, and does no citation binding,
provenance, grouping, or alignment. It is **not** the platform's base Agent and
produces no LLM answer. It exists so the structural gain can be recomputed by
anyone with one command. The platform's own base-Agent comparison is separate.

**What the comparison shows:** on the same materials, the skill adds 31
provenance rows, binds 10 of 15 claims to supplied references, cites 5/5 supplied
references, attaches evidence to 5/6 gaps and 3/3 contributions, while the proxy
has zero of each. Section count is equal (4 vs 4) because the proxy also emits
four generic parts; structure beyond section count is where the gain appears.

### Fair-comparison mode (same metric function)

`scripts/compare.py --baseline-json <file>` scores an external `result.json`
(for example the platform's base-Agent output) with the **same** `compute_metrics`
function used for the skill. `evidence/fair_mode_smoke.txt` runs that mode with
the same file on both sides and shows every delta `0.0`, confirming the two sides
are measured identically. It is a functional check, not a quality claim; the real
base-Agent delta is produced by the platform on the hidden cases.

## 3. Efficiency

`evidence/example_run/timing.txt` is a real measured run of the normal example:

```text
elapsed_seconds=0.114
peak_child_rss_kb=18344
```

The pipeline makes **0 model requests** itself and uses only the standard
library. On this example it completes in 0.114 s with about 17.9 MB peak child
RSS. This is a local measurement, not a platform SLA.

## 4. Graceful degradation

### Empty materials / empty reference library

Command:

```bash
python3 src/reproduce.py \
  --case examples/edge_case/case.json \
  --task examples/example_case/task.md \
  --out evidence/edge_run
```

Observed (`evidence/edge_run/stdout.txt`, `evidence/edge_run/result.json`):

| Item | Value |
|-|-|
| parse.status / case_status | `failed` / `failed` |
| exit code | 0 |
| sections present | 4 |
| sections non-empty (metric heuristic) | 3 |
| claims | 2 |
| provenance rows | 3 |
| reference coverage | 0.0 |
| uncertainty items | 4 |
| material gaps | 6 |
| self-check | 10/10 passed |

The two “claims” are labelled placeholders (no source text). The pipeline reports
missing materials/references and does not invent content or citations.

### PDF material with a text layer

A minimal test PDF was placed next to its case file and referenced only by path.
Observed (`evidence/pdf_run/result.json`):

| Item | Value |
|-|-|
| parse.status / case_status | `ok` / `blocked` (no reference library supplied) |
| materials read | 1 |
| sections present | 4 |
| claims | 4 |
| provenance rows | 5 |
| self-check | 10/10 passed |

This confirms the stdlib PDF text-layer extraction path works on a basic PDF.
Scanned PDFs without a text layer are reported as unreadable, not OCR'd.

### Malformed case JSON

Observed (`evidence/bad_run/stdout.txt`, `evidence/bad_run/result.json`):

| Item | Value |
|-|-|
| parse.status / case_status | `failed` / `failed` |
| exit code | 0 |
| result.json written | yes |
| error | invalid JSON parse message |
| self-check | 7/10 passed (3 expected errors for missing sections/status) |

No content is fabricated when the input cannot be parsed, and the process exits 0
rather than crashing. All degradation paths now exit 0; see
`references/failure_modes.md`.

### Citation-format, language and metadata variants

`evidence/variants_run.txt` records nine real runs (APA, Chinese, bad metadata, cross-discipline, binding edge cases, scanned PDF, DOCX, custom output contract, over-length)
(all `EXIT=0`):

| variant | change | status | result |
|-|-|-|-|
| APA | `citation_style=apa` | `complete` | 4/4 sections, author-year citations such as `(Okafor et al., 2022)` |
| ZH | `language=zh` | `complete` | Chinese section headings; source-language mismatch is flagged, no translation |
| bad metadata | invalid DOI + non-numeric year | `incomplete` | `reference_quality.issue_count=2`, issues listed in `anomalies` |
| cross-discipline | synthetic climate case, BibTeX refs + inline long text | `complete` | 4/4 sections, 2 routes, provenance 19, contribution alignment 1.0 |
| binding edge cases | narrative citations, string refs, dict contributions/gaps | `complete` | citation binding 0.4286, narrative `Nakamura and Silva (2020)` preserved, dict text extracted cleanly |
| scanned PDF | PDF with no text layer | `failed` | `material_read_error` says “possibly scanned; no OCR”, no fabricated text |
| DOCX | `word/document.xml` material | `blocked` | DOCX text extracted (3 facts), sections produced |
| custom contract | `output_contract` with extra field | `blocked` | `custom_note` present as `null`, listed in `_unfilled_contract_fields`, raw contract echoed |
| over-length | `constraints.max_words=20` | `blocked` | `format_compliance.within_word_limit=false`, `over_word_limit` anomaly, no silent truncation |

The cross-discipline run also exercises a different case schema (`documents` +
`bibtex` string) and a different field, showing the pipeline is not tied to the
molecular example. Method contributions now align to supplied method sentences as
well as figures/tables/results (`contribution_alignment[*].evidence_details`).

`result.reference_quality` runs deterministic checks (`doi_format`,
`duplicate_doi`, `duplicate_title_year`, `year_numeric`, `year_range`,
`core_field_presence`). It does not contact the network, so it flags suspicious
metadata rather than certifying a DOI as real.

## 5. Fresh-copy verification

The whole package was copied to a new directory and the entry script was run
there. Observed (`evidence/fresh_copy_run.txt`):

```text
EXIT=0
f857dc0dc2ab5e89b43ae5deda452b73ea22e0086a0351b7e363037d0e50b226  /work/out/evidence/example_run/result.json
f857dc0dc2ab5e89b43ae5deda452b73ea22e0086a0351b7e363037d0e50b226  /tmp/fresh_p4b_out/result.json
draft identical
```

The fresh copy reproduces the same result hash and the same draft.

## 6. What is not measured here

- No real base-Agent vs skill-Agent score is claimed; the platform generates it.
- No human literary quality rating is claimed.
- No DOI was resolved online; reference metadata is only as supplied.
- No hidden case was available in this workspace; only the supplied public brief
  and this package's synthetic examples were run.

## 7. Package self-check

Final check recorded in `evidence/package_check.txt`:

| Check | Value |
|-|-|
| file count | 50 |
| largest file | 195,226 bytes |
| symlinks | 0 |
| `__pycache__` / `.pyc` entries | 0 |
| total size | about 0.58 MB, well below 2 MB (exact value in `evidence/package_check.txt`) |
| files over 500 KB | 0 |

The package contains no symlinks, no `__pycache__`, no `.pyc`, and no file above
500 KB. Raw output: `evidence/package_check.txt`.
