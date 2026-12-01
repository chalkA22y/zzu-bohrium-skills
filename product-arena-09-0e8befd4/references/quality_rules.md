# Quality rules and confidence basis

Every diagnostic is deterministic and can be re-derived from the claim text and
the canonical document. Rules annotate; they never delete a claim silently.

| Rule id | Severity | Criterion |
|-|-|-|
| `QC_EVIDENCE_NOT_FOUND` | error | `evidence.quote` is not a verbatim substring of `document.text`. |
| `QC_MISSING_SUBJECT` | warning | No subject could be extracted before the relation cue. |
| `QC_MISSING_OBJECT` | warning | No object could be extracted after the relation cue. |
| `QC_OVERBROAD` | warning | Universal quantifier (`all`, `always`, `never`, `every`, `each`, `any`, `none`, `no`) without an explicit negation/scope phrase. |
| `QC_LONG_EVIDENCE` | warning | Evidence span longer than 320 characters; split into a smaller sufficient span. |
| `QC_SHORT_EVIDENCE` | warning | Evidence span shorter than 12 characters. |
| `QC_CAUSAL_INDIRECT` | info | `CAUSES` relation supported only through inherited/indirect context. |
| `QC_POLARITY_REVIEW` | info | A negation cue coexists with a positive-direction relation; verify polarity. |
| `QC_DUPLICATE` | warning | Same normalized `relation|subject|object` as an earlier claim; evidence should be merged. |
| `QC_OVERLONG_CLAIM` | warning | Agent claim text longer than 60 words; split it. |
| `QC_SHORT_CLAIM` | warning | Agent claim text shorter than 5 words; may lack subject or object. |
| `QC_COMPOUND_CLAIM` | warning | Claim splits into more than one relation-bearing clause; split and re-cite each part. |
| `QC_EVIDENCE_CONFLICT` | warning | The quote contains negation but the claim text does not, while the relation is positive/forward; assertion and evidence may disagree. |
| `QC_EVIDENCE_FIGURE_TABLE` | warning | Quote cites a `Figure`/`Table` number; the support is cross-figure/table and needs manual confirmation. |
| `QC_SUBJECT_CONFLICT` | warning | Supplied subject shares no content token with the quote or its containing sentence; likely subject confusion or an invented entity. |
| `QC_RELATION_TYPE_REVIEW` | warning | Supplied relation id is the opposite of the cue in the evidence (e.g. quote says "reduced" but id is `INCREASES`); likely relation-type error. |
| `QC_OBJECT_CONFLICT` | warning | Supplied object shares no content token with the quote or its containing sentence; the cited span does not mention the object. |

The last eight rules apply to Agent-supplied claims (they are produced by
`agent_validate.py` and attached to the accepted assertion). `QC_SUBJECT_CONFLICT`,
`QC_OBJECT_CONFLICT` and `QC_RELATION_TYPE_REVIEW` make the validator mark the
claim `needs_repair` before export.

## Confidence score

The score is an additive heuristic in `[0.20, 0.95]`, **not** a calibrated
probability. The exact factors used are written into `confidence.basis`:

| Factor | Delta |
|-|-|
| direct evidence span | +0.15 |
| quantitative value in the span | +0.12 |
| results section | +0.08 |
| abstract section | +0.05 |
| relation category has an explicit cue (effect/causal/comparison/measurement) | +0.06 |
| sentence explicitly attributes the finding to the study | +0.04 |
| hedged language (`may`, `might`, `suggest`, ...) | -0.08 |
| missing subject or object | -0.10 |

Base is 0.45. The basis string is generated from the factors that actually fired,
so a reader can recompute the number.

Agent-supplied claims use a parallel additive basis, also written into
`confidence.basis`: `+0.12` quantitative value in the quote, `+0.08` results
section, `+0.05` abstract, `+0.06` explicit effect/causal/comparison/measurement
category, `+0.04` no quality flags, `-0.10` when any quality flag fired. The
example Agent export shows six distinct scores rather than one fixed value.

## Override gate

`claims_override.json` is accepted claim-by-claim only if:

1. the supplied `quote` is a verbatim substring of the canonical text;
2. either a valid `relation` id is supplied or a controlled cue exists in the
   claim/quote.

The file may be a bare list (legacy) or `{ "mode": "replace"|"augment",
"claims": [...] }`. In `replace` mode the deterministic claims are set aside and
the verified Agent claims (minus duplicate triples) become the assertion set; the
replaced count is recorded. In `augment` mode accepted Agent claims are added to
the deterministic claims. Accepted claims become `NP-OV-*` assertions with
verified offsets, page, section, paragraph and sentence ids. Rejected items are
listed in `override_report.rejected_items` and are never used. Run
`scripts/agent_validate.py` first to see the same checks before export.
