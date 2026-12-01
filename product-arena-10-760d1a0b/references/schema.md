# Schema：节点、边与证据字段

## 节点类型（node.type）

| type | 含义 | 主要来源 |
|-|-|-|
| `PAPER` | 一篇论文本身，承载元数据与作者关系 | corpus-manifest / 论文头部 |
| `RESEARCHER` | 论文作者 | corpus-manifest 或 JATS `contrib` |
| `MATERIAL` | 材料、样品、化学式、合金、膜、生物分子 | 词典 / 化学式 / 缩写定义 / 专名 |
| `METHOD` | 方法、模型、算法、谱学或实验流程 | 词典 / 缩写定义 / 专名 / 名词短语 |
| `TASK` | 任务、应用目标（分类、预测、对齐等） | 词典 / 缩写定义 |
| `METRIC` | 指标名（accuracy、F1、RMSE 等） | 词典；可带 `reported_values` |
| `DATASET` | 数据集 / benchmark / corpus | 专名 + 邻近 dataset 线索 |
| `CONCLUSION` | 作者自述结论句（一句一个节点，不跨篇合并） | 第一人称 + 结论动词 |
| `CONCEPT` | 无法可靠归类的真实专名 | 专名抽取，保守兜底 |

## 节点字段

```json
{
  "id": "ent_method_20a5347b3f4b",
  "type": "METHOD",
  "label": "DesalNet",
  "canonical": "DesalNet",
  "canonical_key": "desalnet",
  "aliases": ["DesalNet"],
  "paper_ids": ["P1", "P2"],
  "sources": [
    {
      "source_id": "10.xxxx/xxx",
      "paper_id": "P1",
      "paragraph_id": "demo-p1-002",
      "section": "Methods",
      "locator": "10.xxxx/xxx#demo-p1-002",
      "quote": "We used DesalNet for classification ...",
      "surface": "DesalNet",
      "id_source": "source",
      "evidence_strength": "strong"
    }
  ],
  "reported_values": ["95.2%"],
  "mention_count": 2,
  "degree": 3
}
```

- `id`：`ent_<type>_<sha1(type|canonical_key)[:12]>`；非合并的后续论文节点追加
  `_<sha1(paper_id)[:6]>`，以保证主论文节点编号稳定。
- `source_id`：优先 DOI，其次 manifest 的 `source_hash` / 文件名。
- `paragraph_id`：一律使用输入提供的段落 ID。`id_source="generated"` 明确表示
  源文件没有段落 ID，**不能**当作 JATS 段落 ID 或 PDF 页码。
- `locator`：`source_id#paragraph_id`，可直接回查。
- `evidence_strength`：`strong`（词典/定义/化学式命中或明确动词）、`moderate`、
  `weak`（句中含 may/might/suggest 等 hedge 词）。
- `attribution`（结论节点与所有边）：`author_self`（句含 we/our，作者自述）、
  `reported_by_other`（句含 `[n]` / `et al.` / `(Author, year)` 等引用标记）、
  `paper_statement`（论文陈述但无第一人称/引用标记）。

## 关系类型（edge.type）

| type | 方向 | 典型线索词 |
|-|-|-|
| `USES` | 主体 → 被使用对象 | use / used / employ / apply / adopt |
| `USED_FOR` | 方法/论文 → 任务 | “for / to <task>” 且对象为 TASK |
| `BASED_ON` | 主体 → 基础 | based on / derived from / rely on |
| `OUTPERFORMS` | 主体 → 被超越对象 | outperform / better than / superior to / exceed |
| `COMPARES_WITH` | 主体 → 对照对象 | compare / versus / vs. / relative to |
| `SUPPORTS` | 主体 → 被支持对象/指标 | support / consistent with / confirm |
| `CONTRADICTS` | 主体 → 被反驳对象/指标 | contradict / inconsistent with / conflict with |
| `PROPOSES` | 论文/主体 → 新对象 | propose / present / introduce / develop |
| `EVALUATES_WITH` | 主体 → 指标/数据集 | evaluate / assess / measure / benchmark |
| `ACHIEVES` | 主体 → 指标（可带 value） | achieve / reach / attain / obtain |

## 边字段

```json
{
  "id": "edge_...",
  "type": "ACHIEVES",
  "subject": "ent_method_...",
  "object": "ent_metric_...",
  "subject_label": "DesalNet",
  "object_label": "accuracy",
  "direction": "subject->object",
  "cue": "achieved",
  "condition": "on the held-out test set",
  "attribution": "author_self",
  "voice": "active",
  "paper_id": "P1",
  "source_id": "10.xxxx/xxx",
  "paragraph_id": "demo-p1-003",
  "locator": "10.xxxx/xxx#demo-p1-003",
  "quote": "DesalNet achieved an accuracy of 95.2% ...",
  "id_source": "source",
  "evidence_strength": "strong",
  "value": "95.2%"
}
```

**没有显式线索词就没有边。** 仅在同一句共现的两个实体不会被连边。

- `voice`：`active` 或 `passive`。被动句 `A was outperformed by B` 会被识别并
  翻转方向为 `B OUTPERFORMS A`（仅对语义主体可由 “by” 恢复的关系类型：OUTPERFORMS /
  SUPPORTS / CONTRADICTS / PROPOSES / ACHIEVES）。
- `alignment.edge_conflicts`：关系证据冲突记录（同一对实体 SUPPORTS vs CONTRADICTS、
  互称 OUTPERFORMS、或 ACHIEVES 数值不一致），保留双方原始边并标记，不强行择一。
- `alignment.negated_relations`：原句被否定的关系（如 “did not outperform”），
  不写正向边，保留原文短引供复核。

## result.json 顶层字段

`case_id`、`status`、`run_status`、`task`、`input_summary`、`reading_result`、
`graph{nodes,edges,schema}`、`entities`、`relations`、`queries`、`sources`、
`evidence`、`alignment`、`incremental_update`、`uncertainty`、`limitations`、
`change_records`、`provenance`、`output_contract`、`coverage`、`parse`、
`case_status`、`missing_information`、`answers`、`document_structure`、
`verification`、`output_contract_resolution`、`mirrored_fields`。

### 两个状态（互不替代）

- `parse.status`：输入能不能读，`ok / partial / failed`。
- `case_status`：合同必填项答没答完，`complete / incomplete / blocked / failed`。
  骨架一律 `incomplete`；有必填项缺失 → `missing_information` + `blocked`；
  只有全部必填项已填且 `verification` 全 pass 才是 `complete`。
- 兼容字段 `status`：`complete→success`、`blocked/incomplete→partial`、
  `failed→failed`，避免出现「status=success 但必填项空着」。

### 可核验结构

- `answers[]`：`{field, query_id, value, page, locator, paragraph_id, source_id,
  quote, numbers_in_answer, numbers_in_quote, quote_verbatim, numbers_traced}`。
- `document_structure`：标题/作者/摘要/章节/图表题注/公式/参考文献，逐条带
  `locator`；材料没有原 PDF 页码时 `page=null` 并说明。
- `verification[]`：实际执行的检查，逐条 `pass/fail` + 计数。
- `output_contract_resolution`：`{field, filled, source, value_kind}`；
  未识别字段不猜语义，直接进 `missing_information`。
- `mirrored_fields`：已镜像到结果根的契约字段名。

`evidence.paragraph_index` 保存**完整段落文本**（不截断），用于把每条边的 `quote`
回查到原段落。`alignment.edge_conflicts` 保存关系证据冲突。

`status` 取值：`success`（有实体且有带证据边）、`partial`（可解析但无边/无正文）、
`failed`（没有可解析材料）。任何状态都会写出 result.json。
