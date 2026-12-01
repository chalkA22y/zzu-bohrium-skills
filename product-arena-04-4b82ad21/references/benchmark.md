# Reproducible Benchmark and Task Set

This is a small, public, **synthetic** benchmark for the skill. It is not a set of
official answers and it is not the platform's hidden cases. Its purpose is to let
anyone recompute the same structural numbers and reuse the task patterns.

## Task set (trigger prompts)

Each prompt should select this skill; the expected result shape is the same.

| id | Prompt | Main check |
|---|---|---|
| T1 | “写引言和 related work，只用我给的材料和文献” | four sections + provenance |
| T2 | “整理相关工作，按方法路线分组比较” | `groups[*].route` / `basis` / comparison sentences |
| T3 | “从这些文献的局限里推研究空白” | `gap_derivation[*].basis` / `evidence_refs` |
| T4 | “核对贡献是否对得上图表和结果” | `contribution_alignment[*].evidence_details` |
| T5 | “帮我补引用并核对引用元数据” | `citation_coverage.items[*].metadata_missing` / orphan markers |

## Public cases

| case | path | expected status | expected shape |
|---|---|---|---|
| normal | `examples/example_case/case.json` | `ok` | 4/4 non-empty sections, full reference coverage |
| empty | `examples/edge_case/case.json` | `partial` | placeholders + material gaps, no invented refs |

Run:

```bash
python3 src/reproduce.py --case examples/example_case/case.json \
  --task examples/example_case/task.md --out /tmp/bench_normal
python3 src/reproduce.py --case examples/edge_case/case.json \
  --task examples/example_case/task.md --out /tmp/bench_empty
```

## Scoring protocol

`scripts/metrics.py` computes every number from a `result.json`; definitions live
in `references/quality_metrics.md`. To compare two conditions on the **same**
input, score both `result.json` files with the same function:

```bash
python3 scripts/compare.py \
  --case examples/example_case/case.json \
  --task examples/example_case/task.md \
  --baseline-json /path/to/base_agent_result.json \
  --out /tmp/bench_compare
```

The output `comparison.json` / `comparison.md` contains baseline, skill and delta
for each metric. On the platform's hidden cases the same command can be used with
the platform-produced base-Agent result, so the reported gain is reproducible and
not an author estimate.

## Failure-analysis log (what the naive path misses)

`scripts/baseline.py` is a naive-concatenation proxy. On the public normal case it
scores `0` provenance rows, `0` citation binding, `0` reference coverage, `0`
evidence-backed gaps and `0` aligned contributions, while still emitting four
generic sections. See `evidence/compare_run/comparison.md`. This isolates the
failures the skill is built to fix:

- citations not bound to specific claims;
- works listed but not grouped/compared;
- gaps asserted without a cited basis;
- contributions not linked to a figure/table/result.

The skill's mechanisms for each failure are documented in
`references/methodology.md`, and the boundary cases are in
`references/failure_modes.md`.
