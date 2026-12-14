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

### 第 0 步（S0 兜底，必做、最先做）

**先跑一遍端到端管线，把「可交付的结果」立刻落地**——这一步即使后续全部失败，也能保证
`/app/output/result.json` + SVG 已经存在，绝不会 0 交付：

```bash
python /skills/weekly-skill/scripts/pipeline.py \
  --case /input/case.json --task /input/task.md --out /app/output
```

`pipeline.py` 会：定位材料 → 若无 spec 就用 `extract.py` 确定性抽一份草稿 spec（标签逐字来自材料，
不会编）→ 渲染 SVG/PNG/PDF → 跑校验 → 用 `contract.py` 把 `output_contract` **每个字段**填上非空值
→ 写 `result.json`。**它任何情况下都以退出码 0 结束**（blocked/partial 也是合法交付，不是崩溃）。

### 第 1 步：读输入、核对材料

```bash
cat /input/case.json   # 记 case_id + output_contract 字段列表
cat /input/task.md
ls -la /input
```

`pipeline.py` 已经自动定位并落盘 `/app/output/material.txt`；这里只需核对它抓到的材料是否完整。
若材料是 PDF 而 `pipeline.py` 没读到，用 pdf-text-tool 抽取后写到 `/app/work/material.txt` 再继续。
**材料是唯一事实来源。不凭领域常识补实体。**

### 第 2 步（提升质量，可选但建议）：抽取/精修实体、关系、区室

按 `references/entity_rules.md` 与 `references/relation_semantics.json` 抽取，把精修结果写
`/app/work/spec.json`，再跑一次：

```bash
python /skills/weekly-skill/scripts/pipeline.py \
  --case /input/case.json --task /input/task.md \
  --spec /app/work/spec.json --out /app/output
```

铁律（与草稿抽取同源，只是这里由你精修）：

1. **只保留材料里逐字出现过的实体**。`entities[].label` 每个名都要能在 material 里找到。
2. **方向写对**：`from`=上游/作用者，`to`=下游/被作用者；激活指向下游，抑制的 T 杠也指向被抑制者。
   **把抑制写成激活箭头是零分错误。**
3. **不混「包含」与「并列」**：并列靶标=多个平行节点；复合物含亚基用 `complex` 节点，不用方向箭头表「包含」。
4. **类型用固定集合**：实体 `type` ∈ {ligand, receptor, protein, kinase, phosphatase, gtpase,
   transcription_factor, complex, gene, small_molecule, cell, process, unknown}；关系 `type` ∈
   {activation, inhibition, binding, modification, transport, unknown}。拿不准 → `unknown`，绝不猜 activation。
5. **负反馈**标 `"feedback": true` + `type:"inhibition"`（画成绕左侧回环）。
6. **基因/蛋白书写区分（英文优先）**：节点 `label` 用标准拉丁符号（蛋白大写正体 `EGFR`、基因斜体 `c-Fos`），
   中文描述放进 `full_name`；这样生成图在无中文字体的 Linux 上也不会豆腐块。
7. 每个实体/关系带 `sources:[来源id]`，来源句子原样放进顶层 `sources[].text`。
8. **不画材料里没有的数字/浓度/时间点/单位**——脚本会把「材料没有的数字 token」列为 warning。

`spec.json` 结构示例见 `examples/erk-pathway/spec.json`。

### 第 3 步：核对结果

读 `/app/output/result.json`：`status` 应为 success；逐条看 `output_contract_resolution` 里每个字段
是否都匹配到非 `not_applicable` 的产出；有 `validation.json` 的 warnings 就补来源或删错实体后再跑第 2 步。

### 状态判定（脚本内置）

- 0 error + 用精修 spec → `success`；用草稿抽取 → `partial`（未确认的方向/类型，诚实标注）。
- 有 error 无法修 → `partial` 并点名哪条 error；材料缺失/读不出 → `blocked` 并说明。

**不要手写 result.json**——`pipeline.py` 用 `contract.py` 确定性填好所有契约字段，你手写反而可能漏字段
导致「结果完整性」丢分。你只负责在 spec 质量上迭代。

## 异常处理

- 材料缺失/读不出 → 管线仍产出 result.json，`status:"blocked"`，不编材料。
- 缺 matplotlib → SVG/TSV/校验正常产出，PNG 记 skipped+原因；缺 reportlab → PDF 回退 matplotlib。
- **中文标签**：SVG 文本永远可编辑且含正确中文字；PDF 用 reportlab `STSong-Light`（免字体的 Adobe CJK）
  保证中文正常显示；PNG 若无中文字体可能豆腐块，但核心实体标签已按「英文优先」用拉丁符号，受影响的是
  title/区室/全称的说明性文字。脚本会在 validation.json 里如实标注。
- 实体标签在材料里找不到 → 脚本 warning，人工补来源或删除。
- 方向/类型拿不准 → `type:"unknown"` + 写 `uncertain`，绝不猜 activation。
- 同名为基因与蛋白（书写冲突）→ 按 `entity_rules.md` 第 3 节消歧（蛋白大写正体/基因斜体），
  只建一个节点，别名写 full_name。

## 自查（交付前必跑）

```bash
python /skills/weekly-skill/src/reproduce.py              # 跑示例 + 负样本 + 管线 + CJK + S0，全断言通过
python /skills/weekly-skill/src/reproduce.py --outdir /tmp/check   # 落盘产物供肉眼核验
```

判定成功：示例 9 实体/9 关系、validation 0 error 0 warning、SVG 含全部分层、PNG/PDF 产出、
负样本（错误类型/缺失实体/伪造数字/伪造标签）全部被 validator 抓住、管线（refined spec）8 个契约字段
全匹配、S0 空材料仍产出 result.json、CJK 案例 PDF 走 reportlab 或如实告警。

## 复用性说明

- `scripts/pathway.py`：渲染 + 布局 + 校验 + 图例（确定性，唯一真相）。
- `scripts/extract.py`：材料 → 草稿 spec 的确定性候选抽取（S0 兜底）。
- `scripts/contract.py`：output_contract 解析 + result.json 构建（逐字段非空）。
- `scripts/pipeline.py`：端到端入口（case → material → spec → render → result.json），退出码恒 0。
- 关系动词→类型映射在 `references/relation_semantics.json`（可增词）。
- 实体分类与命名规范在 `references/entity_rules.md`。
- 颜色/箭头/形状的唯一真相在 `scripts/pathway.py` 顶部的 `ENTITY_STYLES` / `RELATION_STYLES`，
  图例由它自动生成，改这里图例跟着变，不会「图例与图不符」。
- 换一个通路只要按 `examples/erk-pathway/spec.json` 的格式写 spec（或直接给 pipeline 材料让它草稿抽取），
  脚本即可出图，无需改代码。