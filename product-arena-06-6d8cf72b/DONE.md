# DONE（第二轮，v1.1.0）

这个技能做什么：读取给定论文（PDF/TXT/MD/DOCX/HTML），保留页码、按论文自身标题切分章节（保留 `number`/`level`/`parent_id` 层级），抽取研究问题/数据/方法/结果/结论/限制六个字段**以及结论成立的前提条件 `preconditions`**，捕获 Figure/Table/图/表题注，生成每条都能逐字回到原文块、且章节/页码/段落/字符偏移都能被独立复核的锚点，并显式区分机器可判定与需人工确认的部分，写出 `result.json` 与可审计的 `extraction.json`。

核心脚本：`scripts/papertool.py` 确定性管线；真实入口 `src/reproduce.py`。

## 这一轮改了什么（在第一轮成果上增量修改）

1. **六要素完整性**：新增 `preconditions` 字段，专门记录"让结论成立的前提条件"（depends on / only if / in this setting / bundled / cannot be generalized；中文 前提/依赖/推广）。示例中命中 Discussion 的 "the mechanism may depend on ... because the two features were bundled in one condition"。
2. **字段正确性**：加入负向线索，去掉"枚举字段名的句子"和版权/许可模板句被误当成研究问题的假阳性；加入 `LOC_GATE` 按章节约束（研究问题/结论/发现），但若约束会把字段清空则回退到最佳线索，保证完整性不被静默牺牲。另加局限/数据/方法负向线索，避免把 "generalizes well" 正面结论误记为局限、把 "N = 6 layers" 当样本、把 "achieves 28.4 BLEU" 当方法；真实论文 data 改为 WMT 数据集句。
3. **锚点准确性**：`validate.py` 现在不只校验 quote 逐字存在，还校验 page/section/section_id/paragraph 与所引 block 一致、`char_start:char_end` 切片等于 quote；新增 `--spot-check N` 输出抽样供人工回读。真实论文抽检发现并修复了第一轮把 §3.5 方法句当研究问题的语义错位。
4. **双栏错序**：PyMuPDF 改为按 bbox 列检测后列优先重排；`pdftotext` 去掉会导致双栏逐行交错的 `-layout`。用生成的 2 页双栏 PDF 实测章节顺序正确。
5. **异常处置更完整**：新增加密 PDF 识别（`/Encrypt` + 无文本 → `uncertainty.kind=encrypted`，不绕过权限）；新增**图表公式缺失**处置：正文引用了但无题注的图表记入 `missing_figures_tables`，公式引用记入 `formula_not_parsed`（真实论文标出 Figure 2–5 缺题注，公式样例标出 6 处公式）；补测空白、损坏、空目录、DOCX、HTML、TXT、61 kB 长文、中文论文，均退出码 0。
6. **用得上**：`query.py --result` 可直接检索成品笔记（卡片/知识点/大纲）；`score_notes.py --compare` 可并排比较多篇论文卡片。附真实运行 `evidence/reuse.txt`。
7. **章节承接关系**：outline 增加 `number`/`level`/`parent_id`，保留论文自身层级（3→3.2→3.2.1），真实论文已验证嵌套父子关系。
8. **图表来源保留**：新增 `figures_tables`，把 "Figure N / Table N / 图N / 表N" 题注作为独立锚点并加入 `evidence`，真实论文抓到 Figure 1、Table 1–4；不解析表格单元格或图像像素。
9. **复核边界显式化**：result.json 新增 `verification`，明确列出哪些由机器判定（逐字引用、锚点位置、标题匹配）、哪些必须人工确认（字段相关性、前提解释、题注归属）。
10. **预算内流程**：`SKILL.md` 增加"不可跳过的步骤"：核心管线 0 次模型请求，可选润色按每字段≤1 次、总量远低于 64 次预算。
11. **文档与证据同步**：`SKILL.md`/`README.md`/`RESULTS.md`/`references/*` 全部更新；新增 `AUDIT.md`。为保证 ≤50 文件，删除了与 `comparison.json` 重复的旧 score/baseline 文件，关键证据保留在日志里。
12. **公平对照扩展到真实论文**：同一篇 15 页论文、同一解析文本下，代理基线 distinct_field_ratio 0.167→skill 1.0、section_alignment 0→1.0、evidence 0→21、traceable_claims 0→1.0，写入 `comparison.json` 的 `real_paper` 键。
13. **维护信息**：`README.md` 新增 Maintenance 节、`arm_manifest.json` 新增 `maintenance` 块（版本、兼容性、变更记录、验证方式、稳定 CLI）。
14. **格式不认识/元数据误读**：`discover_inputs` 排除 `case.json`/`task.md`/`README.md` 等元数据，避免把任务说明当论文；新增 `unsupported_format`，对 `.doc/.rtf/.pptx/.png` 等可识别但不可解析的文件明确列出；坏 `case.json` 仍能出笔记并记录 `_parse_error`。
15. **非 UTF-8 编码**：文本/HTML 读取改为 UTF-8 → GB18030 → Big5 → Latin-1 自动回退，GB18030 中文 txt 实测正确解码（不再乱码）。
16. **黄金输出回归**：`validate.py --expect` 可把整份结果与 `examples/expected_result.example.json` 对比并打印 `expect=ok`，作为可复现的 Benchmark/回归检查。
17. **知识点去重**：只扫描正文块（跳过参考文献/致谢/前置信息），按大小写、冠词、复数归一化去重（"The Transformer" 合并为 "Transformer"），并过滤 "While/Each/Google Brain" 等噪声；真实论文知识点从 25 条噪声降为 8 条干净条目。
18. **回答问题并给出依据**：从 `case.json`/`task.md` 收集显式问题（问句或 "Summarize/Describe/List" 等），用字段提示+词/中文二元组匹配并优先信息量高的条目（避免把 "This study has several limitations" 这类空话当答案），输出 `reading_result.answers`（question→verbatim answer + field + evidence_id + anchor）；无依据记 `question_unanswered`，不臆造。
19. **可读笔记导出**：`--markdown` 额外写出 `notes.md`（六字段+preconditions 卡片、问答、层级大纲、知识点、图表题注、机器/人工核验），内容与 result.json 同源、无新增断言，方便直接阅读与继续加工。
20. **跨字段去重 + 题注隔离**：同一句子不再同时充数 data/methods、conclusions/preconditions 等字段（保留首选字段，空字段时才回退共用）；Figure/Table 题注句不再混入卡片字段，只作为 `figures_tables` 锚点。示例跨字段重复从多处降为 0。

