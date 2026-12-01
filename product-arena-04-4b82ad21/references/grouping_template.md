# Grouping and Comparison Template

Reusable skeleton for reviewing or reusing the related-work grouping produced by
the skill. Fill it from `result.json`:
`manuscript.sections.related_work.groups`, `.comparison_table`, and
`citation_coverage`.

## Route block (one per method route)

```
### <route name>
- Grouping basis: <groups[i].basis>
- Works (n): <groups[i].ref_ids>
- Route synthesis: <groups[i].synthesis>   (author synthesis; derived from fields below)
- Pairwise comparisons: <comparison sentences in the draft>
- Common limitation (if any): <shared limitation + citations>
```

## Comparison matrix (one row per reference)

| Ref | Route | Problem | Method route | Data/evaluation | Stated limitation | Complete metadata? |
|---|---|---|---|---|---|---|
| R1 | | | | | | yes/no |

Rules when filling:

- a cell value must come only from the supplied reference metadata;
- if a field is absent, write `not supplied` — never infer it;
- `Complete metadata?` is `items[*].metadata_complete` from `citation_coverage`;
- list missing fields under `items[*].metadata_missing`.

## Coverage summary

Read these from `citation_coverage` after every run:

- `total_references`, `cited_references`, `uncited_references`, `coverage_rate`;
- `year_span` (earliest–latest supplied year) for "recent progress" coverage;
- `routes` and `representative_works` (most recent work per route);
- `orphan_citations` (source markers with no matching reference);
- `metadata_complete_count`.

## Grouping-complete checklist

- [ ] Every supplied reference appears in exactly one route.
- [ ] Every route with ≥2 works has a synthesis and at least one pairwise comparison.
- [ ] Single-work routes state that no within-route comparison is possible.
- [ ] No route mixes works whose only grouping basis is an unsupported guess.
