---
name: biological-mechanism-pathway
description: 依据科研材料把生物通路/分子机制文字变成可编辑分层 SVG + PNG/PDF + 可追溯实体-关系清单的绘图 Skill；严格要求上下游方向正确、激活/抑制不画反、只画材料里出现过的实体，并自动做图例一致性与来源追溯校验。
---

# 生物机制图与通路图绘制 Skill

把一段机制文字（通路描述）变成**可被逐条质疑的机制陈述图**：分层、文字可编辑的 SVG 源图 +
渲染 PNG/PDF + 实体清单 + 关系清单（每条都能回到来源句子）+ 校验报告 + result.json。

本 Skill 的核心是**确定性脚本承载渲染/布局/校验，LLM 只做自然语言抽取**。抽取出的
`spec.json` 交给脚本，脚本负责：方向布局、箭头样式（激活=箭头、抑制=T 形杠）、图例生成、
来源追溯校验、SVG/PNG/PDF 导出。这样重复运行结果稳定，图例与图形永远一致。

## 什么时候用 / 不用

- **用**：给定一段生物通路/分子机制文字材料，要产出一张机制示意图，且要求「可编辑源文件 +
  导出件 + 可追溯」。
- **不用**：定量数据图表（柱状图/折线图，交给相邻的数据图题）；纯版面美化；无来源文字的
  自由插图（本 Skill 拒绝凭空画实体）。

## 输入（运行时）

- `/input/case.json`：含 `case_id`、`output_contract`（`{字段名: 要求描述}`，字段名只有运行时才知道）、
  可能内嵌材料文本（常见键名 `material` / `text` / `description` / `mechanism` / `content`）或材料文件名。
- `/input/task.md`：任务说明。
- 材料本体：可能是 `case.json` 内嵌文本，或 `/input/` 下的 .txt/.md 文件，或 PDF（用 pdf-text-tool 读）。

工作目录 `/app/work`，结果写到 `/app/output`（含 `result.json`）。

## 输出（/app/output 下必须有的产物）

| 产物 | 说明 |
|---|---|
| `mechanism.svg` | 分层、文字可编辑源图（`<g id="compartments|edges|feedback-edges|nodes|node-labels|edge-labels|legend|...">`） |
| `mechanism.png` / `mechanism.pdf` | 渲染导出件（缺 matplotlib 时 SVG/TSV 仍产出，PNG/PDF 会如实记 skipped） |
| `entities.tsv` | 实体清单：id/label/type/compartment/full_name/source_ids/source_quotes |
| `relations.tsv` | 关系清单：id/from/to/type/direction/label/feedback/source_ids/source_quotes |
| `legend.tsv` | 图例（关系箭头样式+颜色+含义），由脚本从渲染参数自动生成，**保证与图形一致** |
| `validation.json` | 校验报告（errors/warnings/checks） |
| `summary.json` | 运行摘要（脚本打印的机器可读结果） |
| `result.json` | 平台要求的最终结果（见下） |

## 执行步骤（照做，顺序固定）

### 第 1 步：读输入并定位材料

```bash
cat /input/case.json        # 记下 case_id 与 output_contract 的完整字段列表
cat /input/task.md
ls -la /input
```

确定材料文本：若 `case.json` 内嵌文本 → 原样写入 `/app/work/material.txt`；若是文件名 → 读该文件后
写入 `/app/work/material.txt`；若是 PDF → 用 pdf-text-tool 抽取正文后写入。**材料是唯一事实来源。**

### 第 2 步：抽取实体、关系、区室，写出 /app/work/spec.json

严格按 `references/entity_rules.md` 与 `references/relation_semantics.json` 抽取。铁律：

1. **只抽取材料里逐字出现过的实体**。写进 `entities[].label` 的每个名，必须能在 `material.txt` 里
   找到（脚本会再校验一次，找不到的会进 warnings）。
2. **方向要写对**：`relations[].from` = 上游/作用者，`to` = 下游/被作用者。激活指向下游，
   抑制的 T 杠也指向被抑制者。**把抑制写成激活箭头是零分错误。**
3. **不混「包含」与「并列」**：并列的下游靶标是多个平行节点；复合物含亚基用 `complex` 节点，
   不要用方向箭头表示「包含」。
4. **类型用固定集合**：实体 `type` ∈ {ligand, receptor, protein, kinase, phosphatase, gtpase,
   transcription_factor, complex, gene, small_molecule, cell, process, unknown}；关系 `type` ∈
   {activation, inhibition, binding, modification, transport, unknown}。拿不准 → `unknown`，绝不猜 activation。
5. **负反馈**标 `"feedback": true`（会画成绕左侧的回环）+ `type:"inhibition"`。
6. **转运/入核**：实体归在正确区室（受体在 membrane、转录因子/基因在 nucleus），跨区室的动作可由
   关系的 note 说明「该边跨过 XX 膜，编码转运」。