## 实测看到的数字（均为真实运行，原始输出在 `evidence/`）

- 示例 markdown：`status=success`，18 条证据，逐字 18/18，位置 18/18，六字段+preconditions，`traceable_claims=1.0`（`evidence/example_run.txt`）。
- 2 页 PDF（pymupdf）：`success`，20 条证据，20/20；强制内置解析器同样 20/20（`evidence/pdf_run.txt`、`pdf_builtin_run.txt`）。
- 同输入代理基线对照（示例 / 2 页 PDF / 15 页真实论文三种输入一致）：distinct_field_ratio 0.167→1.0，section_alignment 0→1.0，anchor_verified_rate 0→1.0，traceable_claims 0→1.0（`evidence/comparison.json`、`comparison_pdf.json`；真实论文见 `comparison.json.real_paper`）。
- 真实 arXiv:1706.03762（15 页双栏）：pymupdf，58 blocks，`success`，21 条证据（16 正文 + 5 图表题注），21/21，26 个章节（含 3→3.2→3.2.1 层级），6 位作者，8 个去重后的知识点，Figure 1 与 Table 1–4 题注锚点（`evidence/real_paper_run.txt`）。
- 锚点位置抽检：example 18/18、twocol 19/19、pdf 20/20、realpaper 21/21；6 条抽样人工回读全部正确（`evidence/anchor_audit.txt`，表见 `AUDIT.md` G 节）。
- 黄金回归：`validate.py --expect examples/expected_result.example.json` → `expect=ok`（`evidence/example_run.txt`）。
- 编码：GB18030 中文 txt → `success`，4/4，中文大纲正确（`evidence/robustness_extra.txt`）。
- 问答：含 5 个问题的示例 → `metrics.answers=5`，每题都有 evidence_id+锚点（research_question/data/findings/limitations/conclusions），无未答项（`evidence/reuse.txt`）。
- 可读笔记：`--markdown` 写出 `notes.md`，卡片要点与 result.json 同源同 evidence_id（`evidence/reuse.txt` 片段）。
- `verification` 明确 4 条机器可判定项、3 条需人工确认项（`evidence/real_paper_run.txt`）。
- 语义增强：2 条真实/前提引用被接受，1 条伪造引用被拒绝，最终 21/21（`evidence/semantic_run.txt`）。
- 性能：示例 0.094 s、15 页真实论文 0.613 s，0 次模型请求。
- 异常：空目录/空白/损坏 PDF → `unable`；AES-256 加密 → `unable`+`encrypted`；仅有 `task.md` → `unable`（不把任务当论文）；仅 `.doc`/`.png` 等不支持格式 → `unsupported_format`；有效论文+无关 `.png` → `success` 且列出被忽略文件；坏 `case.json` → `success` 并记录 `_parse_error`；DOCX → `success` 10 条证据；HTML → 18/18、TXT → 20/20；双栏/长文/中文（UTF-8 与 GB18030）→ `success`；图表缺题注 → `missing_figures_tables`（真实论文标出 4 个）、公式引用 → `formula_not_parsed`（样例 6 处）（`evidence/degrade_*.log`、`robustness_extra.txt`）。
- 平台路径模拟：复制到 `/skills/weekly-skill`，输入 `/input`，无参数在 `/tmp` 运行，写 `/app/output/result.json`，退出码 0，校验 18/18，重复运行结果逐字节一致（`evidence/platform_sim.txt`）。
- 包体：50 文件，约 555 KB，最大单文件约 79 KB，无 `__pycache__`/`*.pyc`。

