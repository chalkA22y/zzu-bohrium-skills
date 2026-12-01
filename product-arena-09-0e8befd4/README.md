**Public repository:** <https://github.com/chalkA22y/zzu-bohrium-skills/tree/main/product-arena-09-0e8befd4>

# nanopub-reading

A runnable Skill package that reads a scientific paper and emits
**atomic, evidence-bound assertions** in machine-readable JSON — the
nanopublication-style unit of "claim + evidence + provenance".

The core is deterministic Python, not a prompt. Given the same source file and
version, it produces the same quotes, offsets and page numbers.

## What it produces

For every claim:

- a subject, a relation from a controlled vocabulary, and an object;
- a verbatim evidence quote that is an exact substring of the paper;
- page, section, paragraph id, sentence id, character offsets;
- `direct` vs `indirect` evidence, qualifiers and polarity;
- a confidence score with an explicit additive basis;
- a provenance chain back to the file SHA-256 and version;
- quality flags (overbroad, long/short evidence, missing subject/object, etc.).

It also extracts provenance (title, authors, year, DOI, arXiv id) and answers
detected questions extractively, always with `{page, quote}` evidence and the ids
of the assertions that support each answer. Results separate `parse.status`
(input readability) from `case_status` (contract completeness), include
`document_structure`, `verification`, `missing_information` and
`output_contract_resolution`, and mirror contract fields at the root.

## Install

The core path needs only Python 3.8+ standard library. Optional extractors are
used if available, in this order:

```
pypdf  ->  PyMuPDF (fitz)  ->  pdfminer.six  ->  pdftotext CLI  ->  stdlib fallback
```

Tested with Python 3.10.6 and `pypdf 7.2.0`. `pip install pypdf` is recommended
for best PDF text extraction, but it is not required to run.

## Run (platform contract)

```bash
python3 /skills/weekly-skill/src/reproduce.py \
  --input-dir /input \
  --out /app/output/result.json \
  --workdir /app/work
```

Reads `/input/case.json` and `/input/task.md`, writes `/app/output/result.json`
and `/app/output/run_log.json`. Exit code 0 whenever a result file is written
(including honest `partial`/`failed`).

For best granularity, run the **required three phases** in `SKILL.md`: scaffold
(`reproduce.py`) → Agent decomposition (`agent_prep.py` + the Agent writes
`claims_override.json`) → validate/export (`agent_validate.py`, then
`reproduce.py --overrides`). The deterministic-only run above remains a safe
fallback.

## Run the bundled example

```bash
cd /path/to/weekly-skill
python3 src/reproduce.py \
  --input-dir examples \
  --case examples/case.json \
  --task examples/task.md \
  --out examples/expected/result.example.json \
  --workdir /tmp/nanopub_work
```

Or:

```bash
bash examples/run_example.sh
```

The bundled example uses the open-access arXiv paper
`Nanopublications: A Growing Resource of Provenance-Centric Scientific Linked
Data` (arXiv:1809.06532v1, 10 pages; see `examples/case.json`). Its output is
explicitly labelled as an example, not an official evaluation result.

## Verify a result

```bash
python3 scripts/verify.py \
  --result examples/expected/result.example.json \
  --input-dir examples \
  --out /tmp/verify.json
```

`verify.py` re-extracts the source, checks the canonical text hash, re-checks
every evidence quote, character offset and page, and adds support checks
(subject/object appear in the quote or containing sentence, relation cue is not
the opposite). It prints a `verdict: pass|fail` report plus a `support` block.

Optionally check schema/invariants (index offsets, answer→assertion references,
`agent_workflow`, `override_report`, confidence ranges) without third-party
libraries:

```bash
python3 scripts/schema_check.py --result examples/expected/result.example.json
```

## Agent decomposition pass

```bash
python3 scripts/agent_prep.py --result examples/expected/result.example.json \
  --out /tmp/agent_batches.json
# the Agent reads /tmp/agent_batches.json and writes claims_override.json
python3 scripts/agent_validate.py \
  --result examples/expected/result.example.json \
  --claims examples/agent/claims_override.example.json \
  --out /tmp/agent_validate.json
python3 src/reproduce.py --input-dir examples --case examples/case.json \
  --task examples/task.md --out /tmp/agent_result.json \
  --workdir /tmp/agent_work \
  --overrides examples/agent/claims_override.example.json
```

