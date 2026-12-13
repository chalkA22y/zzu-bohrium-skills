# 03 · 图例、颜色映射与数据一致性

> 图例与数据不一致是审稿最常抓的硬伤。本 Skill 用「单一颜色真相源」从根上避免。

## 1. 默认：按实体类别自动配色

- 颜色 = 色板[类别首次出现顺序]，色板是色盲安全的 Paul Tol muted 定性色板（`scripts/vocab.py` 的 `PALETTE`）。
- 图例（`legend`）与节点用**同一个函数**取色，所以"图例颜色 == 节点颜色"是构造性保证。
- 校验器 `model.py` 会检查：**图例类别集合 == 实体类别集合**。多一个/少一个都报 `legend_extra_category` / `legend_missing_category` 错误，绝不静默。

## 2. 数据表驱动颜色（材料给了分类→颜色时）

若材料（数据表/图注）明确给出分类与颜色/符号的对应，例如：

> up-regulated (log2FC > 1) → red；down-regulated (log2FC < -1) → blue；unchanged → gray

做法：

1. 把分类写进 `entities[].type`（`type: "up"` / `"down"` / `"unchanged"`）；
2. 在 `legend` 显式给出每个 category 的 `color` 与可直接读的 `label`：

```json
"legend": [
  {"category": "up",        "label": "Up-regulated (log2FC > 1)",   "color": "#d62728",
   "source": {"locator": "材料图表注", "quote": "up-regulated ... red"}},
  {"category": "down",      "label": "Down-regulated (log2FC < -1)", "color": "#1f77b4"},
  {"category": "unchanged", "label": "Unchanged",                     "color": "#9e9e9e"}
]
```

3. 校验器校验：图例类别 == 实体 type 集合；节点渲染色 == 图例色（逐项一致，见 `selfcheck.py` 的 `节点色 == 图例色` 断言）。

## 3. 数据更新后的同步重绘

- 因为颜色、布局、图例都从 spec 确定性派生，**改 spec（改数据/加实体/改类别）后重跑**会自动同步图例与颜色。
- 演示：编辑 `/app/work/diagram_spec.json` 里某个实体 `type`，再跑一次渲染命令，图例与节点色会一起变——无需手工改图例。

## 4. 图例语义自检（交付前）

1. 图例项数 == 实体类别数（`result.json` 的 `manifest.legend_count` vs `entity type 去重数`）；
2. 每个图例项的 `color` 与图上对应类别节点的 fill 完全一致（脚本保证，可用 `diagram.spec.json` + `diagram.manifest.json` 复核）；
3. 每个分类是否有 `source`（来自材料哪一句/哪一行）。

## 5. 允许但要注意

- `label` 里可带数值与单位（如 `"≥ 2-fold"`、`"25°C"`），但必须与材料一致，不换算、不补写。
- 符号形状（实心圆 vs 方块）本版本不单独编码；需要的话通过 `entities[].shape`（`rect` / `ellipse`）粗分，复杂标记交给数据图题。