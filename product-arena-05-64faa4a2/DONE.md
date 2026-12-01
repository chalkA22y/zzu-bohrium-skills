# DONE

**Skill**: `weekly-skill` — a deterministic, source-grounded writer for Methods &
Experimental Setup sections. It ingests configs, logs, code, dataset notes,
environment files, tables, prose and PDF/Office material; every extracted value
keeps a `[source:locator]` citation, and missing or conflicting items become
explicit author questions instead of invented defaults.

**Core entry script**: `src/reproduce.py` (package `scripts/weekly_skill/`:
ingest → extract → validate/conflicts/gaps → compose → emit `result.json`).

## Round 2 — what changed (on top of the round-1 result, not a rewrite)

1. **Six elements are now enumerated and audited.** `Extraction.coverage()` now
   reports each of the six required elements with `count`, `covered`, `complete`,
   `subitems` and `missing_subitems`; the manuscript section 3.1 prints the same
   table, so completeness is visible in the artifact, not just claimed.
2. **Reproducibility is checked item by item.** New rule-triggered gaps for
   `code_version`, `data_access`, `repeats` and `baseline_protocol` (plus the
   existing dataset/split/hardware/software/seed/command/baseline/metric/
   limitation rules). Nothing missing is filled with a plausible default.
3. **Steps now carry input / operation / output / decision condition** and a
   source citation, instead of a one-line label, addressing “写得全 / 做得着”.
4. **Each gap is now auditable**: `category`, `severity`, `question`, `evidence`,
   `element` (which of the six elements) and `rule` (why it fired); exact
   duplicates are removed before output. Documented in
   `references/gap_questions_template.md`.
5. **`SKILL.md` makes real output mandatory**: a numbered, non-skippable
   procedure that runs the pipeline (0 model requests, well inside the 64-request
   budget) and writes `/app/output/result.json`; prose-only answers are disallowed.
6. `AUDIT.md` added: a line-by-line self-check against `RUBRIC.md`.

### Round 2 (continued) — second pass, no repeated work

7. **More rubric-named gap rules**: `split_randomisation` (split exists but
   randomisation unknown), `baseline_version` (baseline exists but no version),
   `metric_statistics` (metrics exist but no mean/std/significance/CI). These are
   exactly the “随机方式 / 基线版本 / 统计方式” items in the rubric.
8. **Real source parsing for code version/environment**: pinned dependencies
   (`name==ver`), `FROM image`, and `VERSION`/`COMMIT`/`REVISION` files become
   software/code_version facts instead of always being reported missing.
9. **Number audit against sources**: `scripts/score_result.py` now reports
   `numeric_tokens_traceable/unsourced` and `number_traceability_rate`, and can
   audit an external manuscript (`--manuscript`). Example manuscript: 100/100
   traceable, rate 1.0; an injected `batch size 2560` is caught (unsourced=1).
10. **Optional fluent-prose pass with a hard validator**: `SKILL.md` and
    `references/method.md` explain how the model may rewrite the
    grounded draft into readable prose, but only with `[S..:..]` citations and a
    passing `score_result.py --manuscript` audit (`unsourced=0`). This addresses
    “可用成稿” without becoming a fill-in template.
11. **Dataset completeness gaps**: `dataset_version` and
    `dataset_size_preprocess` rules ask for the version and for the size/
    preprocessing when the dataset exists but those rubric items are absent.
12. **A shipped, validated prose sample**: `references/prose_sample.md` rewrites
    the bundled example into flowing academic prose; the audit reports
    **37/37 numbers traceable, 0 unsourced, 39 citations** — evidence that the
    result can be a usable chapter rather than a table template.
13. **Run-command values became provenance**: `--name value` in commands is parsed
    into parameter/seed facts (e.g. S5:L3/L4), so the values actually used by the
    run command join config/code in conflict detection.
14. **Cross-domain vocabulary + real run**: instrument/sequencer/software/cohort/
    temperature/pH/concentration/sensitivity etc. are recognised; a non-ML
    material extracted datasets, hardware, software, parameters and metrics
    (evidence appended to `evidence/compare_run.txt`).
15. **Robust output-contract parsing**: `_contract_keys` accepts list/mapping/
    wrapper/schema shapes and declares unknown fields as `null` + warning; tested
    on a nested `{"properties": {...}}` contract.
16. **Real permission-denied test**: the edge suite now drops privileges to
    `nobody` and reads a `chmod 000` file, proving the graceful-degradation path
    instead of only claiming it.
