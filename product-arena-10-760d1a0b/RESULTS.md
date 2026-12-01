# RESULTS — 实测结果与同输入对照

> 本文所有数字均来自本目录 `evidence/` 中**刚刚真实跑出的输出**。没有平台隐藏
> 案例或官方白板数据，本文件不声称任何官方分数。文中的 demo 语料是**合成的**，
> DOI 与数值为占位，只用于验证接口与管线，不代表真实科研结论。

## 1. 环境

- Python：3.10.6（`evidence/timing.txt` 同次运行环境）
- 依赖：标准库；无第三方包、无网络、无模型请求
- 入口：`src/reproduce.py`；核心：`scripts/kgraph/`
- 运行预算：单次 0 次模型请求，远低于 64 次上限

## 2. 案例 1（合成演示，跨篇 + 冲突）

命令（真实执行）：

```bash
python src/reproduce.py --case examples/demo_case/input/case.json --out examples/demo_case/output
```

输出（`evidence/skill_demo_run.txt`）：

```
case_id=demo-synthetic-001 status=success nodes=26 edges=11 queries=7
result=examples/demo_case/output/result.json
```

图统计（从 `examples/demo_case/output/result.json` 读取）：

| 项目 | 值 |
|-|-|
| 节点数 | 26（其中 2 个 PAPER） |
| 边数 | 11 |
| 实体类型 | CONCLUSION 2 / DATASET 1 / MATERIAL 5 / METHOD 3 / METRIC 4 / PAPER 2 / RESEARCHER 5 / TASK 4 |
| 关系类型 | ACHIEVES / COMPARES_WITH / CONTRADICTS / OUTPERFORMS / SUPPORTS / USED_FOR / USES |
| merge_decisions | 5（1 组合并 + 4 组不合并） |
| conflicts | 1（`ML`：machine learning vs membrane layer） |
| not_merged | 4（accuracy / carbon nanotube / graphene oxide / stability） |
| incremental steps | 2（step1 新增 11，step2 新增 9 / 合并 1 / 冲突 1） |
| queries | 7（6 个 answered，Q6 一个 no_result） |
| edge attribution | author_self / paper_statement（句含引用标记时为 reported_by_other） |

图统计与对齐/查询状态的机器可读摘要见 `evidence/demo_result_summary.json`（由
`examples/demo_case/output/result.json` 直接提取，未改数字）。

关键行为（均可在 result.json 中逐条回查）：

- `DesalNet` 在两篇都作为方法出现，合并为 `ent_method_20a5347b3f4b`，
  `paper_ids=["P1","P2"]`，两条来源都保留。
- `Graphene oxide`、`carbon nanotube`、`accuracy`、`stability` 虽跨篇同名，但属于
  通用术语，**不合并**，各自保留论文级节点（`basis=generic_term_cross_paper`）。
- `ML` 在第一篇展开为 machine learning、第二篇为 membrane layer，记为
  `SAME_NAME_DIFFERENT_REFERENT` 冲突，不合并。
- 11 条边全部有显式线索词、方向、`condition`、`attribution`、`voice` 和原文短引；共现不建边。
- Q7 专门列出**无法确定的关系**：本例 `undetermined_total=19`
  （同句共现无线索 15、weak 0、端点缺失 0、跨篇同名未合并 4、证据冲突 0），
  均为未写入图谱的候选项。
- `coverage` 显式区分「已出现 / 未出现」的必需实体与关系类型（本例实体 6/6；
  关系缺 BASED_ON / PROPOSES / EVALUATES_WITH，按未报告处理，不补造）。
- 否定句（`did not outperform` / `failed to improve`）不写正向边，改记
  `alignment.negated_relations` 并在 Q7 报告；`not only` 不当作否定。
- 若输入提供显式问题，会追加逐题查询。真实运行示例（`evidence/task_question_query.txt`）：
  给 demo 输入加 3 个问题后，查询数 7→10；Q8/Q9 `answered`（分别匹配 2/4 个节点），
  “quantum annealing” 问题（Q10）为 `no_result`，未编造答案。
