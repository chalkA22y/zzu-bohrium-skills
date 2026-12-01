# Done — nanopub-reading (round 2)

## What this skill does

`nanopub-reading` turns a scientific paper (PDF/TXT/MD) into **atomic,
evidence-bound assertions** in machine-readable JSON. Each assertion carries a
subject, a controlled relation, an object, a verbatim evidence quote, page /
section / paragraph / sentence / character locators, source provenance, quality
flags and an explicit confidence basis.

Round 2 (including a follow-up pass) adds the missing layer: **the executing Agent performs the semantic
decomposition**, while deterministic scripts prepare bounded batches, validate
granularity and enforce a verbatim-quote gate. The deterministic-only output is
still a safe fallback.

## What changed in round 2

1. **Agent decomposition is now a required, budgeted workflow** (was optional):
   `scripts/agent_prep.py` → Agent writes `claims_override.json` →
   `scripts/agent_validate.py` → `src/reproduce.py --overrides`. `SKILL.md`
   spells out all three phases as non-skippable and gives a 64-request budget.
2. **New `scripts/agent_validate.py`**: checks verbatim quotes, relation ids,
   length, single-relation / compound-clause granularity, polarity conflicts and
   figure/table-only support before export.
3. **Richer override gate** in `scripts/nanopub.py`: accepts subject/object/
   qualifiers, resolves page/section/paragraph/sentence locators, supports
   `mode: replace|augment`, deduplicates triples, records `kept`/`duplicates`/
   `pipeline_assertions_replaced`, and recomputes metrics after merging.
4. **New `scripts/compare_runs.py`**: fair same-input comparison harness that
   refuses to report a delta unless case id, document text and source hash match;
   metric definitions are embedded in the output.
5. **New `scripts/robustness_test.py`**: repeat determinism, Markdown with
   figure/table captions, long document, missing metadata, and adversarial
   overrides (conflict, cross-figure, unsupported quote).
6. **New/updated docs**: SKILL 3-phase workflow + budget; field dictionary covers
   `sentence_index`/`paragraph_index`, the override file and `override_report`;
   quality rules add five Agent-claim rules; limits and methods updated.
7. **Fixed Markdown title extraction** (was returning the whole first block).
8. **Follow-up pass:** the Agent example was expanded from 15 to **20 curated
   atomic claims** covering pages 1-4 and 6, so the rubric-named "20 assertion samples"
   deliverable is exactly 20 claims taken from a real `mode: replace` export;
   `references/example_assertions_20.md` was regenerated from that export.
9. **Robustness extended to 14 cases**: added a different-journal style (numbered
   headings, "Results and Discussion"), an unsupported `.docx` input (honest
   `failed`, exit 0), malformed `case.json` and malformed override JSON (both
   non-fatal), content-addressed identity (same bytes/different filename vs.
   changed bytes), duplicate-triple merge, safe degradation of a partially-rejected `replace`
   request, embedded long text in `case.json` with no material file, and an
   unreachable URL material (honest `failed`, exit 0).
10. **Three more rubric-named quality checks**: `QC_RELATION_TYPE_REVIEW`
    (supplied relation is the opposite of the evidence cue), `QC_SUBJECT_CONFLICT`
    and `QC_OBJECT_CONFLICT` (subject/object shares no token with the
    quote/sentence); all make the validator mark `needs_repair`. Also fixed an
    over-broad cue: the noun `treatment` no longer triggers `TREATS`, so
    "Treatment A reduced X" maps to `DECREASES`.
11. **Machine-readable next step**: every result now carries `agent_workflow`
    with `phase2_agent_decomposition`, `required` and, when pending,
    `next_command` + the 64-request budget; `run_log.json` includes it too.
12. Unified the skill version to **1.2.0** across `SKILL.md`/README, `SUMMARY.md`
    and the run record.
