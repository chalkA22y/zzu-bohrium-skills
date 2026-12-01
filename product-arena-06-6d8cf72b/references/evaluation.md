# Evaluation protocol and metric definitions

All numbers in `RESULTS.md` come from files in `evidence/` produced by the
commands shown there. Recompute with `scripts/score_notes.py` and
`scripts/validate.py`.

## Important honesty note

The "baseline" used here is a **deterministic generic-summary proxy**
(`scripts/baseline.py`): it takes the first 8 sentences of the body, copies them
into all six card fields and emits no anchors and no outline. It is **not** the
platform's base Agent and these are **not** platform scores. The platform runs
its own base-vs-skill comparison; this proxy only makes the skill's own
structural gain reproducible offline on the same input and same extracted text.

## Metrics (computed from result.json + extraction.json)

| Metric | Formula |
|---|---|
| `field_coverage` | non-empty core card fields / 6 |
| `distinct_field_ratio` | distinct joined field texts / non-empty fields (1.0 = every field has its own content) |
| `section_alignment` | outline titles that match a detected source heading / number of detected source headings |
| `evidence_items` | length of `evidence` |
| `anchor_verified_rate` | evidence whose quote is a verbatim block substring / evidence items (incl. figure/table captions) |
| `figure_table_anchors` | number of figure/table captions captured with anchors |
| `card_item_anchored` | card items with a non-null `evidence_id` / card items (all card fields, incl. `preconditions`) |
| `traceable_claims` | verified evidence items that a card item points to / all card items |

`validate.py` additionally re-checks *position*: the anchor's `page`, `section`,
`section_id` and `paragraph` must equal the cited block's, and
`global_text[char_start:char_end]` must equal the quote exactly. `--spot-check N`
prints N evenly sampled anchors (block text + quote) so a human can confirm the
quote really belongs at that location. `--expect GOLDEN` compares the whole
result with a shipped golden file and prints `expect=ok` (regression benchmark).
Raw output: `evidence/anchor_audit.txt`, `evidence/example_run.txt`.

`validate.py` independently re-opens `extraction.json`, checks each quote against
its block text and its page text, and exits non-zero if any anchor fails.

## Reproduce a comparison

```bash
# skill
python3 src/reproduce.py --input examples --output evidence/example_run
python3 scripts/score_notes.py \
  --result evidence/example_run/result.json \
  --extraction evidence/example_run/extraction.json

# proxy baseline
python3 scripts/baseline.py --input examples --output evidence/baseline_run
python3 scripts/score_notes.py \
  --result evidence/baseline_run/result.json \
  --extraction evidence/example_run/extraction.json
```

Efficiency: the whole deterministic pipeline is a single command and runs in
0.094 s on the example (0.613 s on the 15-page real paper), with zero model
requests. The optional semantic step is where an agent spends model budget; the
core pipeline needs no LLM call at all.

Reuse of the finished note (not just the raw extraction):

```bash
# search the produced note (card / knowledge points / outline)
python3 scripts/query.py --result evidence/example_run/result.json --pattern "anchor|limitation"

# compare several papers' cards side by side
python3 scripts/score_notes.py --compare \
  evidence/example_run/result.json /tmp/realpaper_out/result.json
```

Raw output: `evidence/reuse.txt`.
