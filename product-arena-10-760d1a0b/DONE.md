# DONE

**这个技能做什么**：把输入的论文材料（`case.json` + 主/次 JSON 或 JATS XML）转成一张
每个节点/边都带 `source_id + paragraph_id + 原文短引` 的知识图谱，并完成跨篇别名对齐
（合并有依据、通用术语/同名冲突不合并）、7 个真实查询（含 `no_result` 降级、逐题查询
和专门输出「无法确定的关系」的 Q7）、自述/转述标注（`attribution`）、增量更新记录和
多格式导出。核心是 `scripts/kgraph/`，入口是 `src/reproduce.py`，零模型请求、只用标准库。

## 第二轮改了什么（本次）

1. **新增 Q7「无法确定的关系」**（`scripts/kgraph/query.py`）：输出同句共现但无线索词的
   实体对、`weak`（hedge）边、`unresolved_edges`、跨篇同名未合并项，直接满足细则
   「展示结果子图、支撑证据以及无法确定的关系」。demo 实测 `undetermined_total=19`。
2. **新增 `attribution`**（`scripts/kgraph/extract.py` `_attribution`）：结论与边区分
   `author_self`（we/our）、`reported_by_other`（`[n]` / `et al.` / `(Author, year)`）、
   `paper_statement`，落实「区分作者自述与他人转述」。
3. **异常全部 exit 0**：缺 `case.json` 不再退出码 2，而是写出 `status=failed` 的
   `result.json` 并以退出码 0 结束（`src/reproduce.py`、`scripts/kgraph/build.py`）。
4. **输出契约更兼容**：`output_contract` 字段在写入 `output_contract` 的同时，若顶层
   同名键不存在也挂到顶层，便于平台按字段名直接读取。
5. **抽取召回修复**：类型头名词短语不再被前导 `the/a` 吞掉，并校正 span 偏移
   （实测抽出 `interphase film`）；同一专名在段内多次出现都会成为可携带关系的
   mention，修复后续句子漏边（case2 边数 8→9）。
6. **被动语态方向纠正**：`be + 过去分词 + by` 时对 OUTPERFORMS/SUPPORTS/CONTRADICTS/
   PROPOSES/ACHIEVES 翻转方向并写 `voice=passive`；实测
   “A was outperformed by B” → `B OUTPERFORMS A`。
7. **关系证据冲突**：同一实体对 SUPPORTS vs CONTRADICTS、互称 OUTPERFORMS、
   ACHIEVES 数值不一致时写入 `alignment.edge_conflicts`，保留双方边、不强行择一。
8. **扫描 PDF 明确降级**：无可抽取文本时写
   `parse_error:no_extractable_text_possibly_scanned_or_image_pdf`（本机无
   `pdftotext`，该分支用返回空文本的模拟工具真实跑过）。
9. **缩写定义跨段传播**：同篇内一个缩写只有一个展开时，把定义传播到全文后续出现
   位置（`via=abbreviation_propagated`）；并修复 `_clean_expansion`
   把 “We used a support vector machine (SVM)” 误抽成整句实体的问题。
10. **结论线索扩展**：`This study/paper/work`、`the findings/results` 也能触发
    CONCLUSION 抽取（实测 “This study demonstrates …”）。
11. **图表题注作为证据**：JATS `<table-wrap>/<fig>` 的 `caption` 与 JSON 的
    `caption/fig_caption/...` 字段成为证据段落（实测 `section=Results / table-wrap`）。
12. **输出契约来源扩展**：支持同目录 `output_contract.json` 与 `{required:[...]}`，
    字段同时写 `output_contract` 和顶层同名键。
13. **管线异常兜底**：`build_result` 任意异常与输出目录不可写都被捕获，写 `failed`
    结果或明确警告并以退出码 0 结束，不再把栈抛给平台；`failed` 结果也会尽量从
    case.json 读取真实 `case_id`。
14. **避免同名缩写误合并**：2–6 位全大写缩写若两篇都没有可核验展开/词典依据，
    记为 `ambiguous_acronym_cross_paper` 并保留独立节点，不再仅凭同名强行合并。
