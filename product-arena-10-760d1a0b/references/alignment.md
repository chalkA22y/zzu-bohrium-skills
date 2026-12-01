# 跨篇实体对齐：合并要有依据，不合并也要有记录

实现：`scripts/kgraph/align.py`。目标：**对得齐**——既不产生重复节点，也不把
不同对象错误合并。

## 1. 规范化

`norm_key()` 依次做：小写 → unicode 连字符统一为 `-` → 去标点 → 压缩空白。
缩写通过定义展开为全称后再规范化，因此 `GO` 与 `graphene oxide`、`CNT` 与
`carbon nanotube` 在同一篇内就是一个实体。

## 2. 跨篇合并的充分条件

同时满足以下条件才合并：

1. `canonical_key` 完全相同；
2. 实体类型一致（METHOD/MATERIAL/… 不冲突）；
3. 不属于通用术语（`lexicon.GENERIC_CROSS_PAPER`）；
4. 没有同名不同指冲突；
5. 规范化名称长度 ≥ 3。

合并依据写进 `alignment.merge_decisions[].basis`：

- `same_normalised_canonical`：两篇出现同一规范名；
- `shared_abbreviation_expansion`：两篇的缩写定义指向同一全称；
- 单篇实体为 `single_paper`。

示例（demo）：`DesalNet` 在两篇都作为方法出现且无冲突 → 合并为一个节点，
`paper_ids=["P1","P2"]`，两条来源都保留，节点编号由规范名决定，增量加入第二篇时
编号不变。

## 3. 绝不跨篇合并的情况

| basis | 含义 | 处置 |
|-|-|-|
| `generic_term_cross_paper` | 通用方法/材料/指标/任务（machine learning、graphene oxide、accuracy、stability…） | 按论文保留独立节点 |
| `same_name_conflict` | 同一缩写/表面形式在两篇展开为不同概念（如 ML = machine learning vs membrane layer） | 记为 conflict，独立节点 |
| `type_conflict` | 同一规范名被不同论文归为不同类型 | 独立节点 |
| `ambiguous_acronym_cross_paper` | 2–6 位全大写缩写，两篇都无可核验展开/词典依据 | 独立节点（避免同名缩写误合并） |
| `too_short` | 规范名过短，无法可靠判定同一性 | 独立节点 |

原因：相同通用术语不代表两篇使用了**相同的物理样品、模型实例、数据集或实验
条件**。强行合并会把不同实验条件拼成一个结论。

## 4. 输出记录

`alignment` 包含：

- `merge_decisions`：每条含 `canonical_key / type / decision / basis / papers /
  node_id(s) / aliases / evidence[] / reason`；
- `conflicts`：`kind=SAME_NAME_DIFFERENT_REFERENT`，列出 surface、候选规范名、
  涉及论文、`decision=not_merged` 和中英文原因；
- `not_merged`：跨篇同名但按规则保留分离的组；
- `unresolved_edges`：端点未能物化的边及原因；
- `edge_conflicts`：关系证据冲突（同一对实体 SUPPORTS vs CONTRADICTS、互称
  OUTPERFORMS、ACHIEVES 数值不一致），列出双方原始边、`paper_id/paragraph_id/quote`，
  保留而不强行择一。

每条 merge decision 都附原文短引（缩写定义句或实体首次出现句），可直接回查。