## 未做到 / 限制（如实说明）

- 没有平台 3 个隐藏案例与官方白板 Agent 的实测分数；`comparison.json` 是确定性代理基线，不是官方对照。平台会自行跑官方对照。
- 未内置 OCR；扫描件返回 `unable` 并提示先做 OCR，不臆造正文。
- 图表/公式内容未结构化解析；字段抽取是基于线索词与位置先验的可解释高召回骨架，需人工复核。
- 未提供公开 GitHub 仓库，`GITHUB_URL.txt` 写的是 `N/A`，没有编造链接。

---

状态：第二轮完成。评分细则逐条自查见 `AUDIT.md`；本轮把所有判为"部分"的项改到"满足"，实测与原始输出均保存在 `evidence/`。

## ENTRY-FIX

**问题**：`src/reproduce.py` 原来只按开发目录定位：`HERE=.../src`、`ROOT=HERE 的父目录`，然后 `sys.path.insert(0, ROOT/scripts)`。平台打包后脚本在 `outputs/scripts/`，入口被复制到包顶层 `src/reproduce.py`，此时 `ROOT/scripts` 不存在，`import papertool` 失败、退出码非 0。

**改法**：在 `src/reproduce.py` 顶部加入 `_find_scripts()` 候选表，按以下顺序寻找含 `papertool.py` 的目录：`$SKILL_SCRIPTS` → `ROOT/scripts` → `ROOT/outputs/scripts` → `ROOT/results/scripts` → `HERE/scripts` → `cwd/scripts` → `cwd/outputs/scripts` → 从 `HERE` 向上最多 4 层的 `scripts`/`outputs/scripts`/`results/scripts`；找到即插入 `sys.path`。找不到时打印全部搜索过的路径并 `exit 3`，不静默失败。其余逻辑未改，未新增文件（仍 50/50）。

**三种布局实际 exit code**：

| 布局 | 命令 | 实际 exit |
|---|---|---|
| 开发目录 | `cd <package-root> && python3 src/reproduce.py --help` | `0` |
| 全新副本 | `cd /tmp && python3 /tmp/verify_pkg/src/reproduce.py --help` | `0` |
| 提交包布局 `/tmp/bsim`（入口在顶层 `src/`，代码在 `outputs/scripts/`、`results/scripts/`） | `cd /tmp/bsim && python3 src/reproduce.py --help` | `0`，且无 `ModuleNotFoundError` |

补充功能验证：同一 `/tmp/bsim` 布局下 `python3 src/reproduce.py --in examples --out /tmp/bsim_out` 退出码 `0`（`status=success, evidence=18`）；回到包根原用法 `python3 src/reproduce.py --in examples --out /tmp/dev_out` 仍退出码 `0`，`validate.py` 输出 `checked=18 verified=18 position_ok=18 failures=0`，无回归。

## PHASE3

