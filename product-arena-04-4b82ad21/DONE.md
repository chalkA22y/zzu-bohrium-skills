# DONE

这个技能把「论文材料 + 文献元数据」确定性地转成带逐句溯源的研究背景 / 相关工作 /
研究空白 / 贡献四段草稿，核心脚本是 `src/reproduce.py`（逻辑在 `scripts/`）。
第二轮在原有成果上改，没有推倒重来。

## 第二轮改了什么

1. **异常一律 exit 0**：缺 `case.json`、非法 JSON、空文本、扫描件、未知格式、意外异常
   都写出 `result.json` 并返回 0，不再以 2 退出或抛栈（`src/reproduce.py:39-92`）。
2. **背景“立得住”**：背景开篇改为由显式 gap 或文献 `problem` 字段生成的具体问题句，
   不再允许泛泛铺垫（`scripts/drafting.py:137-170`；示例 `evidence/example_run/draft.md:3`）。
3. **相关工作“分得清”**：每个路线逐对比较问题 / 方法 / 数据评价 / 局限，单篇路线显式说明
   无法组内比较；每组记录 `route_basis`/`basis`（`scripts/drafting.py:286-335`、
   `scripts/analysis.py:186-243`）。
4. **修复数据/评价字段**：schema 现在识别 `data_eval` 等别名，示例对照不再把已给字段误报
   为 `not supplied`（`scripts/schema.py:565-567`）。
5. **使用增益可核验**：`scripts/compare.py` 新增 `--baseline-json`，可用同一指标函数给平台
   基础 Agent 的 `result.json` 打分；另用同文件双侧实测证明函数一致。
6. **生态补齐**：新增 `references/checklist.md`（核对清单 + 触发词题集），新增 `AUDIT.md`，
   更新 `README.md`、`SKILL.md`、`references/*.md`、`arm_manifest.json`。

### 第二轮补充（在已完成基础上继续拔高）

7. **相关工作更偏“比较”**：每个多篇路线新增路线级综合句，先说明各工作在问题/方法/数据评价/
   局限上的差异与缺失，再逐对比较，减少“逐篇摘要拼接”的观感（`scripts/drafting.py:322-330`）。
8. **贡献证据可核验**：匹配到的图/表/结果写入 `evidence_details`（标签、位置、原文片段），
   贡献句直接引用片段，便于逐条对照（`scripts/drafting.py:500-516`；示例 `draft.md:91-95`）。
9. **公开 Benchmark**：新增 `references/benchmark.md`，给出触发词题集、公开合成案例、评分协议
   与失败分析，供他人复算与复用。
10. **作者判断显式标注**：问题开篇、路线综合句、空白→贡献链接句加 `(author synthesis)` 标记，
    并集中到 `result.authorial_synthesis`，避免把推断当作有来源的事实（`scripts/drafting.py`）。
11. **相关工作比较优先**：每个路线先给综合句与逐对比较，再列“被引工作明细”，从结构上弱化
    逐篇罗列（`scripts/drafting.py` 的相关工作段）。
12. **覆盖摘要**：`citation_coverage` 增加 `year_span`、`routes`、`representative_works`、
    `metadata_complete_count`，可直接核对关键工作与近期进展；新增
    `references/grouping_template.md` 供复用分组/对照模板。
13. **引用元数据自检**：新增 `result.reference_quality`，确定性检查 DOI 格式、重复 DOI、
    重复题名/年份、年份是否为数字与合理范围；有问题时降级为 `partial` 并写入 `anomalies`，
    示例见 `evidence/variants_run.txt`（invalid DOI + 非数字年份 → issue_count=2）。
14. **格式/语言变体实测**：同一案例分别用 APA 与中文跑通，证明不同引用格式与语言切换有真实
    输出（APA 出现作者-年份引用；中文输出中文标题并标注源语言不一致），见
    `evidence/variants_run.txt`。
15. **贡献可对齐方法描述**：证据单元新增 method 语句，贡献可匹配实际方法，不再只依赖图表/结果；
    跨学科案例三条贡献全部对齐。
16. **跨学科/异 schema 泛化**：新增气候遥感合成案例（BibTeX 引用 + `documents` 字段 + 长内联
    文本），实跑 `parse=ok/case=complete`、2 路线、provenance=19、贡献对齐 1.0；并修复长文本被误当作文件名
    触发 `OSError` 的隐患。
17. **叙述式引用保留**：`Rivera et al. (2021) show ...` / `Nakamura and Silva (2020) report ...`
    这类句内引用不再被删除导致主语丢失，保留原句语法（`scripts/drafting.py` `_fact_text`）。