15. **ACHIEVES 主语类型约束**：主语必须是 METHOD/PAPER/DATASET/CONCEPT，避免把
    最近的名词（如 TASK）误当指标提出者。
16. **证据索引不再截断段落**：`evidence.paragraph_index` 保留完整正文（实测 1924
    字符长段落仍能回查短引）。
17. **显式报告覆盖缺口**：新增 `coverage`（必需实体/关系类型的已出现与未出现），
    未出现的必需实体类型同时写入 `uncertainty`，不补造节点；未知输出契约字段改为
    `available=False` 的诚实说明。
18. **否定关系识别**：句中线索词前有 not / never / fail to / cannot 等否定词时，
    不写正向边，改记 `alignment.negated_relations` 并在 Q7 报告；`not only` 例外。
19. **中文问题查询**：`task.md` 支持全角 `？`；中文实体类型词（方法/材料/指标/结论…）
    映射到节点类型，中文领域词（准确率/分类/对齐…）映射到英文关键词，避免中文任务
    问题全部 `no_result`。
20. **防止自我摄入**：loader 跳过 `result.json/graph.json/nodes.csv/...` 等自身输出，
    以及 `entities.json/lexicon.json/output_contract*.json` 等资源文件，避免把它们
    当成论文重复建图。
21. **manifest 绑定透明化**：论文无法匹配 manifest 记录时标记
    `manifest_matched=False` 并写入 uncertainty，不再把唯一记录硬套给多篇论文。
22. **对照指标扩展**：`scripts/metrics.py` 新增 `queries_with_subgraph /
    queries_with_uncertainty / has_undetermined_query / undetermined_total /
    has_incremental_id_stability / attribution_edges / manifest_matched_papers` 等，
    让「查询子图、无法确定关系、增量编号、自述标注」都有可复现对照数字。
23. **包结构**：把 `examples/README.md` 合并进 `README.md` 后删除，腾出名额新增
    `AUDIT.md`；最终仍是 **50 个文件**。

## 实际跑通的命令与结果（本轮真实运行）

1. 平台形态入口（demo1）：
   ```bash
   python src/reproduce.py --case examples/demo_case/input/case.json --out examples/demo_case/output
   # case_id=demo-synthetic-001 status=success nodes=26 edges=11 queries=7
   ```
   见 `evidence/skill_demo_run.txt`、`evidence/demo_result_summary.json` 与
   `examples/demo_case/output/result.json`。

2. 不同主题的第二个合成案例（NLP）：
   ```bash
   python src/reproduce.py --case examples/demo_case2/input/case.json --out /tmp/kg_case2
   # case_id=demo-synthetic-002 status=success nodes=18 edges=9 queries=7
   ```
   见 `evidence/case2_run.txt`、`evidence/case2_summary.json`。

3. 同输入本地代理基线对照（**不是**平台官方白板）：
   ```bash
   python scripts/baseline_naive.py --case examples/demo_case/input/case.json --out /tmp/base
   python scripts/metrics.py --a examples/demo_case/output/result.json --b /tmp/base/result.json --out evidence/metrics_comparison.json
   ```
   实测差值：`query_count 7 vs 1`、`alignment_record_count 10 vs 0`、
   `cued_edge_rate 1.0 vs 0.0`、`directed_cued_edges 11 vs 0`、
   `undirected_cooccurrence_edges 0 vs 20`、`required_type_coverage 1.0 vs 0.8333`。
   完整数字与指标定义见 `RESULTS.md` 与 `scripts/metrics.py`。

4. 任务问题查询：给 demo 输入加 3 个显式问题后，查询数 7→10，Q8/Q9 `answered`
   （匹配 2/4 个节点），Q10（quantum annealing）`no_result`；见
   `evidence/task_question_query.txt`。

5. 确定性：同输入两次独立运行，去除 `provenance` 后 payload 完全一致
   （`evidence/determinism_check.txt`，sha256 `8ca019bc…5062617`）。