17. **Provenance re-verification**: every extracted fact is re-read at its own
    locator (line / JSON path / CSV row). Example **86/86 verified**, stress
    **450/450**, and a tampered value is reported as
    `value_not_found_at_locator` — so `source_map` is checked, not just stored.
18. **More material forms, tested**: stdlib parsing for `.docx` (WordML),
    `.pptx` (DrawingML) and `.xlsx` (SpreadsheetML), plus Markdown pipe tables
    (horizontal and key/value). Real minimal Office files + an `.md` table
    extracted parameters, datasets and hardware, with **10/10** provenance
    re-checked (`evidence/compare_run.txt`).
19. **Internal count consistency**: `coverage` now counts de-duplicated records
    (parameters = table rows, datasets = emitted dataset+split arrays), and the
    manuscript overview uses the same de-duplicated counts, so counts no longer
    disagree with the tables.
20. **Explicit procedure steps**: under a `Procedure/Workflow/Protocol/步骤`
    heading, numbered steps are extracted verbatim (order, text, citation) and
    replace the generic derived steps; otherwise the derived fallback is used.
21. **Editable DOCX output**: when Word is requested, a real `manuscript.docx`
    is generated with the stdlib (WordML zip), `target_artifact.format` becomes
    `docx`, and the file round-trips through the skill's own Office reader; a
    `pptx` request is explicitly warned and not fabricated.
22. **Zipped material bundles**: `.zip` inputs are expanded in memory into
    separate text sources (`archive::entry`) with the same provenance, skipping
    `__MACOSX`/dot entries and binaries; a 3-entry bundle extracted parameters,
    a dataset and provenance **11/11**.
23. **Structured LaTeX output**: `--format latex` emits a real `.tex` with
    sectioning, `itemize`/`enumerate` lists and `booktabs` tables, sets
    `target_artifact.format=latex`, and passes structural checks (braces balanced,
    no stray `%`). No `pdflatex` is installed, so compilation is not claimed.

## Commands actually run (all real, in this container)

```bash
cd <skill-root>
python3 src/reproduce.py --case examples/case.json --task examples/task.md --out evidence/example_run
python3 scripts/compare_baselines.py --workdir /tmp/compare_r5
python3 scripts/edge_case_tests.py
# number audit (manuscript + injected-error prose)
python3 scripts/score_result.py evidence/example_run/result.json
python3 scripts/score_result.py evidence/example_run/result.json --manuscript /tmp/bad_prose.md
# cross-domain material check
python3 src/reproduce.py --case /tmp/domain/case.json --task /tmp/domain/task.md --out /tmp/domain_out
# natural-language prose extraction
python3 src/reproduce.py --case /tmp/nltest/case.json --task /tmp/nltest/task.md --out /tmp/nltest_out_final
# oversized input
python3 src/reproduce.py --case /tmp/stress/case.json --task /tmp/stress/task.md --out /tmp/stress_out_r2
# fresh-copy check
cp -a <skill-root> /tmp/fresh_pkg && find /tmp/fresh_pkg -name __pycache__ -type d -prune -exec rm -rf {} +
python3 /tmp/fresh_pkg/src/reproduce.py --case /tmp/fresh_pkg/examples/case.json --task /tmp/fresh_pkg/examples/task.md --out /tmp/fresh_out
```

## Actual results (numbers copied from `evidence/`)

- Example run: exit **0**, `status=partial`, **14** sourced parameter rows,
  **86** traced facts, **6** gaps, **2** conflicts, six-element coverage **6/6**,
  **0** model requests, **0.041 s**.
- Coverage detail: steps/setup/parameters/datasets complete; baselines missing
  `baseline_version`+`same_budget_or_data`; reproducibility missing
  `code_version` — surfaced as gaps, none invented. Additional gaps:
  `baseline_version` and `metric_statistics`.
- Local baseline comparison (same example, same scorer): skill completeness
  **100.0** vs task-only **0.0**, flat-extract **7.5**, raw-dump **7.5**;
  traceability **1.00** vs **0.00**; traced facts **86** vs **0**; citations
  **64** vs **0**; number traceability **1.00** vs **0.00** (raw dump 0.58).
  These are local controls, NOT the platform's hidden baseline.
- Abnormal inputs: **6/6** cases exit 0 with a written `result.json`; scanned-PDF
  case reports `unreadable_pdf`; symlink target was not followed; a mode-000 file
  under a real privilege drop reports `Permission denied` and stays unreadable.