13. **Answers are now linked to assertions**: each `question_answers[]` entry
    carries `supporting_assertion_ids` and `has_assertion_support`, and the
    `metrics` include `question_answers_with_assertion_support` (5/5 for both the
    deterministic run and the 20-claim Agent example, which covers pages 1-4/6).
14. **`verify.py` gained support checks**: for every assertion it re-checks that
    the subject/object appear in the quote or containing sentence and that the
    relation cue is not the opposite of the stored relation, and reports a
    `support` block (124/124 relation, 118 subject, 123 object checks pass;
    Agent result 20/20).
15. **Stricter `schema_check.py`**: validates paragraph/sentence index offsets
    and unique ids, answer→assertion references, `agent_workflow`,
    `override_report`, duplicate nanopublication ids and confidence ranges. It
    exposed a real bug: in `replace` mode the question answers still pointed at
    removed deterministic assertion ids; `reproduce.py` now rebuilds answer→
    assertion links against the final assertion set.
16. **Enriched Agent assertions**: accepted overrides now derive `qualifiers`
    (measurements/conditions/organisms) from the claim/context when not supplied,
    compute `attributed_to_study`, and use a transparent additive confidence
    score/basis instead of a fixed 0.5. The 20-claim example now shows 6 distinct
    scores and 7 assertions with qualifiers.
17. Regenerated all evidence, the 20-assertion sample, `RESULTS.md`, `AUDIT.md`,
    and this file.

## Commands actually run (all exit code 0)

```bash
cd /work/out
python3 src/reproduce.py --input-dir examples --case examples/case.json \
  --task examples/task.md --out examples/expected/result.example.json \
  --workdir /tmp/nanopub_final2
python3 scripts/verify.py --result examples/expected/result.example.json \
  --input-dir examples --out evidence/verify_example.json
python3 scripts/schema_check.py --result examples/expected/result.example.json \
  --out evidence/schema_check_example.json
python3 scripts/baseline.py --input-dir examples --case examples/case.json \
  --out evidence/baseline_example.json
python3 scripts/compare.py --skill examples/expected/result.example.json \
  --baseline evidence/baseline_example.json \
  --out evidence/comparison_example.json

python3 scripts/agent_prep.py --result examples/expected/result.example.json \
  --out /tmp/worklist.json
python3 scripts/agent_validate.py --result examples/expected/result.example.json \
  --claims examples/agent/claims_override.example.json --out /tmp/agent_validate.json
python3 src/reproduce.py --input-dir examples --case examples/case.json \
  --task examples/task.md --out /tmp/agent_result.json --workdir /tmp/agent_work \
  --overrides examples/agent/claims_override.example.json
python3 scripts/compare_runs.py --left examples/expected/result.example.json \
  --right /tmp/agent_result.json --left-label skill_auto \
  --right-label skill_plus_agent --out /tmp/cmp_agent.json

python3 scripts/selftest.py
python3 scripts/robustness_test.py
```

A fresh-copy validation also ran from `/tmp/opencode/nanopub_finalcheck4`
(entry point, verifier, schema check, `run_example.sh`, `agent_prep`,
`agent_validate`, `robustness_test`); all exited 0. See
`evidence/fresh_copy_test.json`.

## Measured results (from `evidence/`)

### Deterministic example run

- arXiv:1809.06532v1, 10 pages: `success`, **124 assertions**, 251 sentences,
  69,177 canonical chars, mean claim **23.13** words, max **68**,
  single-relation ratio **1.0**, verbatim quote ratio **1.0**.
- `verify.py`: **pass**, 124/124 quotes + offsets + pages, source SHA-256 and
  text hash reproduced.
- `schema_check.py`: **pass**, 0 errors, 0 warnings; verify `support` checks
  118/118 subject, 123/123 object, 124/124 relation; 5/5 answers linked to
  supporting assertions.

### Agent decomposition pass

- Worklist: **169** candidate sentences → **12** batches →
  **20** total model requests (hard cap 64, `fits: true`); prep makes 0 calls.
