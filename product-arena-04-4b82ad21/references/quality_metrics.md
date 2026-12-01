# Quality Metrics

Metrics are computed by `scripts/metrics.py` from any `result.json`, and are
written under `result.metrics`. They measure structure and verifiability, not
literary quality.

| Metric | Definition |
|-|-|
| `sections_present` | count of the four required section objects |
| `sections_nonempty` | sections whose text is not empty and not a labelled placeholder |
| `claim_count` | manuscript claims across the four sections |
| `claims_with_citation` | claims carrying at least one reference id |
| `citation_binding_rate` | claims_with_citation / claim_count |
| `provenance_rows` | provenance rows emitted |
| `provenance_coverage` | claims with a provenance row / all claims |
| `reference_count` | supplied references |
| `cited_reference_count` | references cited in the manuscript |
| `reference_coverage` | cited / supplied |
| `gap_count` | gap items |
| `gaps_with_evidence` | gaps with at least one evidence reference |
| `gap_evidence_rate` | gaps_with_evidence / gap_count |
| `contribution_count` | contribution items |
| `contributions_with_evidence` | contributions matched to a figure/table/result |
| `contribution_alignment_rate` | contributions_with_evidence / contribution_count |
| `uncertainty_items` | explicit uncertainty records |
| `anomaly_items` | anomalies such as unreadable files or orphan markers |
| `has_change_log` | whether a change log exists |

## Reproduce the comparison

```bash
# offline structural gain vs the bundled naive proxy
python3 scripts/compare.py \
  --case examples/example_case/case.json \
  --task examples/example_case/task.md \
  --out /tmp/compare

# true fair comparison: score the platform base-Agent result.json with the
# same metric function on the same input
python3 scripts/compare.py \
  --case examples/example_case/case.json \
  --baseline-json /path/to/base_agent_result.json \
  --out /tmp/fair_compare
```

Both modes write `comparison.json` / `comparison.md` with baseline, skill and
delta values, and record the metric definitions used.

**Important:** without `--baseline-json`, the baseline is a naive concatenation
proxy, not an LLM and not the platform's base Agent. It exists to make the
*structural* gain reproducible offline. With `--baseline-json`, the platform's
real base-Agent output is scored by the exact same `compute_metrics` function, so
the delta is a fair, case-independent comparison on any case.

## Coverage summary fields

`citation_coverage` additionally exposes `year_span` (earliest–latest supplied
year), `routes`, `representative_works` (most recent work per route) and
`metadata_complete_count`. These make "key works / recent progress" coverage
auditable and are read directly from supplied metadata.

## Format compliance

`result.format_compliance` reports `word_count`, `char_count`,
`section_word_counts`, `max_words` and `within_word_limit`. Over-limit drafts are
marked `partial` and listed in `anomalies`; they are never silently truncated.

## Reference metadata quality

`result.reference_quality` reports `issue_count` and per-reference `issues` for
DOI format, duplicate DOI, duplicate title/year, non-numeric year, implausible
year and missing core fields. `issue_count > 0` downgrades the run to `partial`.

## Efficiency metrics

From a real run (`evidence/example_run/timing.txt`): elapsed seconds and peak
child RSS are measured by the wrapper. The pipeline issues **0 model requests**
and uses only the standard library, which is the reproducible resource-cost
definition used for the efficiency-gain item.
