# RESULTS — measured on the bundled example

> Every number below is copied from a real run whose log lives in `evidence/`.
> The source is the **synthetic** example `examples/sample.pdf` (clearly
> labelled, **not** an official case). I could not run the platform's hidden
> cases or the base-agent condition, so no claim is made about those — the
> platform generates that comparison. What is shown here is what I actually
> ran, plus the exact, reproducible protocol for the official comparison
> (`references/07_gain_protocol.md`).

Environment: Python 3.10.6; no third-party packages installed; PDF read with the
built-in extractor `builtin_flatdecode` (`evidence/05_pdf_extraction.txt`).

## 1. Mandatory batched translation loop

The skill never treats "no translation supplied" as a finished result. Step 1
emits per-batch prompts; the agent translates; step 3 assembles
(`evidence/09_batches.txt`):

| step | command | observed |
|-|-|-|
| scaffold + batches | `src/reproduce.py --case … --batches DIR` | `status=needs_translation`, 13 segments, 1 batch (default 3000-char budget), `model_requests_reserved=63` |
| agent translates | write `batch_NN.translations.json` | one answer file per batch |
| assemble | `src/reproduce.py --case … --translations-dir DIR` | `status=success`, completeness 1.0, tokens 1.0, terminology 1.0, overall 1.0, `missing=[]` |

With a deliberately small budget (`--batch-chars 350 --max-batches 8`) the same
13 segments split into 2 batches and still assemble to `overall=1.0`, proving
the batch→directory→assemble path (`evidence/09_batches.txt`).

## 2. End-to-end run on the enriched example

Scaffold (`evidence/01_scaffold_example.txt`):

| quantity | value |
|-|-|
| status | `needs_translation` |
| segments | 13 |
| segment kinds | title 1, heading 3, paragraph 2, caption 2, table_header 1, table_row 2, equation 1, reference 1 |
| locked glossary terms | 7 |
| candidate terms proposed | 2 (`Uptake`, `GLUT4`) |

Assemble (`evidence/02_assemble_example.txt`), after supplying
`examples/translations.json`:

| metric | value |
|-|-|
| status | `success` |
| completeness_rate | 1.0 (13/13) |
| terminology consistency_rate | 1.0 (10/10 checks) |
| numbers preservation_rate | 1.0 (20/20) |
| citations preservation_rate | 1.0 (2/2) |
| relations preservation_rate | 1.0 (3/3: negation 1, hedge 1, concession 1) |
| tokens preservation_rate | 1.0 (23/23) |
| traceability coverage_rate | 1.0 (13/13) |
| efficiency | 0 model requests; 10 locked-term hits; 23 protected tokens |
| manual_review_count | 0 |
| overall_pass_rate | 1.0 |

## 3. 结果完整性 — the five named elements are actually produced

`evidence/10_integrity_elements.txt`, from the assembled result:

| element the rubric names | rendered as | evidence |
|-|-|-|
| 全文段落 | `paragraph` segments translated (2/2) | `verification.completeness.kind_coverage` |
| 图表题注与表头 | `caption` 2/2 + `table_header` 1/1 + `table_row` 2/2 | `kind_coverage`, P0004–P0008 |
| 公式与编号 | `equation` 1/1; equation number `(1)` protected as `T0014` and restored | P0009, `protected_tokens.T0014` |
| 文献引用标记 | `[1]` protected and citation rate 1.0 | `verification.citations`, `T0006/T0021` |
| 术语表条目 | 7 locked terms with target + occurrences + paragraph ids + segment `kinds` (so caption/title occurrences are checked) | `glossary.locked` |

## 4. 可核验 — per-paragraph traceability

Every paragraph carries `evidence{page, char_start, char_end, kind,
sentence_spans[], translation_basis[]}` and the same page/char/sentence count is
printed in `bilingual.md`. Example (P0003):
`translation_basis = ["glossary: glucose uptake -> 葡萄糖摄取", …,
"token: T0001=GLUT4", …, "alignment: P0003, page 1, chars 63-210"]` — a reviewer
can point at the page, paragraph, sentence and the exact term/token decision.

## 5. Baseline vs skill (same case, same verifier)