- Hand-written **20-claim** example (pages 1-4 and 6): **20 accepted, 0 rejected,
  0 needs_repair**, mean **11.0** words, max **17**, single-relation **1.0**,
  verbatim **1.0**.
- `mode: replace` export: 20 assertions, 124 pipeline assertions replaced;
  `verify.py` **pass** 20/20 (including 20/20 subject/object/relation support
  checks); `schema_check.py` **pass**.

### Fair same-input comparisons

- Naive paragraph baseline vs skill: assertions 4→124, mean words 190.0→23.13,
  S/R/O ratio 0.0→1.0, locatable evidence 0.0→1.0, answers with evidence 0→5,
  locator fields 12→992 (3.0→8.0 per assertion).
- Deterministic skill vs same skill + Agent: assertions 124→20, mean words
  23.13→11.0, max 68→17, over-long claims 2→0; fairness `same_case_id`/
  `same_document_sha256`/`same_source_sha256` all true. The 20-claim example
  covers pages 1-4 and 6, so it has fewer assertions than the full deterministic set;
  `augment` mode preserves deterministic recall if a batch is skipped.

### Reliability and timing

- `selftest.py`: **5/5** (missing, empty, scanned, corrupt, override gate).
- `robustness_test.py`: **14/14** (repeat determinism, Markdown+figures, long
  document 240 sentences, missing metadata, journal-style headings, unsupported
  `.docx` format, malformed case/override JSON, content-addressed identity,
  duplicate-triple merge, safe `replace` degradation, embedded text without a
  file, unreachable URL,
  adversarial overrides incl. relation-type, subject- and object-conflict checks).
- Timing (3 reps): skill median **2.732 s**, baseline **2.348 s**, agent prep
  **0.062 s**, agent validation **0.087 s**; scripts make 0 model requests.

## Package compliance

- **50 files**, about **1.41 MB** total; largest single file **468,550 bytes**
  (`examples/expected/result.example.json`), below the 500 KB limit.
- No `__pycache__`, no `*.pyc`, no symlinks.
- `SKILL.md` is at the package top level.
- No public GitHub repository was created; the placeholder `GITHUB_URL.txt` was
  removed to stay within the 50-file cap, not replaced by a fabricated link.

## Not done / limits

- No official hidden case or platform base-Agent comparison was available here,
  so no platform score or hidden-case result is claimed. The local fair harness
  and ablation are what is provided.
- The 20 Agent claims are a hand-written example, not a model transcript; the
  code paths they exercise are real.
- OCR is detected, not performed.
- Deterministic extraction still has coarse subject spans for some clauses;
  those are marked `indirect` and/or quality-flagged, and the Agent pass is the
  documented path for higher-precision decomposition.
- No public GitHub repository was created.

## ENTRY-FIX

**Phenomenon (reproduced before fixing).** `src/reproduce.py` used
`HERE = dirname(__file__)`, `ROOT = dirname(HERE)`, then
`sys.path.insert(0, ROOT)` and `from scripts import nanopub`. In the development
tree that works, but in the submission layout the entry point is copied to the
bundle top-level `src/` while the skill code lives under `outputs/scripts/`
(mirrored to `results/scripts/`). `ROOT` then contained no `scripts/` and the
process died with `ModuleNotFoundError: No module named 'scripts'` (observed
exit 1 in `/tmp/bsim`).

**Fix (only `src/reproduce.py`; no new files).** Added `_find_scripts_root()`,
which searches for the directory that *contains* the `scripts` package (needed
because the entry uses the package import `from scripts import ...`). Candidate
table, in priority order:

- `SKILL_SCRIPTS` (if set) and its parent;
- `ROOT`, `ROOT/outputs`, `ROOT/results`;
- `HERE`, `HERE/outputs`, `HERE/results`;
- `cwd`, `cwd/outputs`, `cwd/results`;
- up to 4 ancestor levels, each with `anc`, `anc/outputs`, `anc/results`.