18. **异结构字段清洗**：contributions/gaps 为 dict 时提取 `text/statement/description` 等正文，
    不再输出 `text: ...` 之类字段名；字符串文献支持“作者, 题名, 年”与 `[n]` 前缀解析。
19. **稿件与内部检查分离**：对照矩阵不再塞进 `draft.md`，改写到独立 `comparison_matrix.md`，
    `draft.md` 仅保留四段正文 + 参考文献；README 增加能力边界对照表（标注为非 benchmark）。
20. **边界格式实测**：新增扫描件 PDF（无文本层→明确标注 possibly scanned、不 OCR）、DOCX
    （抽取 `word/document.xml` 文本）、自定义 `output_contract`（额外字段以 null 补位并 echo）
    三个真实 run，均 `EXIT=0`，见 `evidence/variants_run.txt`。
21. **格式合规校验**：新增 `result.format_compliance`（字数/字符数/分节字数/`max_words`/
    `within_word_limit`）；超限写 `over_word_limit` 并降级 `partial`，绝不悄悄截断；未知引用格式
    回退数字制并记 `unknown_citation_style_fallback`。同时删除多篇路线中重复的逐篇明细（保留
    综合句+逐对比较），示例由 1072 词降到 861 词，落入 900 词上限。
22. **claims 与正文一致**：多篇路线改为“每组一条紧凑引用锚点”，不再留下正文中不存在的逐篇
    claims/provenance；实测 claims 文本 0 条不在 draft 中，provenance/reference coverage 均 1.0。
23. **比较句引用格式与背景取舍**：数字制路线比较句改用 `[n]`（不再在 IEEE 正文混用作者-年份）；
    背景改为“显式事实优先 + 材料句补足”，既保留关键论断又控制篇幅。示例 861 词、APA 897 词，
    均在 900 词内；claims 15、provenance 31。

## 我实际跑通的命令与真实结果

```bash
python3 src/reproduce.py --case examples/example_case/case.json \
  --task examples/example_case/task.md --out evidence/example_run
# status=complete, sections=4/4, claims=15, provenance=31,
# ref_coverage=1.0, gap_evidence=0.8333, contrib_aligned=1.0,
# qa=10/10, EXIT=0；elapsed=0.114s, peak_child_rss_kb=18344
# evidence/example_run/{stdout.txt,result.json,draft.md,timing.txt}

python3 scripts/compare.py --case examples/example_case/case.json \
  --task examples/example_case/task.md --out evidence/compare_run
# 朴素代理基线 vs 技能：provenance 0→31，引用绑定 0→0.6667，
# 文献覆盖 0→1.0，空白证据 0→0.8333，贡献对齐 0→1.0
# evidence/compare_run/{comparison.md,stdout.txt}

python3 src/reproduce.py --case examples/edge_case/case.json \
  --task examples/example_case/task.md --out evidence/edge_run
# 空材料/空文献：parse=failed / case=failed, EXIT=0, 不编造内容
# evidence/edge_run/{result.json,stdout.txt}

python3 src/reproduce.py --case /tmp/badcase_r2.json --task /tmp/none_r2.md \
  --out evidence/bad_run
# 非法 JSON：status=failed, 仍写出 result.json, EXIT=0
# evidence/bad_run/{result.json,stdout.txt}

python3 src/reproduce.py --case /tmp/pdfcase/case.json --out evidence/pdf_run
# 带文本层的 PDF：parse=ok / case=blocked, materials=1, claims=4, EXIT=0
# evidence/pdf_run/{result.json,stdout.txt}

python3 scripts/compare.py --case examples/example_case/case.json \
  --task examples/example_case/task.md \
  --baseline-json evidence/example_run/result.json --out /tmp/fair_smoke
# 公平对照接口实测：同文件两侧 delta 全 0，EXIT=0
# evidence/fair_mode_smoke.txt

# 变体：APA 引用格式、中文语言、坏元数据（见 evidence/variants_run.txt）
python3 src/reproduce.py --case /tmp/var_apa/case.json --task /tmp/var_apa/task.md --out /tmp/outv_apa
python3 src/reproduce.py --case /tmp/var_zh/case.json --task /tmp/var_zh/task.md --out /tmp/outv_zh
python3 src/reproduce.py --case /tmp/var_badref/case.json --task /tmp/var_badref/task.md --out /tmp/outv_badref
# APA=ok、ZH=ok（中文标题+语言不一致标注）、badref=partial（issue_count=2）
```

最后把整包复制到全新目录复跑，退出码 0，`result.json` 的 SHA-256 与
`evidence/example_run/result.json` 完全一致（哈希见
`evidence/fresh_copy_run.txt`），`draft.md` 也一致。

## 没做到 / 限制（如实）

