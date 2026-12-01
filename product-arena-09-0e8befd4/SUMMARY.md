# nanopub-reading — one-page summary

Turns a scientific paper (PDF/TXT/MD or text embedded in `case.json`) into
**atomic, evidence-bound assertions** in machine-readable JSON. Each assertion
has a subject, a controlled relation, an object, a verbatim quote, page /
section / paragraph / sentence / character locators, provenance, quality flags
and a transparent confidence basis.

## Run

```bash
python3 src/reproduce.py --input-dir /input --out /app/output/result.json --workdir /app/work
# Agent decomposition (recommended; 64-request budget):
python3 scripts/agent_prep.py --result /app/work/scaffold.json --out /app/work/agent_batches.json
# Agent writes /app/output/claims_override.json, then:
python3 scripts/agent_validate.py --result /app/work/scaffold.json --claims /app/output/claims_override.json
python3 src/reproduce.py --input-dir /input --out /app/output/result.json --overrides /app/output/claims_override.json
python3 scripts/verify.py --result /app/output/result.json --input-dir /input
```

CLI: `--in/--input-dir`, `--out`, `--case`, `--task`, `--workdir`, `--overrides`,
`--json PATH`, `--strict`, `--timeout SECONDS`, `--self-test`, `--version`,
`--help`. Default exit is 0 whenever a result is written (including honest
`partial`/`failed`); `--strict` returns 1 unless `status=success`; usage errors
return 2 and internal errors return 3 with a single `error: ...` line.

## Self-check

```bash
python3 src/reproduce.py --self-test   # SELF-TEST OK 19/19
bash verify.sh                         # one line per check
```

`--self-test` runs the abnormal-input suite (5) and the reliability suite (14):
missing/empty/scanned/corrupt input, conflict/cross-figure/unsupported overrides,
repeat determinism, Markdown+figures, long text, journal-style headings,
unsupported `.docx`, malformed JSON, content-addressed identity, duplicate merge,
safe `replace` degradation, embedded text, unreachable URL.

## Real-paper evidence (details in `RESULTS.md`; full run log in `/work/REAL-RUN.md`)

On three real arXiv papers (BERT 16 pp double-column, Attention 15 pp
double-column, RoBERTa 13 pp): 163 / 102 / 144 assertions, all
`verbatim_quote_ratio=1.0`, `verify.py` pass 163/163, 102/102, 144/144, ~1.4–1.6 s
each. A deliberately truncated PDF returns `status=partial`,
`pdf_engine=minimal` and an explicit degraded-extraction uncertainty. The real
runs also exposed and fixed a sentence-offset bug in `textseg.py`.

## Package

`SKILL.md` (top level), `SUMMARY.md`, `verify.sh`, `src/reproduce.py`,
`scripts/` (extraction, agent prep/validate, verify, schema, baselines,
selftest, robustness), `references/` (field dictionary, schema, relations,
quality rules, methods, limits, 20 real assertion samples), `examples/`,
`evidence/` (raw outputs behind the numbers). Core path is Python standard
library only; optional PDF engines fall back to a stdlib parser and record
`pdf_engine`.

## Known limits

Rule-based extraction has lower recall for implicit claims, does not resolve
coreference, does not read table/figure pixels or OCR scans, and can pick a
wrong relation cue in a long sentence (documented in `REAL-RUN.md`); the Agent
decomposition pass plus `agent_validate.py` is the path for higher precision.