The first candidate containing `scripts/__init__.py` is inserted into
`sys.path`; if none is found the script prints every searched `*/scripts` path
to stderr and exits 2 (no silent failure). No other logic was changed.

**Validation exit codes (all after the fix).**

| Layout | Command | Exit |
|-|-|-|
| Development dir `/work/out` | `python3 src/reproduce.py --help` | **0** |
| Development dir `/work/out` | full example run (124 assertions) | **0** |
| Fresh copy `/tmp/opencode/entryfix_fresh` | `python3 src/reproduce.py --help` | **0** |
| Submission layout `/tmp/bsim` (entry at top-level `src/`, code in `outputs/` + `results/`) | `python3 src/reproduce.py --help` | **0** |
| Submission layout `/tmp/bsim` | full example run from top-level entry (124 assertions) | **0** |

Before the fix the `/tmp/bsim` `--help` command returned **1** with
`ModuleNotFoundError`; after the fix it returns **0** and the full run also
returns **0**. No new files were added, nothing was committed, and package file
count remains 50.

## PHASE3

对标 `/work/ref/buct/09-nanopublication` 后，本轮补工程件并修真实论文暴露的 bug；差距与不补理由见 `/work/GAP.md`，真实实跑与人工核对见 `/work/REAL-RUN.md`。

**改了什么**
- 入口 CLI：新增 `--self-test`（实测打印 `SELF-TEST OK 19/19`）、`--version`、`--in`、`--json PATH`、`--timeout SECONDS`；`--strict` 非 success 返回 1；内部异常改一行 `error: internal|timeout: ...` 且 exit 3；重活前先写 `status=partial` 占位结果。
- PDF 引擎诚实性：结果新增顶层 `pdf_engine`；只有 stdlib `minimal` 兜底成功时 `status=partial` 并写 `uncertainties.pdf_engine=degraded`（截断 PDF 实测 2 条断言、partial、engine=minimal）。
- 修真实 bug：`scripts/textseg.py` 缩写占位符改为等长，消除句子偏移错位。BERT 改前 159 条断言、`NP-0004` 引文从 `rful.` 开始；改后 163 条、从 `It obtains ...` 开始。Attention 102 条、RoBERTa 144 条，三篇 `verify` 全 pass。
- 新增一页 `SUMMARY.md` 与一键验收 `verify.sh`（self-test / verify / schema / selftest / robustness，一行一项，exit 0）；为守住 50 文件上限，删除了仅含 `N/A` 的 `GITHUB_URL.txt` 与冗余 `arm_manifest.json`（内容并入 SUMMARY/README）。
- 真实论文：BERT 16 页双栏 163 断言 / 1.475 s；Attention 15 页双栏 102 / 1.362 s；RoBERTa 13 页 144 / 1.649 s；均 `verbatim_quote_ratio=1.0`、verify pass。截断 PDF 为失败用例（partial + minimal + pdf_engine uncertainty）。人工核对 3 条：3/3 引文可回原文/独立 pypdf 重抽命中；其中 BERT `NP-0004` 关系/主体被括号内 `improvement` 误导，RoBERTa `NP-0010` 主体偏粗——如实记为规则法局限，未伪装为正确。