7. 每个实体/关系都要带 `sources: [来源id]`，来源句子原样放进顶层 `sources` 数组（`text` = 材料原句）。
8. **不画材料里没有的数字/浓度/时间点/单位**——脚本会把图面里「材料没有的数字 token」列为 warning。

`spec.json` 结构示例见 `examples/erk-pathway/spec.json`。

### 第 3 步：渲染 + 校验

```bash
python /skills/weekly-skill/scripts/pathway.py \
  --spec /app/work/spec.json \
  --material /app/work/material.txt \
  --out /app/output \
  --case-id "$CASE_ID"
```

脚本确定性产出全部产物，stdout 打印实体数/关系数/errors/warnings。**先读 `/app/output/validation.json`：**

- 有 `errors`（结构级，如关系引用了不存在的实体）→ 修 spec 重跑，直到 0 个 error。
- 有 `warnings`（追溯级，如「标签没在材料里」「数字不在材料里」）→ 逐个处理：能补来源就补，
  不能补就删该实体/数字，确属材料歧义的写进 `uncertain` 并在 note 说明。

### 第 4 步：写 /app/output/result.json

必须包含 `case_id` 与 **`output_contract` 里声明的每一个字段**（字段名只有运行时才知道，要按字段名
+描述做模糊匹配填值），另加诚实的状态。结构：

```json
{
  "case_id": "<来自 case.json>",
  "title": "<图标题>",
  "status": "success | partial | blocked",
  "artifacts": {"svg": "mechanism.svg", "png": "mechanism.png", "pdf": "mechanism.pdf"},
  "entity_list": [ { ...来自 entities.tsv... } ],
  "relation_list": [ { ...来自 relations.tsv... } ],
  "legend_mapping": [ { ...来自 legend.tsv... } ],
  "source_locations": [ { "id": "S1", "text": "原句", "ref": "定位" } ],
  "uncertainty_notes": [ "不确定/需人工确认项" ],
  "change_records": [ {"field": "...", "action": "...", "reason": "..."} ],
  "run_status": "说明",
  "<output_contract 的每个字段>" : "<对应值>"
}
```

填 `output_contract` 字段的映射（按字段名/描述含关键词匹配，填非空值，不要空字符串/空列表占位）：

| 关键词 | 填什么 |
|---|---|
| editable/source/svg/源图/源文件 | SVG 文件路径 + 「分层、文字可编辑」说明 |
| render/export/png/pdf/导出/渲染 | PNG、PDF 路径（缺 matplotlib 时如实写 skipped+原因） |
| entity/实体 | `entity_list` 内容 |
| relation/edge/interaction/关系/边 | `relation_list` 内容 |
| legend/encoding/color/图例/配色/编码 | `legend_mapping` 内容 |
| source/trace/location/来源/追溯/定位 | `source_locations` 内容 |
| uncertain/confirm/human/不确定/确认 | `uncertainty_notes` 内容 |
| status/run/状态 | `status` + `run_status` |
| 匹配不上 | 诚实的 `{"status":"not_applicable","reason":"该字段与机制图产物无直接对应；相关实体/关系已在 entity_list/relation_list 给出"}` |

**状态判定**：脚本 0 error → `success`；有 warning 但可解释 → `success`（warning 写进 uncertainty）；
有 error 且无法修 → `partial` 并点名哪条 error；材料缺失/读不出 → `blocked` 并说明。

## 异常处理

- 材料缺失/读不出 → `status:"blocked"`，不编材料。
- 缺 matplotlib → SVG/TSV/校验正常产出，PNG/PDF 记 skipped+原因（脚本不静默成功）。
- 实体标签在材料里找不到 → 脚本 warning，人工补来源或删除。
- 方向/类型拿不准 → `type:"unknown"` + 写 `uncertain`，绝不猜 activation。
- 同名为基因与蛋白（书写冲突）→ 按 `entity_rules.md` 第 3 节消歧（蛋白大写正体/基因斜体），
  只建一个节点，别名写 full_name。

## 自查（交付前必跑）

```bash
python /skills/weekly-skill/src/reproduce.py            # 跑自带示例 + 负样本，全断言通过
python /skills/weekly-skill/src/reproduce.py --outdir /tmp/check   # 落盘产物供肉眼核验
```

判定成功：示例 9 实体/9 关系、validation 0 error 0 warning、SVG 含全部分层、PNG/PDF 产出、
负样本（错误类型/缺失实体/伪造数字/伪造标签）全部被 validator 抓住。

## 复用性说明

- 关系动词→类型映射在 `references/relation_semantics.json`（可增词）。
- 实体分类与命名规范在 `references/entity_rules.md`。
- 颜色/箭头/形状的唯一真相在 `scripts/pathway.py` 顶部的 `ENTITY_STYLES` / `RELATION_STYLES`，
  图例由它自动生成，改这里图例跟着变，不会「图例与图不符」。
- 换一个通路只要按 `examples/erk-pathway/spec.json` 的格式写 spec，脚本即可出图，无需改代码。