- 没有平台 3 个隐藏案例可测，只用自带合成案例和边界输入验证管线；不声称测过隐藏案例。
- `scripts/baseline.py` 只是可复现的结构代理基线，不是平台的基础 Agent；真实的
  「基础 Agent vs Skill Agent」差值由平台生成。`--baseline-json` 已提供同指标公平对照接口。
- 不联网、不核验 DOI、不对扫描 PDF 做 OCR、不做机器翻译。
- 成稿是抽取式复用原句，仍需要作者改写润色；分组、词面引用绑定、贡献对齐都是带置信度
  标注的启发式，边界见 `references/checklist.md` 与 `references/failure_modes.md`。
- 没有公开 GitHub 仓库（`GITHUB_URL.txt` 写的是 `N/A`，不虚报加分项）。

## 最终复核（交付前）

- 全部 Python 源文件可编译；`src/reproduce.py` 在全新副本中 `EXIT=0` 且 `result.json`
  哈希与 `evidence/example_run/result.json` 一致。
- 包自检数字见 `evidence/package_check.txt`：50 个文件、最大单文件 195,226 字节、
  总量约 0.58 MB（≤500KB/文件、≤2MB/包，精确值见该文件），无符号链接，无 `__pycache__` / `.pyc`。
- `SKILL.md` 位于顶层，YAML frontmatter 可解析；全部 JSON 合法。

## ENTRY-FIX

- **原来的定位方式**：`ROOT = Path(__file__).resolve().parent.parent`，`SCRIPTS = ROOT / "scripts"`。
  在开发目录可用，但在提交包布局里入口被复制到包顶层 `/src`，`ROOT` 是包顶层，而脚本实际在
  `outputs/scripts/`，导致 `from pipeline import run` 直接失败。
- **改成**：以 `HERE`/`ROOT` 为基础调用 `_find_scripts()`，候选按优先级包括
  `$SKILL_SCRIPTS`、`ROOT/scripts`、`ROOT/outputs/scripts`、`ROOT/results/scripts`、
  `HERE/scripts`、`cwd/scripts`、`cwd/outputs/scripts`，再向上最多 4 层追加
  `scripts`、`outputs/scripts`、`results/scripts`；以真实首个导入模块 `pipeline.py` 作标志文件；
  全部找不到时打印所有搜索路径再继续，不静默失败（`/work/out/src/reproduce.py`）。
- **三种布局实测 exit code**：
  - 开发目录 `/work/out`：`python3 src/reproduce.py --case examples/example_case/case.json --task examples/example_case/task.md --out /tmp/dev_entry_out` → **exit 0**
  - 全新副本 `/tmp/fresh_entry`：同样命令 → **exit 0**
  - `/tmp/bsim` 提交包布局（入口 `/tmp/bsim/src/reproduce.py`，脚本在 `outputs/scripts/`）：
    `python3 src/reproduce.py --help` → **exit 0**；再用 outputs 内案例实跑 → **exit 0**
  - 三处均未出现 `ModuleNotFoundError`。

## PHASE3

**改了什么。** 对照 `/work/ref/buct/04-introduction-and-related-work` 的设备契约补齐工程件，但没有复制其任何句子/代码/文件名：入口新增 `--in` 别名、`--self-test`（自建 21 项检查，打印 `SELF-TEST OK 21/21`）、`--json FILE`、`--strict`、`--version`，失败改为单行 `error: <code>: <message>`；处理前先写 `status=partial` 占位结果；`result.json` 新增 `works[]`、`citation_map`、`missing_fields`；新增本包 `verify.sh` 与一页 `SUMMARY.md`。为守住 ≤50 文件，删除了 `PLAN.md` 与 `evidence/compare_run/comparison.json`。真实 PDF 暴露并修了 3 个 bug：流结尾无换行导致 BERT 读不出、图片流无谓解压导致 Attention 65s、`@…{` 误判 BibTeX 导致 RoBERTa 材料被吞；修后三篇真实 arXiv 都能 `exit 0`。详见 `/work/GAP.md` 与 `/work/REAL-RUN.md`（不在交付包内）。

**验证命令与真实输出。** `bash verify.sh` → `SELF-TEST OK 21/21`，示例 `status=ok sections=4 claims=15 provenance=31 ref_coverage=1.0 qa=9/9`，包检查 `files=50 max_bytes=175944 total_bytes≈524 KB symlinks=0 pycache=0`（精确值见 `evidence/package_check.txt`），`verify rc=0`。三种布局实测：开发树 `dev_exit=0`；技能包布局（`outputs/scripts` + `results/scripts`）`pkg_exit=0`；`/tmp/bsim`（入口顶层 `src/`、脚本在 `outputs/scripts/`）`bsim_help_exit=0`、`bsim_run_exit=0`；均无 `ModuleNotFoundError`。全新副本复跑 `exit 0`，`result.json` SHA-256 = `a321be0b694b0c785b6d3762a4935b1f56683c7aa6a358d486c4984bfa8eb56f`，与 `evidence/example_run/result.json` 一致。真实论文（PDF-only）：BERT 120 facts / 0.203s，Attention 120 / 0.193s，RoBERTa 119 / 0.191s，三篇 `status=partial`、`exit 0`。