- 中文 `task.md`（含全角 `？`）也能驱动查询：中文实体类型词（方法/材料/指标/结论…）
  映射到节点类型，中文领域词（准确率/分类/对齐…）映射到英文关键词；实测 t17。

## 3. 同输入对照：skill vs 本地无技能代理基线

**重要**：平台会用其固定白板运行“基础 Agent vs Skill Agent”。本仓库无法访问该
隐藏白板，因此这里提供一个**可复现的本地代理基线**（`scripts/baseline_naive.py`）：
相同输入、相同通用词典，但按“无技能”方式工作——实体按（论文, 精确 surface）建
节点、关系全部是同句共现的无向 `RELATED_TO`、无跨篇对齐、无冲突记录、无增量、
只有一个平铺查询。它**不是**平台官方基线，只是让读者能自己重算差距。

复现命令：

```bash
python src/reproduce.py    --case examples/demo_case/input/case.json --out /tmp/skill
python scripts/baseline_naive.py --case examples/demo_case/input/case.json --out /tmp/base
python scripts/metrics.py --a /tmp/skill/result.json --b /tmp/base/result.json \
  --out /tmp/comparison.json
```

实测（`evidence/metrics_comparison.json`，由 `scripts/metrics.py` 计算）：

| 指标 | skill | 本地代理基线 | 差值 | 含义 |
|-|-:|-:|-:|-|
| required_type_coverage | 1.0000 | 0.8333 | +0.1667 | 6 类必需实体类型覆盖 |
| node_evidence_rate | 1.0000 | 1.0000 | 0 | 节点带 source+paragraph+quote |
| edge_evidence_rate | 1.0000 | 1.0000 | 0 | 边带证据字段 |
| verifiable_edge_rate | 1.0000 | 1.0000 | 0 | 短引确为所引段落子串 |
| cued_edge_rate | 1.0000 | 0.0000 | +1.0000 | 有线索词+方向的关系占比 |
| directed_cued_edges | 11 | 0 | +11 | 有方向、有线索的边 |
| undirected_cooccurrence_edges | 0 | 20 | −20 | 纯共现边（越多越危险） |
| relation_type_count | 7 | 1 | +6 | 关系类型数 |
| alignment_record_count | 10 | 0 | +10 | 合并+冲突+不合并记录数 |
| merge_decision_count | 5 | 0 | +5 | 对齐决策 |
| conflict_count | 1 | 0 | +1 | 同名冲突被识别 |
| cross_paper_merged_nodes | 1 | 0 | +1 | 跨篇合并节点 |
| query_count | 7 | 1 | +6 | 真实执行查询数（含 Q7 无法确定的关系） |
| has_at_least_3_queries | true | false | +1 | 满足 ≥3 查询 |
| queries_with_evidence | 6 | 1 | +5 | 带支撑证据的查询数 |
| queries_with_subgraph | 4 | 0 | +4 | 结果里含子图/匹配节点/边的查询数 |
| queries_with_uncertainty | 3 | 0 | +3 | 显式说明不确定性的查询数 |
| has_undetermined_query | true | false | +1 | 是否有专列无法确定关系的查询（Q7） |
| undetermined_total | 19 | 0 | +19 | Q7 报告的无法确定关系总数 |
| no_result_handled | true | false | +1 | 无结果优雅降级（Q6） |
| incremental_steps | 2 | 0 | +2 | 增量步骤 |
| has_incremental_id_stability | true | false | +1 | 增量步骤是否记录编号稳定性 |
| attribution_edges | 11 | 0 | +11 | 带自述/转述标注的边数 |
| manifest_matched_papers | 2 | 0 | +2 | 成功匹配 manifest 的论文数 |
| uncertainty_count | 6 | 0 | +6 | 显式不确定性 |
| duplicate_label_count | 4 | 6 | −2 | 重复标签（skill 的 4 个是有意的通用术语跨篇分离） |

指标定义（`scripts/metrics.py` 中可直接查看实现）：