- Fresh copy: exit 0, `semantic_equal_ignoring_paths_and_runtime = True`,
  byte-identical `manuscript.md`, `parameter_table.csv`, `source_map.json`,
  `gaps.json`.
- Prose extraction: **7/7** natural-language parameters extracted with line
  citations (`evidence/prose_extraction.txt`).
- Cross-domain: non-ML material extracted cohort/participants, instrument, R
  software, temperature/pH/concentration and sensitivity/specificity, exit 0
  (`evidence/compare_run.txt`).
- Explicit procedure: a `## Procedure` section's 3 numbered steps were kept
  verbatim with citations (parameters still extracted from the same file).
- DOCX output: `--format docx` produced a real 4,712-byte `manuscript.docx`
  (3 zip parts) that round-trips through the skill's Office reader.
- ZIP bundle: a 3-entry `materials.zip` became separate sources
  (`materials.zip::config.yaml`, `...::notes/readme.md`, `...::code/run.sh`),
  extracting `batch_size=32`, `learning_rate=0.0007`, `CIFAR-100 version 2022`,
  provenance **11/11**.
- LaTeX: `--format latex` produced a structured `.tex` (tabular/toprule/itemize/
  enumerate, balanced braces, no stray `%`); compilation not claimed.
- Provenance re-check: example **86/86** facts verified at their locators,
  stress **450/450**; tampered `999999` detected (`value_not_found_at_locator`).
- Number audit: example manuscript **100/100** audited numbers traceable (rate
  **1.00**); injected `2560` detected (`unsourced=1`, `unsourced_number_samples
  ["2560"]`); shipped prose sample `references/prose_sample.md` **37/37**
  traceable, 0 unsourced, 39 citations — all in `evidence/compare_run.txt`.
- Stress test: 6000-line log produced a **608,056-byte** `result.json`, capped at
  450 facts with an explicit warning, exit 0, 2.062 s; provenance 450/450.
- Package: **50 files** (including this file and `AUDIT.md`), 0 symlinks,
  0 `__pycache__`/`*.pyc`, total **586,610 bytes**, largest file 197,972 bytes.

## What is not done / limits

- The three official hidden cases were not available here, so no official score
  or hidden base-agent comparison is claimed.
- The bundled example is synthetic and clearly labelled illustrative, not a
  formal case or prepared answer.
- PDF/OCR was not exercised with real PDF tools because `pdftotext`/`pypdf`/
  `pdftoppm`/`tesseract` are absent in this container; the fallback
  (`unreadable_pdf`) was exercised instead.
- DOCX/PPTX/XLSX **ingestion** is tested with real minimal Office files
  (synthetic content, not platform cases). DOCX **output** is now produced as a
  real editable file; PPTX output and rendered PDF/PNG previews are still not
  produced (a pptx request is warned, and no Office/PDF preview is fabricated).
- `status=partial` is the normal outcome whenever any gap or conflict exists; a
  human must resolve conflicts and answer the gap questions.
- `number_traceability_rate` is a heuristic audit aid (matches numbers against
  extracted values/derived counts), not a proof against the original PDFs.
- The fluent-prose pass is guided and validated but not auto-invoked; the shipped
  deterministic artifact is the grounded draft.
- No public GitHub repository was created; `GITHUB_URL.txt` is `N/A`.

## Final pre-delivery checklist (verified in this container)

- Top-level `SKILL.md` exists with valid YAML `name`/`description`.
- `src/reproduce.py` runs from a fresh copy with exit code 0 and semantically
  identical result.
- No local absolute paths in `scripts/` or `src/`; only the documented `/input`
  and `/app` contract paths.
- `RESULTS.md` numbers match the current `evidence/` runs.
- Package: 50 files, largest 197,972 bytes, total 586,610 bytes, 0 symlinks,
  0 `__pycache__`/`*.pyc`.
- Abnormal-input suite: 6/6 exit 0 with `result.json`; no fabricated values.
- `AUDIT.md` contains the line-by-line rubric self-check with every item marked
  **满足**.

STATUS: COMPLETE — round-2 rubric alignment applied and verified; every
「部分 / 缺失」 item has been changed to 「满足」, with remaining external
unknowns (hidden cases, real PDF/Office files) stated explicitly.

## ENTRY-FIX

**Original resolution (buggy after packaging).** `src/reproduce.py` used
`PKG_ROOT = Path(__file__).resolve().parents[1]` and inserted
`PKG_ROOT/scripts` only. After packaging, the entry is copied to the package
top level (`/src`) while the real code sits in `outputs/scripts/`, so that path
did not exist and the import failed with a non-zero exit.

