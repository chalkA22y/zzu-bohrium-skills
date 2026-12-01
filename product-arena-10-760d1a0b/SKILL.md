---
name: lit-kg-evidence
description: Build an evidence-bound literature knowledge graph from supplied paper materials (case.json plus JSON/JATS/PDF). Use when asked to extract entities and relations, bind every node/edge to a source paragraph and verbatim quote, align aliases across papers without false merges, run real graph queries, or incrementally add a paper. Writes result.json with separate parse.status and case_status, evidence/verification records, document_structure, contract field resolution, and honest missing_information.
---

# lit-kg-evidence

把输入的论文材料转成**可回查的实体-关系图**：每个节点/边都带
`source_id + paragraph_id + locator + 原文短引`。**先读 `case.json` 的
`output_contract`（以及可能的 `output_contract_resolution`），抠出确切字段名 /
JSON key**；本文与 `references/` 是方法说明，字段语义以契约为准，不按字段名猜。

## Workflow

1. **读契约与输入**：读取 `case.json`、`output_contract` /
   `output_contract_resolution`、`task.md` 与同目录材料；字段名从契约的 `field`
   原样取，不从字段名猜语义。缺少 `case.json` 也写失败结果并以退出码 0 结束。
2. **建骨架（一律未完成）**：重活前先写 `status=partial`、`parse.status=partial`、
   `case_status=incomplete` 的骨架到 `--out/result.json`；预算到点保留该骨架。
3. **解析材料**：支持 `corpus-manifest.json`、`primary/secondary-material.json`、
   JATS/XML、TXT/MD、PDF。PDF 优先系统 `pdftotext`，缺失时用自带标准库
   `pdftext`；无文本则报扫描件/不可提取，不伪造。段落 ID 用源值；缺失时生成并标
   `id_source=generated`，不冒充 JATS id 或 PDF 页码。
4. **抽取实体/关系**：只从真实 span 抽实体（研究者/材料/方法/任务/指标/结论等），
   只在线索词存在时建边并记录方向、`condition`、`cue`、`attribution`、`voice`；
   共现不建边，否定句不写正向边，冲突证据并列进 `edge_conflicts`。
5. **跨篇对齐**：规范化后比较；合并写 `merge_decisions[].basis`，通用术语/同名冲突/
   无展开短缩写写 `conflicts / not_merged / ambiguous_acronym_cross_paper`。
6. **执行查询**：固定执行 Q1–Q7（含 `no_result` 与「无法确定的关系」），输入有显式
   问题时追加 Q8+；每条查询都带结果子图、证据与不确定性。
7. **写答案与结构**：为查询证据生成 `answers[]`（每条带 `page`、`locator`、
   `paragraph_id`、`quote`、`numbers_in_answer`、`numbers_traced`）；生成带 locator
   的 `document_structure`（标题/作者/摘要/章节/图表题注/公式/参考文献）。
8. **按校验定状态**：生成 `output_contract_resolution`（逐字段 filled/source），
   缺必填项写 `missing_information`；运行 `verification` 逐条 pass/fail。
   只有全部必填项已填且检查全过才写 `case_status=complete`；缺项写
   `blocked`，解析失败写 `failed`，其余 `incomplete`。`parse.status` 单独表示
   输入能否读（ok/partial/failed）。
9. **落盘与导出**：写 `result.json`，并在可写时导出 `graph.json / nodes.csv /
   edges.csv / graph.dot / graph.mmd / graph_report.md`；契约字段同时镜像到结果根。

## Validation

实际执行并写入 `result.verification[]` 的检查（每项 `pass/fail` + 计数）：

1. `required_fields_present`：契约必填字段是否都有值（`filled=n/n`）。
2. `contract_coverage`：`output_contract_resolution` 是否覆盖全部契约字段。
3. `quote_verbatim`：`answers[]` 的短引是否逐字出现在 `evidence.paragraph_index`
   对应段落（`checked=N verified=M`）。
4. `number_provenance`：答案中的每个数字是否都能在引用中找到（表格答案另查
   `table/row/column/value` 一致性）。
5. `locator_present`：每条答案是否有 `paragraph_id + locator`。
6. `table_consistency`：表格答案的 table/row/column/value 是否一致（无表格答案时
   记录 `0 table answer(s)`）。
7. `missing_information_declared`：每个缺失必填项是否都有 `missing_information`
   条目（`object_not_present / not_reported_in_source / parse_failed`）。

自检：`python src/reproduce.py --self-test` 打印 `SELF-TEST OK 16/16`；
`bash verify.sh` 跑自检 + demo + 包规格。

## Failure modes

| 症状 | 动作 |
|---|---|
| `case.json` 缺失/损坏 | 写 `status=failed`、`parse.status=failed`、`case_status=failed`，说明原因，退出码 0 |
| 材料只有元数据/无正文 | `parse.status=partial`，实体照常导出、不建无证据边；`case_status` 按必填项判 blocked/incomplete |
| PDF 无 `pdftotext` | 回退 stdlib `pdftext`；仍无文本则 `parse_error` 扫描件/不可提取 |
| PDF 控制字符导致导出失败 | 文本清洗去控制字符，CSV 加 `escapechar`，导出失败不影响 `result.json` |
| manifest 匹配失败 | `manifest_matched=false` + `uncertainty`，不把别的记录硬套 |
| 同名/缩写冲突 | 独立节点 + `conflicts`；无展开短缩写 `ambiguous_acronym_cross_paper` |
| 关系被否定/互相冲突 | 否定进 `negated_relations`，冲突进 `edge_conflicts`，不写正向/唯一答案 |
| 必填项答不出 | 写 `missing_information`，`case_status=blocked`，不编造 |
| 输出目录不可写/内部异常 | 捕获异常，写失败结果或明确警告，退出码 0/1，不抛 traceback |

## Budget

单次运行预算：**900 秒 / 64 次模型请求 / 单次回复 16k tokens**。本技能是确定性
Python 管线，**0 次模型请求**；`--budget`（默认 900，可用 `KG_BUDGET` 覆盖）到点会
中止并保留已落盘的 partial 结果。重活前先写骨架，保证预算结束时磁盘上一定有可用
`result.json`。

## More

- `README.md`：完整用法与目录；`SUMMARY.md`：一页速览
- `references/schema.md`、`extraction.md`、`alignment.md`、`query.md`、
  `incremental_and_export.md`、`operations.md`
- `RESULTS.md`：真实运行证据与对照
