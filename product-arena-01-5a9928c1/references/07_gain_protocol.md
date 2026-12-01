# Gain protocol: how the "with skill vs without skill" comparison is defined

This file makes the **使用增益 (usage-gain)** claim reproducible and fair. It is
the protocol the platform can run; it is not a claim of a measured benchmark
score (the platform, not this bundle, produces the official comparison).

## Design (controlled, same everything except the skill)

| factor | baseline (no skill) | with skill |
|-|-|-|
| case input | same `/input/case.json` + `/input/task.md` | identical |
| source material | same PDF/text | identical |
| glossary | none applied / whatever the base agent does on its own | the locked glossary loaded from the case, enforced on every occurrence |
| translation producer | base agent (no scaffold, no sentinels, no checklist) | skill agent: scaffold → batched translation → assemble |
| verification | the **same** deterministic verifier (`scripts/verify.py`) | same |
| output | `result.json` | `result.json` |

The only independent variable is whether the skill is loaded. The baseline is
**not** "a translation that was already translated for the agent"; it is the
base agent's own free translation of the source. In this bundle the local
stand-in `examples/baseline_translation.json` is a **free translation written
without using the skill** (no glossary lock, no sentinel protection) used to
exercise the verifier and illustrate the metric. It is a fixed artifact, clearly
labelled illustrative, and is **never** quoted as the official baseline.

## Metric definitions (all deterministic, recomputed from source + translation)

| metric | definition | field |
|-|-|-|
| terminology consistency | `consistent_checks / total_checks` — for every paragraph containing a locked source term, the paragraph's translation must contain an accepted target | `verification.terminology.consistency_rate` |
| completeness | `translated_segments / source_segments` (captions, table header/rows, equations, references included) | `verification.completeness.completeness_rate` |
| numbers | multiset overlap of numeric tokens, source vs restored translation | `verification.numbers.preservation_rate` |
| citations | multiset overlap of citation markers | `verification.citations.preservation_rate` |
| relations | negation / hedging / causal / concessive paragraphs that keep a matching cue | `verification.relations.preservation_rate` |
| tokens | protected sentinels kept verbatim | `verification.tokens.preservation_rate` |
| overall | mean of available completeness / numbers / citations | `verification.overall_pass_rate` |

The verifier does not read the model's self-report; every rate is recomputed.

## Reproduce the local comparison

```bash
python3 examples/run_comparison.py
```

It runs three translations of the **same** source through the **same** verifier
and prints `evidence/03_comparison.md`:

* `baseline_translation.json` — free translation, no skill;
* `translations.json` — produced under the skill (glossary lock + sentinels);
* `perturbed_translation.json` — skill output with injected faults, a detector
  sensitivity test (proves the verifier actually detects errors instead of
  passing everything).

## Measured local numbers

`evidence/03_comparison.md`, reproduced on the bundled synthetic example: the
skill raises terminology consistency (0.6 → 1.0) and citation preservation
(0.5 → 1.0); completeness is 1.0 in both because the free baseline also
translated every segment of this short example. The perturbed column drops
(terminology 0.9, numbers 0.85, citations 0.5, relations 0.5, overall 0.7833),
showing the metrics are sensitive to real errors. See `RESULTS.md` for the full
table.

## Efficiency gain (honest)

The deterministic layer runs in ~0.08 s and costs **0** model requests
(`evidence/06_timing.txt`); the baseline loop must keep the whole document in
context and re-derive terminology by hand. Each result's `efficiency` block
records the concrete work the skill does without model help on that case
(example: 10 locked-term occurrences, 23 protected tokens, 13 segments), so the
saving is measured per run rather than asserted. The skill replaces manual
segmentation, term lookup, alignment and number/citation double-checking with
the batch prompts plus the `manual_review[]` list, so the agent edits only the
flagged paragraphs rather than re-reading the paper. This bundle **does not**
claim a measured wall-clock saving for a model loop it cannot run; the timing
number it does quote is the deterministic layer only.

## What only the platform can measure (stated honestly)

* the base-agent translation on the 3 hidden cases and its verifier scores;
* the skill-agent scores on those same cases;
* therefore the official gain numbers. This bundle supplies the skill, the
  identical verifier and this protocol; it does not invent the comparison.