- `required_type_coverage = |types ∩ {RESEARCHER,MATERIAL,METHOD,TASK,METRIC,CONCLUSION}| / 6`
- `node_evidence_rate = 至少一条 source 同时有 source_id+paragraph_id+quote 的非 PAPER 节点数 / 非 PAPER 节点数`
- `edge_evidence_rate = 有 source_id+paragraph_id+quote 的边数 / 边数`
- `verifiable_edge_rate = 短引规范化后是其 paragraph_index 文本子串的边数 / 边数`
- `cued_edge_rate = 方向为 subject->object 且 cue 非空的边数 / 边数`
- `alignment_record_count = len(merge_decisions)+len(conflicts)+len(not_merged)`
- `queries_with_subgraph = result 里 edges / result_edges / neighbors / subgraph_nodes /
  matched_nodes 等非空列表的查询数`
- `undetermined_total = Σ queries[].result.undetermined_total`
- `has_incremental_id_stability = 任一步 incremental_update.steps[].id_stability 非空`
- `attribution_edges = 带 attribution 字段的边数`
- 其余为计数。

**如何解读**：基线边更多（20 vs 11），但全部是无向共现、没有线索词/方向/条件，
按题目“不能把共现当成直接证据”属于噪声；skill 的 11 条边全部可核验、有方向、
带适用条件。基线的 6 个重复标签来自 GO vs graphene oxide 等别名未归一，skill 的
4 个重复标签来自**故意不合并**的通用材料/指标（每题都记录在 `not_merged`）。

## 4. 案例 2（不同主题，验证泛化）

命令：

```bash
python src/reproduce.py --case examples/demo_case2/input/case.json --out /tmp/kg_case2
```

输出（`evidence/case2_run.txt` / `evidence/case2_summary.json`）：

```
case_id=demo-synthetic-002 status=success nodes=18 edges=9 queries=7
```

- 18 节点、9 边、7 查询；关系类型 ACHIEVES 2 / COMPARES_WITH / PROPOSES / USED_FOR 3 / USES 2。
- `KGGraph` 两篇合并（`merged`）；`bert`、`entity alignment`、`f1 score` 作为通用
  术语跨篇不合并（`not_merged`）。
- 增量：step1（P1）新增 10 个概念，step2（P2）新增 3 个、合并 1 个、冲突 0 个。
- 说明同一管线在 NLP 主题上也能形成带证据图，不依赖 demo1 的材料名词表。

## 5. 可靠性与确定性

- 确定性（`evidence/determinism_check.txt`）：同输入两次独立运行，
  去除 `provenance`（含时间戳）后 `payload_identical_excluding_timestamp=True`，
  规范化 payload sha256 = `8ca019bc709bb342169544fabc006835d0a38ff94c99a6734bea2de615062617`。
- 性能（`evidence/timing.txt`）：`elapsed_seconds=0.1913`，节点 26、边 11、查询 7，
  `model_requests=0`，`result_json_bytes=343562`。
- 异常输入（`evidence/abnormal_inputs.txt`）：空目录 → `failed`；损坏 JSON → 跳过该
  文件并继续；仅 `material.json` → 正常建图；空段落 → `partial`；假 PDF →
  `parse_error:no_pdftotext_available` + `partial`；模拟 `pdftotext` 返回空文本的扫描件
  → `parse_error:no_extractable_text_possibly_scanned_or_image_pdf`；缺 case.json →
  写出 `failed` 结果并退出码 0；输出路径本身是文件/不可写 → 捕获异常、明确警告、
  退出码 0，不抛栈。**全部情况都退出 0、不崩溃；可写时写出结果。**
- manifest 绑定（`evidence/robustness_enhancements.txt` t19）：论文与 manifest 记录
  匹配失败时 `paper_summary[].manifest_matched=false`，并在 `uncertainty` 说明
  DOI/作者可能缺失，绝不把别的记录硬套过来。