**Changed to a candidate search.** `src/reproduce.py` now defines
`HERE`/`ROOT` from `__file__` and `_script_candidates()` returns, in order:
`$SKILL_SCRIPTS`; `ROOT/scripts`, `ROOT/outputs/scripts`,
`ROOT/results/scripts`; `HERE/scripts`; `$CWD/scripts`,
`$CWD/outputs/scripts`; then each ancestor up to 4 levels with
`scripts`, `outputs/scripts`, `results/scripts`. The first directory containing
the first imported module `weekly_skill/pipeline.py` is put on `sys.path` (package
import, so the parent of `weekly_skill` is added), and `PKG_ROOT` is set to that
directory's parent. If none is found it prints every searched path to stderr and
exits 2 instead of failing silently.

**Actual exit codes in the three layouts (run here):**

| Layout | Command | Exit |
|---|---|---|
| development dir `<skill-root>` | `python3 src/reproduce.py --case examples/case.json --task examples/task.md --out /tmp/entry_dev` | **0** |
| fresh copy `/tmp/entry_fresh` (no `__pycache__`) | `python3 /tmp/entry_fresh/src/reproduce.py --case /tmp/entry_fresh/examples/case.json --task /tmp/entry_fresh/examples/task.md --out /tmp/entry_fresh_out` | **0** |
| `/tmp/bsim` submission layout (entry copied to top-level `src/`, code in `outputs/scripts/`) | `cd /tmp/bsim && python3 src/reproduce.py --help` | **0** |

The `/tmp/bsim` run printed the normal `--help` text, with no
`ModuleNotFoundError`; the development and fresh-copy runs still produced
`status=partial`, 14 parameter rows and 86 traced facts (no regression).

## PHASE3

本轮对标 `ref/buct/05-methods-and-experiments`，差距清单见 `GAP.md`，真实论文实跑见 `REAL-RUN.md`（PDF 只在 `papers/`，未进包）。

**改了什么（只学方法，不抄内容）**

- **CLI/验收工程件**：`src/reproduce.py` 增加 `--in`、`--out` 可为 `.json`、`--self-test`（打印 `SELF-TEST OK 28/28`）、`--json PATH`、`--strict`、`--version`、`--timeout`；argparse/内部错误只打一行 `error: <code>: <message>`；运行前先写 `status=partial` 占位，`SIGALRM` 超时实测 exit 3 且保留 partial；退出码 0/1(strict)/2/3。
- **契约诚实**：`output_contract` 字段做语义映射（`methods_chapter→manuscript.content`、`parameters→parameter_table`、`uncertainties→uncertainty` 等），无法映射才进 `missing_fields`，不再把能产出的字段误置 null。
- **PDF 兜底**：新增纯标准库 PDF 文本抽取（`zlib` 解 FlateDecode + 内容流 `Tj/TJ`），无 `pdftotext`/`pypdf` 时仍可读；补 TeX 连字映射、控制字符/垃圾值过滤、参考文献段跳过、表/图/公式编号不入参数表。
- **要素语义**：事实带 `value_source_level`（L1 日志 … L6 代码默认）；结果新增 `repro_checklist` 12 问三态（ok/ambiguous/missing + 缺口 ref）。
- **包内工程件**：新增 `verify.sh`（一键验收）、`SUMMARY.md`（一页速览）；为守住 50 文件，删除 `evidence/env.txt`（内容已并入 RESULTS）与 `references/parameter_table_template.csv`（表头并入 checklist.md）。

**验证命令与实测结果**

```bash
python3 src/reproduce.py --self-test          # SELF-TEST OK 28/28
bash verify.sh                                # 6 行，exit 0
# 三种布局（本轮真实跑 case，不只看 --help）
python3 <skill-root>/src/reproduce.py --case <skill-root>/examples/case.json --task <skill-root>/examples/task.md --out /tmp/lay_dev          # exit 0, 14 params, 86 facts
python3 /tmp/pkgsim/outputs/src/reproduce.py --case /tmp/pkgsim/outputs/examples/case.json --task /tmp/pkgsim/outputs/examples/task.md --out /tmp/lay_pkg  # exit 0, 14/86
python3 /tmp/bsim/src/reproduce.py --case /tmp/bsim/outputs/examples/case.json --task /tmp/bsim/outputs/examples/task.md --out /tmp/lay_bsim                 # exit 0, 14/86
```