`agent_prep.py` prints the model-request budget (12 decomposition requests and
~20 total on the 10-page example, hard cap 64). `agent_validate.py` checks
length, single-relation/compound-clause granularity, verbatim quotes, polarity
and figure/table-only support. The example claims file is illustrative and
hand-written, not a model-run log. Every result carries an `agent_workflow`
object; when Phase 2 has not run it sets `required: true` and a `next_command`,
so an Agent can discover the next step from the JSON itself.

## Abnormal-input and reliability tests

```bash
python3 scripts/selftest.py
python3 scripts/robustness_test.py
```

`selftest.py` covers missing input, empty text, scanned PDF (no text layer),
corrupt PDF, and the verbatim-quote override gate. `robustness_test.py` adds
repeat determinism, Markdown with figure/table captions, a long document,
missing metadata fields, a different journal style (numbered headings,
"Results and Discussion"), an unsupported `.docx` input, malformed case/override
JSON, content-addressed identity, duplicate-triple merge, safe `replace` degradation,
embedded text without a file, an unreachable URL, and
conflicting/cross-figure/unsupported overrides. All cases exit 0 with honest
statuses (14 robustness cases).

## Layout

```
SKILL.md                  skill entry (YAML frontmatter + usage contract)
SUMMARY.md                one-page overview for reviewers
verify.sh                 one-command acceptance (self-test + verify + tests)
src/reproduce.py          real entry point
scripts/pdf_text.py       PDF/TXT extraction with ordered fallbacks
scripts/textseg.py        pages, sections, paragraphs, sentences, offsets
scripts/claim_extract.py  atomic splitting + subject/relation/object
scripts/relations.py      controlled relation vocabulary (v1.0.0)
scripts/quality.py        quality rules, confidence basis, dedup
scripts/provenance.py     metadata, hashing, version
scripts/nanopub.py        orchestration + question answering + override gate
scripts/agent_prep.py     bounded sentence batches + request budget (no model)
scripts/agent_validate.py pre-export claim validator (no model)
scripts/verify.py         independent evidence verifier
scripts/baseline.py       naive paragraph baseline (ablation only)
scripts/compare.py        reproducible metric comparison
scripts/compare_runs.py   fair same-input comparison with fairness checks
scripts/selftest.py       end-to-end abnormal-input tests
scripts/robustness_test.py repeat/format/conflict/figure/table tests
references/               field dictionary, schema, methods, limits, vocab
examples/                 example case, paper, generated result, agent example
evidence/                 real run outputs used by RESULTS.md
```

## Design notes

- **Longest cue wins.** "has led to" maps to `CAUSES`, not `HAS_PROPERTY`.
- **No invented subjects.** A coordinated clause that lacks its own subject is
  marked `indirect` and records the inherited subject.
- **Verbatim gate.** Every quote must satisfy
  `document.text[start:end] == quote`; otherwise the claim is dropped (automatic)
  or rejected (override).
- **Null, not guess.** Missing title/author/DOI fields are `null` and listed in
  `provenance.not_reported`.

## Limitations

Rule-based extraction has lower recall for implicit or nominalised claims, does
not resolve coreference, and excludes table/figure-only support. OCR is detected
but not performed. See `references/limits_and_failure_modes.md`.

## Results

Measured numbers, commands and comparison tables are in `RESULTS.md`, backed by
the JSON files in `evidence/`. No platform score is claimed or invented.

## Version and maintenance

- Skill `1.2.0`, result schema `1.0.0`, relation vocabulary `1.0.0`.
- The entry point and JSON field names are stable; adding fields does not break
  `schema_check.py`. Bump `schema_version` if an existing field changes meaning.
- After changing an extractor, rerun `verify.py`: it re-extracts the source and
  compares `document.text_sha256`, so silent text drift is caught.
- Before publishing, run `selftest.py`, `robustness_test.py`, `schema_check.py`
  and `verify.py`; expected exits are 0 and verdicts are `pass`.