- 自述/转述与方向（`evidence/robustness_enhancements.txt`）：t2 中 “SVM achieved accuracy”
  标 `paper_statement`，“We used …” 标 `author_self`；t4 被动句正确翻转为
  `voice=passive`；t5 支持/矛盾冲突写入 `edge_conflicts`；t6 增量加入第二篇时
  step1 的 12/12 个节点编号全部保留；t7 缩写定义传播到后段并连出关系；
  t8 “This study demonstrates …” 被识别为结论；t9 JATS 表题注（`section=Results / table-wrap`）
  成为可回查证据；t10 外部 `output_contract.json` 的 `required` 字段全部填充；
  t11 大写短语只保留真实 span；t12 无展开的跨篇同名缩写不误合并；
  t13 长段落完整保留在 `paragraph_index`（1924 字符，短引可查）；
  t14 ACHIEVES 主语类型约束避免把 TASK 误当指标提出者；
  t15 `coverage` 明确报告未出现的必需实体类型（RESEARCHER/MATERIAL/CONCLUSION），
  并在 `uncertainty` 写明不补造。
  t16 “did not outperform” 不生成正向边、记入 `negated_relations`，而 “not only”
  仍正常建边。
  t17 中文 task.md 的 3 个问题（方法/准确率/材料）全部 `answered`。
  t18 以 `--out` 指向输入目录连跑两次仍为 26 节点（不自我摄入 result.json），
  输入中的 `entities.json` / `output_contract.json` 不被当成论文。
  t19 manifest 只有一条记录却有两篇论文、或标题完全不匹配时，不把同一作者强套给
  两篇，`manifest_matched=False` 并写入 uncertainty。

## 6. 没做到 / 限制

- **没有**运行平台隐藏的 3 个固定案例，也没有官方基础 Agent / 白板对照数据；
  上面的对照是本地代理基线，不能冒充官方增益分数。
- 两个 demo 均为合成语料，只验证接口、对齐、查询、增量与异常路径，不构成科研结论。
- 抽取基于词典+词法规则；领域外实体/关系可能召回不足（不会伪造）。
- 位置是输入段落 ID，不推断 PDF 页码、图像或补充数据。
- 增量更新当前为“全量重算但编号稳定”，未实现持久化图数据库写入。

## 7. 真实 PDF 实跑（PHASE3，本轮新增）

本机没有 `pdftotext`，因此新增标准库 `scripts/kgraph/pdftext.py`（zlib + 文本算子 +
TJ 间距）。三篇真实 arXiv 论文（PDF 放在 `/work/papers/`，**不在交付包**）实测：

| 论文（arXiv） | 页数 | 状态 | 节点 | 边 | 查询 | 文本块 | 耗时 |
|---|---:|---|---:|---:|---:|---:|---:|
| 1810.04805v2 (BERT，双栏) | 16 | success | 284 | 76 | 7 | 20 | 2.067s |
| 1907.11692v1 (RoBERTa) | 13 | success | 251 | 60 | 7 | 13 | 1.726s |
| 1706.03762v7 (Attention) | 15 | success | 156 | 38 | 7 | 21 | 1.808s |
| BERT + RoBERTa 双篇 | 29 | success | 527 | 136 | 7 | 33 | 3.557s |

双篇对齐：`merge_decisions=39 / conflicts=21 / not_merged=31 / cross_paper_merged_nodes=8`。
文本层对照（仅验证用，不进包）：BERT stdlib 63,922 字符 0.174s vs pypdf 64,119 字符
0.828s；RoBERTa 48,464/0.104s vs 48,730/1.067s；Attention 36,484/0.948s vs
39,614/0.884s。改前失败与人工核对 3 条产出的结论见交付目录外的 `/work/REAL-RUN.md`：
2 条引文与关系合理，1 条引文真实但尾实体抽错（未包装成全对）。

## 8. 两个状态与可核验结构（PHASE4）

- demo：`parse.status=ok`、`case_status=complete`；`answers=24` 且
  `quote_verbatim checked=24 verified=24`；`verification` 7 项全部 pass；
  8 个契约字段写入 `output_contract_resolution` 并镜像到结果根。
- 构造「输入可读但必填项答不出」：`parse.status=ok`、`case_status=blocked`、
  `missing_information` 1 条（`not_reported_in_source`），没有写成 success。
- 数字溯源用例：`number_provenance checked=5 verified=5`。
- 真实 BERT PDF：`parse.status=ok`、`case_status=incomplete`，因为
  `number_provenance checked=11 verified=9`（两个标签数字不在短引中），
  校验如实拦下，没有强行 complete。