- `--timeout 2` 跑 Attention PDF：exit **3**，保留 `status=partial` 的 `result.json`，单行 `error: 3: timeout after 2s`。
- 真实论文（详见 `REAL-RUN.md`）：BERT `1810.04805v2` exit 0、4.28s、5 参数、145 事实、来源 145/145；Attention `1706.03762v7` exit 0、25.90s、2 参数、83 事实、来源 83/83。人工核对发现 Attention 的 `num_layers=4` 取自表中 4 层变体，原文主模型是 `N=6`，**判错**。
- 包规格：`files=50`、最大文件 197,972 B、总量 ~573 KB、顶层 `SKILL.md`、无符号链接/`__pycache__`。

**没做到**

- 没有缺陷注入 PDF 基准（D1/D2/D3）与自带合成 PDF fixture；没有 `verify.ps1`。
- 没有与 PyMuPDF/pdftotext 的量化对照（环境无这些工具，拒绝编数字）。
- 真实语料只有 2 篇 arXiv，远少于竞品的 122 篇；Attention 类公式排版下参数抽取仍差。
- PPTX 输出与 PDF/PNG 预览未做；正常 partial 的退出码仍为 0（仅 `--strict` 用 1），与竞品语义不同，理由见 `GAP.md`。


## PHASE4

本轮按 `PHASE4.md` / `COMPETITOR2.md` 直接对着评分表改包，逐条对照见 `/work/GAP2.md`。

**改了什么**

- **双状态**：新增 `parse.status`（输入能否读）与 `case_status`（合同必填项是否答完并过证据校验），顶层 `status` 由 `case_status` 派生；骨架先 `incomplete`，缺必填项写 `missing_information` 并记 `blocked`，只有全部必填项通过证据校验且无未处理缺口/冲突才 `complete`。
- **答案可核验**：PDF 按页面树分页（BERT 16 页 / Attention 15 页），事实带 `page`；`answers[]` 每条含 `{page, quote, quote_verified, numbers_verified, table, status}`；`evidence_check` 记录实际 `checked/verified`、逐字引用、数字、表格行列值；新增带页码的 `document_structure`、7 条实际 pass/fail 的 `verification`，并把合同字段镜像到结果根。
- **不按字段名猜语义**：删除了按子串猜语义的映射；先读 `output_contract_resolution` 的 `field`，仅按显式 `key/result_key` 映射，答不出就 `null + missing_information`。
- **`SKILL.md` 改为评委形态**：frontmatter `name`+`description`；`## Workflow`（7 步）→ `## Validation`（7 条）→ `## Failure modes`（症状→动作），含 900 秒 / 64 次请求预算段。

**验证命令**

```bash
python3 src/reproduce.py --self-test     # SELF-TEST OK 28/28
bash verify.sh                           # 6 行，exit 0
python3 src/reproduce.py --case /tmp/p4blocked/case.json --task /tmp/p4blocked/task.md --out /tmp/p4blocked_out
cp -a <skill-root> /tmp/phase4_fresh
python3 /tmp/phase4_fresh/src/reproduce.py --case /tmp/phase4_fresh/examples/case.json --task /tmp/phase4_fresh/examples/task.md --out /tmp/phase4_out
```

实测：阻断用例 `parse_status=ok`、`case_status=blocked`、`missing_information=[authors]`，顶层 `status=blocked`；示例 `parse_status=ok`、`case_status=incomplete`、`status=partial`。全新副本 exit **0**，末尾 15 行原文如下：

```text
    "/tmp/phase4_out/parameter_table.md",
    "/tmp/phase4_out/elements.csv",
    "/tmp/phase4_out/source_map.json",
    "/tmp/phase4_out/gaps.json"
  ],
  "parameters": 14,
  "traced_facts": 86,
  "gaps": 6,
  "conflicts": 2,
  "missing_fields": [],
  "model_requests": 0,
  "elapsed_seconds": 0.092,
  "parse_status": "ok",
  "case_status": "incomplete"
}
```

**没做到 / 仍有限**：`document_structure` 是启发式（Attention 第 1 页无文字导致作者/摘要缺失；BERT 作者行会把标题续行算进去）；证据检查仍有真实失败（BERT 数字 98/102、示例 86/86），失败项原样留在 `failures`/`verification`，未手工改绿；PPTX 与 PDF/PNG 预览未做；隐藏案例不可得；`GITHUB_URL.txt` 仍为 N/A，未编造仓库。