**还没做。** 没有实现竞品那种 PDF 版式重建/表格/公式/CID-ToUnicode/OCR；真实 PDF 仍有断词（`embed- dings`）、前置信息混入背景、跨栏偶发错序；PDF-only 且无文献元数据时 Related Work 只能是显式占位；没有公开 GitHub；没有平台隐藏案例或真实 base-Agent 分数，不给未测过的数字。

## PHASE4

**改了什么。** 把结果拆成两个互不替代的状态：`parse.status`（输入可读性）与 `case_status`（合同必填项是否答完并通过证据校验）。占位一律 `incomplete`；必填项从 `output_contract_resolution[].field` 取确切键名，答不出就写入 `missing_information`（`object_not_present` / `not_reported_in_source` / `parse_failed`）并让 `case_status=blocked`；只有全部必填项 resolved 且 `verification.passed` 才写 `complete`。答案新增 `answers[]`（每条 `{page, quote}`，脚本逐字回查、数字必须在 quote 里、表格答案必须 `table/row/column/value` 齐全）、`document_structure`（标题/章节/图/表/参考文献逐条带页码）、`verification`（8 条实际 pass/fail）、`missing_information`，并把合同字段用确切 `field` 镜像到结果根。`SKILL.md` 改为 frontmatter + `## Workflow`（编号）→ `## Validation`（8 条）→ `## Failure modes`（症状→动作）→ `## Outputs` → 预算段（900 秒/64 次请求），并在正文前部要求逐条读 output contract、按 `output_contract_resolution` 映射、不按字段名猜语义。`GITHUB_URL.txt` 仍为 `N/A`，没有编造链接。

**验证命令与真实输出。**
- `python3 src/reproduce.py --self-test` → `SELF-TEST OK 21/21`
- `bash verify.sh` → `verify rc=0`，包检查 `files=50 max_bytes=195226 total_bytes≈578 KB symlinks=0 pycache=0`
- 评测点 1 的验收：`python3 src/reproduce.py --case /tmp/var_contract/case.json --out /tmp/p4_blocked` → `parse.status=ok case_status=blocked missing_information=3`、`contract=4/5`、`required_fields_nonempty=FAIL (missing=['custom_note'])`，不是 `status=ok`。
- 三种布局：开发树 `0`；`outputs/scripts`+`results/scripts` `0`；`/tmp/bsim` `--help` 与实跑均 `0`，无 `ModuleNotFoundError`。
- 全新临时副本 `/tmp/fresh_p4b` 跑示例，`EXIT=0`，`draft.md` 与原包一致，`result.json` SHA-256 `f857dc0dc2ab5e89b43ae5deda452b73ea22e0086a0351b7e363037d0e50b226`。真实末尾 15 行输出：

```text
[intro-related-work] case_id=example-gnn-molecular status=complete
[intro-related-work] sections=4/4 claims=15 cite_binding=0.6667 provenance=31 ref_coverage=1.0 gap_evidence=0.8333 contrib_aligned=1.0
[intro-related-work] parse.status=ok case_status=complete missing_information=0
[intro-related-work] contract=9/9 answers=32/32
[intro-related-work] check required_fields_nonempty=PASS (missing=[])
[intro-related-work] check contract_fields_resolved=PASS (9/9 resolved)
[intro-related-work] check page_range_valid=PASS (pages 1..1)
[intro-related-work] check quotes_verbatim=PASS (checked=32 verified=32)
[intro-related-work] check numbers_sourced=PASS (checked=32)
[intro-related-work] check table_cells_consistent=PASS (table/row/column/value required for table answers)
[intro-related-work] check reference_metadata_valid=PASS (issues=0)
[intro-related-work] check missing_information_declared=PASS (0 declaration(s))
[intro-related-work] result=/tmp/fresh_p4b_out/result.json
[intro-related-work] qa=10/10 checks passed (0 warning, 0 error)
EXIT=0
```

**还没做。** 文本材料的 `page` 固定为 1；PDF 只给出 `parse.page_count`（页对象计数），没有逐句/逐栏重建页码，所以 PDF 答案的 `page` 仍是文档级 1。没有实现表格/公式结构解析、CID-ToUnicode 或 OCR；断词与前置信息问题仍在。没有公开 GitHub、没有平台隐藏案例或真实 base-Agent 分数。