`python3 examples/run_comparison.py` (`evidence/03_comparison.md`). The
baseline is a free translation with **no glossary lock and no sentinel
protection**; "with skill" is the glossary-locked, sentinel-protected
translation. Both are evaluated by the identical deterministic verifier. The
baseline is a fixed illustrative stand-in for the base agent, not a model run
(protocol and honesty note in `references/07_gain_protocol.md`).

| metric | baseline (no skill) | with skill | perturbed (sensitivity) |
|-|-|-|-|
| terminology | 0.6000 | 1.0000 | 0.9000 |
| numbers | 1.0000 | 1.0000 | 0.8500 |
| citations | 0.5000 | 1.0000 | 0.5000 |
| completeness | 1.0000 | 1.0000 | 1.0000 |
| relations | 0.6667 | 1.0000 | 0.6667 |
| overall | 0.8333 | 1.0000 | 0.7833 |
| manual_review | 14 | 0 | 9 |

Reading:

* **Terminology gain +0.4000** — the free translation uses 吸收 for the locked
  `glucose uptake → 葡萄糖摄取` and 转运体 for `transporter → 转运蛋白`.
* **Citation gain +0.5000** — the free translation renders `[1]` as 文献1,
  which the citation verifier does not accept; sentinel protection keeps `[1]`.
* **Relations gain +0.3333** — the baseline's 不过 is a concession word, not a
  negation; the verifier now strips such false-negation words and also checks
  causal/concessive cues, so it catches the dropped 否定 (0.6667 vs 1.0).
* **Numbers gain 0.0000 here** — the free baseline happens to keep all numbers,
  so this metric does not separate the two on this short example; it is
  reported honestly rather than dropped. The perturbed column shows the numeric
  detector works (`0.8500` after removing one number sentinel).
* The **perturbed** column starts from the correct skill output and swaps a
  term, drops a negation, drops a citation and removes a number sentinel; every
  metric drops and `manual_review` rises to 9, i.e. the verifier detects each
  injected error rather than passing everything.

### How the rates are computed (reproducible)

Each rate is `kept / total` recomputed from the raw source and the restored
translation; definitions in `references/04_verification.md`. `overall_pass_rate`
is the mean of available completeness / numbers / citations rates. Reproduce:
`python3 examples/run_comparison.py`.

## 6. Robustness / graceful degradation

`evidence/04_robustness.txt` — all six runs exit `0` and identify their limits
instead of crashing:

| input | status | reported reason |
|-|-|-|
| missing material file | `unable` | `material file(s) not found: …/nope.pdf` |
| empty text | `unable` | `no readable text was extracted: material file missing or empty` |
| scanned / image-only PDF | `unable` | `no text layer recovered from scanned.pdf (possible scanned/image-only PDF); OCR or a text copy is required` |
| no translations supplied | `needs_translation` | worksheet + batches emitted for the model |
| malformed `case.json` (bad JSON) | `unable` | `case.json could not be parsed: …` |
| `case.json` root is a list | `unable` | `case.json root is list, expected a JSON object` |

## 7. Deterministic runtime

`evidence/06_timing.txt` (wall clock, example case, Python 3.10.6):

| mode | time |
|-|-|
| scaffold | 0.086 s |
| assemble | 0.087 s |

The whole deterministic layer (extract → segment → lock → protect → verify) runs
in well under a second per case and needs **0** model requests, so it adds
negligible cost to the platform's 900 s / 64-request budget.

## 8. Cross-page continuation on a real two-page PDF

`evidence/08_crosspage_pdf.txt` — `examples/multipage_sample.pdf` is a real
two-page PDF (generated by `examples/make_multipage_pdf.py`) whose final
Introduction paragraph wraps from page 1 onto page 2
(`…to test the` / `transporter GLUT4 under in vitro conditions.`).

| segment | page | kind | text (truncated) |
|-|-|-|-|
| P0003 | 1 | paragraph | `We measured glucose uptake in cultured cells to test the transporter GLUT4 …` |

The two physical lines are merged into **one** segment (P0003), assigned the
first page (1), and the second-page text is included — i.e. no split, no
duplicate, no misplacement.

## 9. Long-document stress

`evidence/11_longdoc.txt` — a generated 40-page / 240-segment paper:

| check | observed |
|-|-|
| pages seen | 40 / 40 |
| segment ids | unique and sequential `P0001…P0240` |
| completeness_rate | 1.0 |
| batches at 3000-char cap | 4 (≤ 48) |

The translations there are placeholders; the test measures segmentation,
page/id stability, completeness and batching on a long input, not model quality.

## 10. Optional Q&A ("回答问题，也给出依据")

`evidence/12_qa.txt` — a 3-question case with `--answers`:

| question | answer | retrieved evidence |
|-|-|-|
| By how much did glucose uptake increase? | 增加了 2.5 倍（[1]）。 | P0001, page 1 |
| What did the inhibitor do? | 抑制剂使转运降低了 40%。 | P0003, page 1 |
| What is the sample size? | [UNTRANSLATED] 原文未报告样本量。 | none → flagged |

Supporting paragraphs/pages are retrieved deterministically by lexical overlap
(stopwords removed); an unanswered question or one with no source match, and an
answer marked `[UNTRANSLATED]`, are all written to `uncertainty`.

## 11. Self-test suite

`python3 scripts/selftest.py` → **94/94 checks pass** (`evidence/07_selftest.txt`).
It asserts, deterministically and offline:

* cross-page continuation merges one paragraph and keeps the first page number;
* title / heading / caption / **table_header** / **table_row** / **equation** /
  reference classification and stable `P0001…` ids; a multi-line LaTeX
  `\begin{equation}…\end{equation}` is kept as one equation segment;
* protect→restore round-trip equality; equation number `(1)` and `\tag{3}`
  protected, `\cite{}` / `\ref{}` protected; dropped sentinel detected;
* glossary occurrence count, 1.0 consistency on a good translation and 0.0 with
  the violating term listed; `locked[].kinds` records title/caption/body spans,
  and a term left untranslated in a **figure caption** is flagged there;
* verifier detects a dropped negation and a lost number, plus dropped causal
  (因为/由于) and concessive (然而/虽然) cues; the 不同/不过 false-negation
  guard is tested;
* numbers and citations are checked **per paragraph**, so moving a number to a
  different paragraph still fails; each missing item names its paragraph id in
  `manual_review`;
* two identical runs produce an identical result (only the timestamp differs);
* **batch prompts emitted, batch answers merged from a directory, assembled to
  success with tokens kept**; the request budget stays ≤ `--max-batches` even
  when many segments exceed the base character cap;
* batch answers are accepted as `batch_NN.translations.json`, `batch_NN.json` or
  a single `translations.json`; `null`/untouched `.todo.json` templates never
  become translations;
* a segment marked `[UNTRANSLATED]`/`[未译]` or left with a sentinel gets
  `untranslated=true` plus a `manual_review` entry (`untranslated_marked`);
* every paragraph carries sentence spans and a translation basis, and
  `traceability.coverage_rate` is 1.0 (all paragraphs have page + char span +
  sentence spans + basis);
* an inline `case.glossary` list works without crashing (no `os.stat` on a
  list); `efficiency` reports 0 model requests, locked-term occurrences and
  protected-token counts;
* optional Q&A: questions parsed, supporting paragraphs/pages retrieved by
  lexical overlap, unanswered questions flagged, and `--answers` attached in
  any of the three accepted JSON shapes; a translation key not present in the
  source is flagged `stray_id`;
* a 40-page / 200+ segment long document keeps unique sequential ids, all 40
  pages, completeness 1.0 and ≤48 batches;
* `language_pair` is built correctly from `language_pair`, from
  `source_language`+`target_language`, or from a `language` object;
* missing file / empty text / malformed or non-object `case.json` → `unable`
  with a reason and a written `result.json`; the CLI exits 0 without a
  traceback even on an internal error; scaffold →
  `needs_translation` with `result.json` written and all `output_contract`
  fields present.

## 12. What is NOT measured here (honest)

* The three official hidden cases were **not** available to me, so no score on
  them is reported.
* The base-agent-vs-skill-agent gain on those cases is generated by the
  platform; I only supply the skill, the identical verifier and the reproducible
  protocol (`references/07_gain_protocol.md`).
* The baseline above is an illustrative free translation on a synthetic
  example, not a real model's run; it is used to demonstrate and calibrate the
  verifier, not to quote a benchmark.