6. 性能：`evidence/timing.txt` → `elapsed_seconds=0.1913`、节点 26、边 11、查询 7、
   `model_requests=0`、`result_json_bytes=343562`。

7. 异常输入（`evidence/abnormal_inputs.txt`）：空目录 `failed`、损坏 JSON 跳过并继续、
   仅 `material.json` 正常建图、空段落/假 PDF `partial`、扫描件 `parse_error`、缺 case.json 写出 `failed` 结果、
   输出路径是文件/不可写时捕获异常并警告；**所有情况都退出码 0**，不崩溃。

8. 鲁棒性/正确性测试（`evidence/robustness_enhancements.txt`，t1–t10）：内联标签被清掉；
   `SVM` 由同篇全称推断并合并、且定义传播到后段（t7）；类型头短语
   `language model` / `interphase film` 被抽出；被动句方向正确翻转（t4）；
   支持/矛盾冲突写入 `edge_conflicts`（t5）；增量加入第二篇时 step1 的
   12/12 个节点编号全部保留（t6）；“This study …” 识别为结论（t8）；
   JATS 表题注成为证据（t9）；外部 output_contract 全字段填充（t10）；
   无展开的跨篇同名缩写不误合并（t12）；长段落完整保留在证据索引（t13）；
   ACHIEVES 主语类型约束避免误归属（t14）；`coverage` 报告未出现的必需实体类型（t15）；
   否定关系不写正向边并记入 `negated_relations`（t16）；中文 task.md 问题可回答（t17）；
   以 --out 指向输入目录重复运行不会自我摄入、资源文件不被当论文（t18）；
   manifest 匹配失败时如实标记并写入 uncertainty（t19）。

9. 全新副本复跑：`cp -r /work/out /tmp/final_fresh14` 后运行入口脚本
   → 退出码 0，26 节点 / 11 边 / 7 查询，副本内文件数 50。

## 包自查（`evidence/package_check.txt`）

真实统计：`file_count=50`、总量 ≈0.65 MB（精确值见 `evidence/package_check.txt`）、
`max_file_bytes=343562`（`examples/demo_case/output/result.json`，<500 KB）、
`symlink_count=0`、`pycache_dirs=0`、`pyc_files=0`、顶层 `SKILL.md` 存在且
frontmatter `name`/`description` 合法。

## 如实说明没做到的部分

- **没有**运行平台隐藏的 3 个固定案例，也**没有**官方基础 Agent / 白板对照数据；
  `RESULTS.md` 的对照是本地可复现代理基线，不冒充官方增益分数。
- 两个 demo 都是**合成语料**（DOI 为 `10.9999/...` 占位），只验证接口、对齐、查询、
  增量与异常路径，不是真实科研结论。
- 抽取基于词典 + 词法规则，领域外实体/关系可能召回不足；不会用常识补造。
- 位置使用输入段落 ID，不推断 PDF 页码、图像像素或补充数据。
- 增量更新是「全量重算但节点编号稳定」，未实现持久化图数据库写入。
- 没有公开 GitHub 仓库，`GITHUB_URL.txt` 如实写 `N/A`。

## ENTRY-FIX

**原定位方式**：`src/reproduce.py` 直接假设 `HERE=包/src`、`ROOT=包`，把
`ROOT/scripts` 插入 `sys.path`。平台 ARM 打包后技能内容在 `outputs/`（镜像到
`results/`），入口被复制到包顶层 `src/reproduce.py`，此时 `ROOT/scripts` 不存在，
`from kgraph.build import build_result` 会 `ModuleNotFoundError`。

**改成候选表**：`_find_scripts()` 按顺序检查 `SKILL_SCRIPTS` 环境变量、`ROOT/scripts`、
`ROOT/outputs/scripts`、`ROOT/results/scripts`、`HERE/scripts`、`cwd/scripts`、
`cwd/outputs/scripts`，再向上最多 4 层各加 `scripts / outputs/scripts / results/scripts`；
以 `kgraph/__init__.py` 作为标志文件，命中即返回该目录。全部未命中时退回
`ROOT/scripts`，并在导入失败时把**所有搜索过的路径**打印到 stderr（退出码 3），
不再静默失败。