**验证命令（本轮实跑）**
```bash
python3 src/reproduce.py --self-test        # SELF-TEST OK 19/19, exit 0
bash verify.sh                              # self-test/verify/schema/selftest/robustness 全过, exit 0
# 三种布局
cd /work/out && python3 src/reproduce.py --self-test                                  # exit 0
cd /tmp/pkgsim/outputs && python3 src/reproduce.py --self-test && python3 src/reproduce.py --input-dir examples --case examples/case.json --task examples/task.md --out /tmp/pkg_result.json --workdir /tmp/pkg_work  # exit 0 / 0
cd /tmp/bsim && python3 src/reproduce.py --help && python3 src/reproduce.py --self-test && python3 src/reproduce.py --input-dir outputs/examples --case outputs/examples/case.json --task outputs/examples/task.md --out /tmp/bsim_p3.json --workdir /tmp/bsim_p3w  # exit 0 / 0 / 0
# 包规格
find /work/out -type f | wc -l              # 50
```
包规格实测：**50 文件 / 1,412,260 字节 / 最大单文件 468,550 字节**，顶层 `SKILL.md` 存在，脚本与 shell 中无 `/work/out`、`/work/papers`、`C:\`、`E:\` 等本机路径。

**还没做**
- 未在 122 篇真实论文规模上实跑（本轮 3 篇 + 1 个截断失败用例）；未做 TriG 四图、表格单元格/公式编号锚点、DOCX/JATS 输入；自动规则法仍会在长句里选错关系线索（BERT `NP-0004` 已实证），需依 Agent 拆解 + `agent_validate.py` 修正。没有官方隐藏案例或平台分数。

## PHASE4

**改了什么**
- 状态拆分：结果新增 `parse.status`（`ok/partial/failed`）与 `case_status`（`complete/incomplete/blocked/failed`）；占位骨架一律 `case_status=incomplete`。每个合同必填字段解析失败时写入 `missing_information`（`object_not_present` / `not_reported_in_source` / `parse_failed`）并置 `blocked`；只有全部必填字段有值且通过证据/页码/数字/答案检查才置 `complete`。旧 `status` 仅作兼容映射。
- 答案可核验：`question_answers[]` 顶层带 `{page, quote}`；`verification` 实际执行 8 项检查（必填字段、根镜像、页码范围、逐字引用、答案证据、数字溯源、表格一致性、缺失声明）并逐条写 pass/fail + 计数。新增 `document_structure`（标题/作者/摘要/章节树/图题注/表题注/公式号/参考文献/页眉页脚，逐条页码）与 `output_contract_resolution`（按 `field` 解析，未知字段不猜、直接 blocked）；合同字段在结果根上镜像。
- `SKILL.md` 重排为 frontmatter `name`+`description`，正文 `## Workflow`（8 步编号）→ `## Validation`（8 条）→ `## Failure modes`（症状→动作）+ 预算段（900 秒 / 64 次请求）；开头写明逐条读 output contract、用 `field` 作真实 key，不按字段名猜语义。
- 验收用例 `/tmp/p4_contract`：输入可读，合同要求 `["assertions","answers","experimental_group_table"]`；实跑 `parse.status=ok` + `case_status=blocked` + `missing_information[experimental_group_table]`，不是 `status=ok`。示例案例则 `parse.status=ok` + `case_status=complete`。

**验证命令**
```bash
cd /work/out
python3 src/reproduce.py --self-test     # SELF-TEST OK 19/19
bash verify.sh                           # self-test/verify/schema/selftest/robustness 全过
# 三布局：开发树 / /tmp/pkgsim/outputs (+results) / /tmp/bsim  (--help、--self-test、示例运行)
# 包规格：find /work/out -type f | wc -l  => 50
```
包规格：50 文件 / 约 1.41 MB / 最大单文件 468,550 字节；顶层 `SKILL.md` 存在；脚本与 shell 无本机绝对路径。

**全新临时副本 `/tmp/p4fresh` 跑示例案例的真实末尾 15 行输出（reproduce/verify/schema 均 exit 0）**
```text
  "all_quotes_found": true,
  "all_offsets_match": true,
  "all_pages_match": true,
  "verdict": "pass"
}
verify_exit=0
{
  "case_id": "example-1809.06532",
  "assertions": 124,
  "question_answers": 5,
  "errors": [],
  "warnings": [],
  "verdict": "pass"
}
schema_exit=0
```

**还没做**
- 表格类答案本轮为 0，因此 `table_alignment` 诚实记为 not applicable，没有伪造表格；
- 公式编号只做保守行匹配，示例论文检出 0 条；
- 没有官方隐藏案例/平台分数；规则法在长句里仍可能选错关系（见 `REAL-RUN.md`），需 Agent 拆解修正。