对标 `/work/ref/buct/06-structured-notes` 后补齐了工程契约并做了真实论文实跑。代码改动：`src/reproduce.py` 增加 `--in/--out` 别名、`--self-test`（`SELF-TEST OK 28/28`）、`--json`、`--strict`、`--version`、`--help`、`--timeout`，统一退出码 `0/1/2/3`、内部错只打一行 `error: 3: ...`，并先落 `status=partial` 占位再跑重活；`scripts/papertool.py` 增加 `missing_fields`、`status_class`、`summary`/`summary_points`，并修了三个真实论文暴露的问题（页文本连字符归一化、双栏题注带冒号漏抓、section canonical 单复数导致章节先验失效）；新增包根 `verify.sh` 与 `SUMMARY.md`（用删掉 2 个冗余 evidence 文件换名额，仍 50 文件）。真实实跑（详见 `/work/REAL-RUN.md`）：BERT 1810.04805v2（16 页双栏）30 条证据、11 个图表题注、validate 30/30、0.628 s；RoBERTa 1907.11692（13 页）30 条证据、9 个表格题注、validate 30/30、0.583 s；改前这两篇分别 validate FAIL E013 / FAIL E004（页文本连字符不一致）。验证命令与结果：`python3 src/reproduce.py --self-test` → `SELF-TEST OK 28/28`（exit 0）；`bash verify.sh` → self-test 28/28、`golden-check expect=ok`、`bundle-self-test 28/28`（exit 0）；开发树 / `outputs`+`results` 技能包布局 / `/tmp/bsim` 提交包布局均 self-test exit 0，bsim 实际跑 `--in examples --out /tmp/bsim_out` exit 0 且 `checked=18 verified=18 position_ok=18 failures=0`；包规格 50 文件、总计约 555 KB、最大单文件约 79 KB、顶层 `SKILL.md`、无 `__pycache__`、包内无 `/work` 等本机路径。没做：OCR、表格单元格/公式内容解析、D1/D2/D3 缺陷注入基准、独立 `tests/`（用 `--self-test` 代替）、上百篇真实语料、公开仓库与 License（没有可填的真实链接，未编造）。

## PHASE4

按 `/work/PHASE4.md` 与 `/work/COMPETITOR2.md` 直接改结果契约：新增互不替代的 `parse.status`（ok/partial/failed）与 `case_status`（complete/incomplete/blocked/failed），骨架先 `partial` 落盘，只有合同必填项全部通过证据校验才 `complete`，答不出的写 `missing_information`（object_not_present / not_reported_in_source / parse_failed）并记 `blocked`；新增 `output_contract_resolution`（精确键名映射，未知键不按名字猜、置 null 并 blocked）、合同字段根上镜像、`document_structure`（标题/作者/摘要/章节树/图表题注/公式/参考文献/页眉页脚，均带页码）、`verification.checks` 7 条逐条 pass/fail（required_fields_nonempty、contract_coverage、page_range_valid、quote_verbatim、numbers_traced、table_consistency、missing_declared）；answers 顶层带 `{page, quote, numbers, number_check}`。`SKILL.md` 重写为 frontmatter + `## Workflow`（6 步，首步要求读 output contract 与 `output_contract_resolution` 的 field/source）→ `## Validation`（7 条）→ `## Failure modes`（症状→动作）→ 900 s/64 次预算。验证：`python3 src/reproduce.py --self-test` → `SELF-TEST OK 28/28`；`bash verify.sh` exit 0（self-test 28/28、`expect=ok`、bundle 28/28）；开发树 / `outputs`+`results` / `/tmp/bsim` 三布局 self-test 均 exit 0，bsim 实跑 exit 0 且 `checked=18 verified=18 position_ok=18 failures=0`；“输入可读但缺必填项”用例实测 `status=partial parse.status=ok case_status=blocked`，`missing_information=[('results_table','object_not_present'),('answers','not_reported_in_source')]`。包 50 文件、总计 568,804 B、最大单文件 80,420 B、顶层 `SKILL.md`、无 `/work` 硬编码。没做：OCR、表格单元格/公式内容解析、D1/D2/D3 缺陷注入、公开仓库/License（无真实链接，未编造）。全新临时副本 `/tmp/phase4_fresh` 跑示例案例（`--in examples --out /tmp/phase4_out --markdown` + validate + score）退出码 0，末尾 15 行真实输出：

```text
    "findings",
    "conclusions",
    "limitations"
  ],
  "distinct_field_ratio": 1.0,
  "source_headings": 9,
  "outline_sections": 9,
  "section_alignment": 1.0,
  "evidence_items": 18,
  "figure_table_anchors": 0,
  "anchor_verified_rate": 1.0,
  "card_items": 18,
  "card_item_anchored": 1.0,
  "traceable_claims": 1.0
}
```
