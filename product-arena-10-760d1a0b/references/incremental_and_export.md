# 增量更新与图谱导出

实现：`scripts/kgraph/build.py` 的 `_incremental()` 与 `_export()`。

## 1. 增量策略

论文按 `primary` → `secondary` 顺序处理（`loader.py` 会强制主论文排在最前，避免
根 DOI/标题/作者被套到第二篇）。

- 节点 id = `ent_<type>_<sha1(type|canonical_key)[:12]>`，与论文加入顺序无关。
- 主论文先建立的节点，在加入第二篇时：
  - 若可核验地是同一概念 → 向**同一个节点**追加 `paper_ids` 和 `sources`，编号不变；
  - 若是通用术语 / 同名冲突 / 类型冲突 → 保持分离，后续论文的节点追加
    `_<sha1(paper_id)[:6]>`，不覆盖主论文编号；
  - 若是新概念 → 新节点。
- 每条新增边带自己的 `paper_id / source_id / paragraph_id / quote`。

`incremental_update.steps[]` 每步记录：

```json
{
  "step": 2,
  "paper_id": "P2",
  "source_id": "10.xxxx/second",
  "new_concepts": ["...", "..."],
  "new_node_ids": ["ent_...", "..."],
  "new_node_count": 9,          # demo step2 实测值
  "concepts_shared_with_previous_papers": ["desalnet", "accuracy", "..."],
  "merged_with_previous": [{"canonical_key": "desalnet", "basis": "same_normalised_canonical", "node_id": "..."}],
  "kept_separate": [{"canonical_key": "accuracy", "basis": "generic_term_cross_paper", "reason": "..."}],
  "conflicts": [...],
  "edges_added": 7,
  "cumulative_unique_concepts": 20,
  "id_stability": "此前步骤的节点编号保持不变..."
}
```

同一份 `change_records` 也写在顶层，便于平台按字段读取。

## 2. 导出文件（写到输出目录，与 result.json 并列）

| 文件 | 内容 |
|-|-|
| `result.json` | 完整结果，含契约字段 |
| `graph.json` | `{nodes, edges}`，可导入 NetworkX/Neo4j |
| `nodes.csv` / `edges.csv` | 表格化，边含 source_id / paragraph_id / quote |
| `graph.dot` | Graphviz |
| `graph.mmd` | Mermaid `graph LR` |
| `graph_report.md` | 查询摘要的人读报告 |

所有导出均由本次运行的真实图谱生成；如果输出目录只读或写入失败，
`result["artifacts"]` 会记录 `export_failed:<原因>`，但 `result.json` 仍会正常写出。

## 3. 二次增量

把新论文作为新的 `secondary-*.json/xml` 放入输入目录并重跑入口脚本即可。由于 id
由规范名哈希决定，旧节点编号保持不变；`incremental_update` 会重新给出每一步的
新增、合并、冲突清单。若需要固定旧编号的持久化版本，应把上一次的 `graph.json`
作为基线并只对新增论文的局部图做并集（当前版本按全量重算但编号稳定，效果等价）。