**三种布局的实际 exit code**（最终代码实测）：

| 布局 | 命令 | 结果 | exit |
|---|---|---|---|
| 开发目录 | `cd /work/out && python3 src/reproduce.py --case examples/demo_case/input/case.json --out /tmp/entry_dev` | `success` 26 节点 / 11 边 / 7 查询 | `0` |
| 全新副本 | `cp -r /work/out /tmp/entry_fresh && cd /tmp/entry_fresh && python3 src/reproduce.py --case examples/demo_case/input/case.json --out /tmp/entry_fresh_out` | `success` 26 / 11 / 7 | `0` |
| `/tmp/bsim` 提交包布局 | `cd /tmp/bsim && python3 src/reproduce.py --help` | 打印 usage，无 `ModuleNotFoundError` | `0` |
| `/tmp/bsim` 真实运行 | `cd /tmp/bsim && python3 src/reproduce.py --case outputs/examples/demo_case/input/case.json --out /tmp/bsim_out` | `success` 26 / 11 / 7 | `0` |

## PHASE3

**本轮改了什么**：新增标准库 PDF 后端 `scripts/kgraph/pdftext.py`（zlib + Tj/TJ 文本算子 + 间距），loader 在无 `pdftotext` 时自动回退并在结果写 `pdf_engine=stdlib` / `position_basis=pdf_generated_block_id`；修复真实 PDF 暴露的 CSV 控制字符崩溃（`_clean_text` 过滤控制字符、`csv.writer` 加 `escapechar`）；CLI 增加 `--in`、`--self-test`（16/16）、`--version`、`--json`、`--strict`、`--budget`；重活前先落 `status=partial` 并在预算到点中止；契约未识别字段进 `missing_fields`；新增包根 `SUMMARY.md` 与 `verify.sh`；为守住 50 文件上限，删除了 3 个示例导出（`edges.csv/graph.mmd/graph_report.md`），示例只保留 `result.json`。GAP 与真实实跑见交付目录外 `/work/GAP.md`、`/work/REAL-RUN.md`。

**真实论文**：3 篇 arXiv（BERT 双栏 16 页 / RoBERTa 13 页 / Attention 15 页）+ BERT+RoBERTa 双篇组合，最终代码全部 `success`：单篇 `284/76/7`、`251/60/7`、`156/38/7`，双篇 `527/136/7`（节点/边/查询），耗时 2.067s / 1.726s / 1.808s / 3.557s。改前 BERT 因无 PDF 后端为 `partial`、Attention 因 CSV 控制字符失败，均已在 `REAL-RUN.md` 记录；人工核对 3 条引文：2 条引文与关系合理，1 条引文真实但尾实体抽错（未包装成全对）。

**验证命令与实测退出码**（最终代码）：

| 布局 / 检查 | 命令 | 实测 |
|---|---|---|
| 开发树 | `python3 src/reproduce.py --in examples/demo_case/input/case.json --out /tmp/p3_dev` | `success 26/11/7`，exit 0 |
| 技能包 outputs+results | `cp -r /work/out/. /tmp/p3_bundle/outputs/`（results 同）→ `python3 /tmp/p3_bundle/outputs/src/reproduce.py --in ... --out /tmp/p3_bundle_out` | `success 26/11/7`，exit 0 |
| `/tmp/bsim` ARM bundle | 入口在 `/tmp/bsim/src/reproduce.py`、脚本在 `outputs/scripts/` → `python3 src/reproduce.py --help` 与真实运行 | `--help` exit 0；真实运行 `success 26/11/7` exit 0；`--self-test` 16/16 exit 0 |
| 一键验收 | `bash verify.sh` | `SELF-TEST OK 16/16`、demo `success 26/11/7`、`files=50 max=343562B total=689506B OK`，exit 0 |

**包规格**：`file_count=50`、`max_file_bytes=343562`（<500 KB）、`total_bytes=689506`（≈0.65 MB）、顶层 `SKILL.md` 存在、无符号链接、无 `__pycache__`/`*.pyc`（见 `evidence/package_check.txt`）。

