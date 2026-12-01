# Draft Review Checklist

Use this after running `src/reproduce.py`. Each row points at a field in
`result.json` so the author can confirm the draft independently.

## A. Four connected parts (任务完成度 / 要素完整)

- [ ] `manuscript.sections.background.text` is non-empty and opens with a
      concrete problem, not a generic “recently attracted attention” line.
- [ ] `manuscript.sections.related_work.text` is grouped by method route; check
      `manuscript.sections.related_work.groups[*].basis` for why.
- [ ] `manuscript.sections.research_gap.text` names a gap and says which
      contribution fills it; check `gap_derivation[*].evidence_refs`.
- [ ] `manuscript.sections.contributions.text` lists each contribution with
      `Evidence:` pointing at a supplied figure/table/result.
- [ ] `citation_coverage.items` exists and reports cited / uncited references.

## B. Background is grounded (立得住)

- [ ] The framing sentence cites a supplied gap or reference `problem`, not an
      invented trend claim.
- [ ] Every background sentence appears in `provenance` with a `location`.
- [ ] Uncited background sentences appear in `uncertainty` as
      `uncited_background_claim`.

## C. Related work compares (分得清)

- [ ] Different routes have different `groups[*].route` values.
- [ ] Each group with ≥2 works has explicit comparison sentences (problem,
      method, data/evaluation, limitation).
- [ ] A group with one work says so instead of implying a comparison.
- [ ] `comparison_table` values are `not supplied` where metadata is missing;
      none are invented.

## D. Gap and contributions are evidence-backed (说得实 / 对得上)

- [ ] Each gap has a `basis` and, where possible, `evidence_refs`.
- [ ] Gaps without evidence are in `human_confirmation`, not silently asserted.
- [ ] Each contribution's `evidence_units` is non-empty, or it is flagged in
      `human_confirmation` for the author to link a figure/table/result.
- [ ] No contribution claims a scope the supplied results do not support.

## E. Citations are real and traceable (引用覆盖 / 可核验)

- [ ] `citation_coverage.items[*].metadata_missing` is empty, or each missing
      field is listed in `human_confirmation`.
- [ ] `citation_coverage.orphan_citations` is empty; any entry means a marker had
      no matching reference.
- [ ] No DOI, author, year or venue was added by the pipeline; only supplied
      metadata appears in `manuscript.references`.

## F. Trigger phrases (调用与易用性)

The skill should be selected for: “写引言”, “写 introduction”, “整理相关工作”,
“写 related work”, “补引用”, “核对引用”, “核对贡献”, “derive the gap”,
“align contributions to figures”. If a request is only translation or online
literature search, this skill is the wrong tool and should say so.
