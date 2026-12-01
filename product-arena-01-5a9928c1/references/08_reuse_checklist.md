# Reuse checklist: run this skill on a new paper or discipline

This is the portable "题集与评分表" that lets someone else reuse the skill
without asking the author anything. Everything below maps to a real field in
`result.json`, so it can be checked mechanically.

## 1. Prepare the case

```
my_case/
  case.json          # {"case_id": "...", "material": "paper.pdf",
                     #  "language": "en->zh", "questions": [...] (optional)}
  paper.pdf          # or .txt/.md/.tex; referenced by path
  glossary.tsv       # optional; see template below
```

Glossary template (tab-separated; `|` allows several accepted targets):

```
# source term<TAB>target term
glucose uptake	葡萄糖摄取
in vitro	体外
transporter	转运蛋白|转运体
```

An inline `case.glossary` object or list works too, so no file is required.

## 2. Run the mandatory loop

```bash
python3 src/reproduce.py --case my_case/case.json --out my_case/out/result.json \
        --batches my_case/work/batches
# translate each batch_NN.md -> batch_NN.translations.json (keep ⟦Txxxx⟧)
python3 src/reproduce.py --case my_case/case.json --out my_case/out/result.json \
        --translations-dir my_case/work/batches [--answers answers.json]
```

## 3. Acceptance checklist (self-scoring table)

Read `result.json` and check each row. Thresholds are the ones this skill is
designed to hit on a correctly run case; any failing row names the paragraphs
to fix in `manual_review`.

| # | rubric dimension | field to check | pass threshold | if it fails |
|-|-|-|-|-|
| 1 | 实际效果·完成度 | `status` | `success` | translate the missing batches listed in `completeness.missing` |
| 2 | 实际效果·完整性 | `completeness.kind_coverage` | every kind `translated == total` | translate captions/table_header/table_row/equation segments |
| 3 | 实际效果·可核验 | `traceability.coverage_rate` | `1.0` | add page/char/sentence/basis (pipeline does this automatically) |
| 4 | 术语稳 | `terminology.consistency_rate` | `1.0` | fix `terminology.violations[term]` paragraphs |
| 5 | 关系准 | `numbers/citations/relations.preservation_rate` | `1.0` | fix `manual_review` items (`number_missing`, `citation_missing`, `*_dropped`) |
| 6 | 公式/引用保护 | `tokens.preservation_rate` | `1.0` | re-copy sentinels in the flagged paragraphs |
| 7 | 未译标注 | `verification.untranslated_marked` | `[]` | translate or explicitly keep `[UNTRANSLATED]` and accept the flag |
| 8 | 人工复核 | `verification.manual_review_count` | `0` | fix each listed item; re-run assemble only |
| 9 | 问答（若有） | `questions[].answered` | all `true`, `evidence.paragraphs` non-empty | answer from the retrieved paragraphs, do not guess |
| 10 | 效率 | `efficiency.deterministic_model_requests` | `0` | expected; the deterministic layer never calls a model |
| 11 | 请求预算 | `batches_index.json.request_budget_ok` | `true` | lower `--max-batches`? no — the cap auto-widens; check batch count |
| 12 | 长文 | `completeness.completeness_rate` on a long run | `1.0` | see `evidence/11_longdoc.txt` for the 40-page stress pattern |

When rows 1–9 pass, the result is complete, consistent and traceable. Rows 10–12
are the efficiency/budget/generalisation checks.

## 4. Adapt to a new discipline

1. Seed the glossary with 10–30 domain terms (the file format above).
2. Confirm the auto-proposed `glossary.candidates` and add the accepted targets.
3. Run the loop; fix only what `manual_review[]` names.
4. If the discipline has special notation (e.g. `\ce{}` chemistry, `\SI{}{}`
   units), add a regex to `scripts/protect.py` and a case in `selftest.py`.
5. Re-run `python3 scripts/selftest.py` and `python3 examples/run_comparison.py`,
   then refresh `evidence/`. No build step and no third-party packages.

## 5. What is reusable as-is

* `scripts/` — extraction, segmentation, glossary lock, protection, verification,
  batching, Q&A retrieval (zero third-party dependencies).
* `references/` — segmentation rules, glossary format, token protection,
  verification metrics, output contract, robustness, gain protocol, this file.
* `examples/` — runnable synthetic case (prose + caption + table + equation) and
  a baseline-vs-skill comparison; clearly labelled **not** an official case.
* `evidence/` — real logs with the numbers quoted in `RESULTS.md`.

## 6. Known boundaries (do not over-claim)

Two-column reading order depends on the available PDF backend; image-only tables
or formulas need OCR/manual transcription; relation checks are cue-based
screening, not formal proof. These boundaries are stated in `README.md` and
`references/06_robustness.md`.