**还没做**：未跑平台隐藏案例/官方白板；未达竞品 122 篇真实语料规模；未做封闭 17 项关系词表、Cypher 导出、合成 PDF 缺陷注入基准集、独立 unittest；stdlib PDF 对 CID/ToUnicode 字体与双栏阅读顺序仍有局限，规则抽取在真实论文上仍会误抽（已如实记录）。

## PHASE4

**改了什么**：把 `parse.status`（输入可读性 ok/partial/failed）与 `case_status`（合同完成度 complete/incomplete/blocked/failed）拆成两个状态，骨架一律 `incomplete`；新增 `output_contract_resolution`、`missing_information`、`answers[{page,locator,quote,numbers…}]`、带 locator 的 `document_structure`、实际执行的 `verification` 7 项检查，并把契约字段镜像到结果根；`SKILL.md` 重排为 `## Workflow → ## Validation → ## Failure modes → ## Budget`，frontmatter 保留 `name+description`；未知契约字段不再按名字猜语义，直接进 `missing_information` 并 `case_status=blocked`。

**验证命令与实测退出码**：

| 检查 | 命令 | 实测 |
|---|---|---|
| 开发树 | `python3 src/reproduce.py --in examples/demo_case/input/case.json --out /tmp/p4_dev` | `success 26/11/7`，exit 0 |
| 技能包 outputs+results | `/tmp/p4_bundle/outputs/src/reproduce.py --in …/examples/demo_case/input/case.json --out /tmp/p4_bundle_out` | `success 26/11/7`，exit 0 |
| `/tmp/bsim` ARM bundle | `cd /tmp/bsim && python3 src/reproduce.py --help`；真实运行；`--self-test` | 0；`success 26/11/7` 0；`SELF-TEST OK 16/16` 0 |
| 一键验收 | `bash verify.sh` | `SELF-TEST OK 16/16`、demo `success 26/11/7`、`files=50 max=343562B total=689506B OK`，exit 0 |

**全新临时副本跑示例案例的最后 15 行真实输出**（`cp -r /work/out /tmp/p4_fresh` 后在副本内运行）：

```
result=/tmp/p4_fresh_out/result.json
exit=0
parse.status = ok
case_status = complete
case_status_reason = 全部必填项已填，且逐字引用/数字溯源等检查通过。
graph = 26 nodes / 11 edges
answers = 24 verified = 24
mirrored_fields = ['case_id', 'status', 'answer', 'graph', 'queries', 'evidence', 'uncertainty', 'change_records']
verification: required_fields_present pass - filled=8/8
verification: contract_coverage pass - 8/8 fields resolved
verification: quote_verbatim pass - checked=24 verified=24
verification: number_provenance pass - checked=0 verified=0
verification: locator_present pass - with_locator=24/24
verification: table_consistency pass - 0 table answer(s)
verification: missing_information_declared pass - missing=0 declared=0
```

**状态拆分实测**：构造「输入可读、但必填项 `table_accuracy_answer` 答不出」的用例，
输出 `parse.status=ok` + `case_status=blocked` + `status=partial`，`missing_information`
1 条，`missing_information_declared` pass（见 `evidence/robustness_enhancements.txt`
test20）；真实 BERT PDF 输出 `parse.status=ok` + `case_status=incomplete`，因为
`number_provenance checked=11 verified=9`，没有硬写 complete。

**包规格**：见 `evidence/package_check.txt`（≤50 文件、单文件 ≤500KB、总计 ≤2MB、顶层
`SKILL.md`、无 `__pycache__`/`*.pyc`）。

**还没做**：没有原 PDF 页码，`answers.page` / `document_structure.page` 只能为
`null` 并给 locator；本批没有表格类答案，`table_consistency` 实测为 0 条；未跑平台
隐藏案例/官方白板；规则抽取在真实论文上仍可能误抽，校验会把不达标的案例标成
`incomplete`，不假装完成。
