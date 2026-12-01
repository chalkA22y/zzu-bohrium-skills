# 查询：至少 3 个真实执行、带证据、能报告“无法确定”

实现：`scripts/kgraph/query.py`。每次构建都会真实执行下列查询，结果写入
`result.json` 的 `queries[]`，不是事后填的示例。

| id | 问题 | 方法 | 可能的 status |
|-|-|-|-|
| Q1 | 每篇论文贡献哪些实体？哪些跨篇合并、哪些保留分离？ | 按 `paper_ids` 统计，列 merged / not_merged / conflicts | answered |
| Q2 | 某关系类型（默认边最多的一类）的边、方向、条件是什么？ | 过滤 `edge.type`，输出子图节点与每条边的 cue/condition/短引 | answered / no_result |
| Q3 | 度数最高实体的邻接子图与支撑证据？ | 取中心节点所有入射边与邻居 | answered / no_result |
| Q4 | 哪些别名合并了、依据是什么？哪些不能合并？ | 读取 `alignment` | answered / no_result |
| Q5 | 作者自述结论有哪些、出自哪段？ | 过滤 `CONCLUSION` 节点 | answered / no_result |
| Q6 | 语料是否报告了某个未出现的实体/关系？ | 在节点标签中做精确子串检索 | answered / **no_result** |
| Q7 | 哪些关系是证据**无法确定**的？ | 同句共现但无线索的实体对 + `weak` 边 + `unresolved_edges` + 跨篇未合并术语 + `edge_conflicts` + `negated_relations` | answered / no_result |
| Q8+ | 输入显式问题（`case.json` 的 questions/queries/tasks 或 `task.md` 中含 `?`/`？` 的句子） | 英文关键词 + 中文领域词/实体类型提示，匹配节点与短引，取入射边 | answered / **no_result** |

## 无法确定的关系（Q7）

Q7 单独输出图谱的**边界**，不把这些内容写成事实：

- `cooccurrence_without_cue`：同一段原文/短引里共同出现、但没有显式线索词的实体对；
- `weak_edges`：所在句含 may/might/suggest 等 hedge 词、`evidence_strength=weak` 的边；
- `unresolved_edges`：端点未能物化、因此没有写入图谱的候选边；
- `cross_paper_not_merged`：跨篇同名但按规则不合并的术语（如通用材料/指标）；
- `edge_conflicts`：关系证据互相冲突（支持 vs 矛盾、互称优于、数值不一致）；
- `negated_relations`：原句被否定的关系（如 did not outperform），未写正向边。

因此至少 3 个查询即可覆盖「结果子图 + 支撑证据 + 无法确定的关系」三项。

## 任务问题优先

若 `case.json` 提供 `questions / queries / research_questions / tasks / qa`，或
`task.md` 中有以 `?` 或全角 `？` 结尾的句子，构建时会为每个问题（最多 4 个）追加一条 Q8+ 查询。中文实体类型词（方法/材料/指标/结论…）会匹配对应类型的节点，中文领域词（准确率/分类/对齐…）会映射为英文关键词。
它同样输出匹配节点、结果边、原文证据和不确定性；关键词无匹配时返回 `no_result`，
不会用语义常识补造答案。没有显式问题时仍固定输出 Q1–Q7。

## 每条查询的字段

```json
{
  "id": "Q2",
  "question": "...",
  "method": "可复现的计算说明",
  "status": "answered | no_result",
  "result": {"relation_type": "...", "edge_count": 3, "edges": [...]},
  "evidence": [
    {"source_id": "...", "paper_id": "P1", "paragraph_id": "...",
     "locator": "...#...", "quote": "...", "relation": "...",
     "subject": "...", "object": "...", "condition": "...",
     "attribution": "author_self | reported_by_other | paper_statement",
     "strength": "strong"}
  ],
  "uncertainty": ["..."]
}
```

## “查不到”的处理

- Q6 使用一个语料中不存在的探针；确认无命中时 `status="no_result"`，
  `uncertainty` 写明“没有找到该实体；图谱不据此补全或猜测”。
- 如果某关系类型没有边，Q2 返回 `no_result` 并列出当前可用的关系类型，而不是
  硬造一条边。
- 查询结果里的弱证据（hedge 句）会在 `uncertainty` 中单独提示。

## 自定义查询

图以普通 JSON 暴露为 `result["graph"]`，可直接用 Python/jq 查询，例如：

```bash
jq '.graph.edges[] | select(.type=="USES") | {subject_label,object_label,locator}' result.json
```

或把 `result["graph"]` 导入 Neo4j / NetworkX。`graph.dot` 与 `graph.mmd` 可直接
渲染为可读图谱。
