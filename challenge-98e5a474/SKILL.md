---
name: scientific-diagram
description: 从科研材料（文字描述/数据表/草稿）抽取实体、关系、类型与方向，生成「可编辑分层 SVG + PNG/PDF 导出 + 来源追溯清单」的科研关系/机制/流程示意图。遇到「把材料画成科研示意图」「机制图/通路图/关系图/流程图」且要求实体方向、图例与数据逐项一致、产物可继续编辑时使用；统计图表数值计算、海报封面与艺术插画不适用。
---

# scientific-diagram（绘图01｜科研示意图生成与编辑）

challenge: `challenge-98e5a474`

一句话：**先抽对实体和方向，再让确定性脚本画图。** 本题不看画得多漂亮，只看三件事是否可检验——图上每个实体/关系/数值能否回到原文、图例颜色与数据是否逐项一致、交付物是否同时有可编辑源文件与合规导出件。本 Skill 把「语义抽取」留在语言模型（用下面的硬规则约束），把「布局、箭头、着色、图例、导出、追溯、契约落地」全部交给**确定性 Python**，重复运行结果稳定。

## 什么时候用

- 输入是科研材料（一段/多段文字、一张数据表、一句草图描述、一篇含有机制/通路描述的论文），要求产出一张**关系/机制/流程/结构示意图**。
- 要求「抑制≠激活、上下游不颠倒、包含≠并列、图例与数据逐项一致」的图。
- 要求交付可编辑源文件（SVG）+ 可复核的 PNG/PDF 预览 + 来源追溯。

## 什么时候不要用

- 统计图表（柱状/散点/折线的数值计算）——那是「数据图」题，本题不负责数值统计与统计方法。
- 海报封面、版式设计、艺术插画、图文美化。
- 论文正文写作、文献综述。
- 输入里根本没有可提取的实体/关系（空材料）——直接如实报 `status=blocked`，不要硬画。

## 输入是什么

运行时固定为：

| 文件 | 说明 |
|---|---|
| `/input/case.json` | `case_id`、`output_contract`（dict：字段名→字段要求）、`task`/材料/约束 |
| `/input/task.md` | 本题任务口径 |
| 材料 | 由案例提供：可能是 case.json 内嵌文本，也可能是外部文件路径 |

`output_contract` 的字段名**每个案例都可能不同**，必须运行时读，绝不硬编码（`scripts/assemble.py` 会按字段名+要求做模糊匹配填值）。

## 怎么执行（照着做，顺序重要）

### 第 0 步：先落骨架，别让超时变成 0 交付

```bash
# 1) 看一眼 output_contract 要哪些字段（键名/嵌套形态都可能不同，脚本会自动发现）
python3 src/reproduce.py --case /input/case.json --list-contract
# 2) 立刻写一份 status=partial 的骨架 result.json（哪怕后面没跑完，也已有合法交付物）
python3 src/reproduce.py --case /input/case.json --scaffold --out /app/output
```

`--scaffold` 会写 /app/output/result.json（status=partial、所有契约字段填 unavailable/占位、change_records 记「先落骨架」）。
**任何时候都不要用「空 result.json」或「直接退出」代替这条骨架。**

### 第 1 步：读材料，定位「材料在哪儿」

- case.json 里若有 `material`/`materials`/`source` 字段且是文本，直接读；
- 若是文件路径（如 PDF/文本/表格），**用实际文件内容**读取，不要凭文件名猜内容（题面原文：`Read actual files instead of assuming source content from labels`）。

### 第 2 步：抽取实体、关系、类型、方向 —— 写成 diagram spec

只抽取**材料里确实出现**的科学实体与关系。产出一个 JSON（schema 见下），写到 `/app/work/diagram_spec.json`。

### 第 3 步：渲染

```bash
python3 src/reproduce.py --case /input/case.json \
    --spec /app/work/diagram_spec.json \
    --out /app/output --work /app/work
```

产出（都在 `/app/output/`）：
- `diagram.svg` —— 可编辑分层源文件（文字可编辑、字体可替换）；
- `diagram.png` —— 300 dpi 光栅预览；
- `diagram.pdf` —— 矢量导出；
- `diagram.manifest.json` + `diagram.spec.json` —— 追溯清单与规格回放；
- `result.json` —— 含 `case_id` + 全部契约字段 + 诚实 `status/sources/uncertainty/change_records`。

### 第 4 步：自查

```bash
python3 src/reproduce.py --self-test --work /app/work
```

看 `result.json` 的 `status` 与 `uncertainty` 是否如实：有错就 `partial`/`blocked` 并点名原因，**绝不把错图报成 success**。

---

## diagram spec 的 JSON schema（语言模型必须照此产出）

```json
{
  "diagram_type": "relationship_schematic | flowchart | structure",
  "orientation": "left-right | top-down",
  "title": "Figure 3. ...",
  "entities": [
    {"id": "K1", "label": "Kinase K1", "type": "kinase",
     "container": "cytoplasm", "shape": "rect",
     "source": {"locator": "材料第2段第1句", "quote": "activates the cytoplasmic kinase K1"}}
  ],
  "relations": [
    {"id": "r1", "from": "R1", "to": "K1", "type": "activates",
     "label": "phosphorylates",
     "source": {"locator": "材料第2段", "quote": "R1 activates K1"}}
  ],
  "containers": [{"id": "cytoplasm", "label": "Cytoplasm"}],
  "legend": []   // 通常留空 = 按实体 type 自动生成图例；也可显式给出 per-category 颜色（来自数据表）
}
```

字段要点：
- `entities[].type` = **类别**（决定颜色与图例），如 `kinase / receptor / gene / enzyme / drug / cell / molecule`。
- `entities[].container`（可选）= 该实体所属的分区/隔室（细胞区室、工序阶段、模块）。有容器就画「盒子包含」，这是区分「包含 vs 并列」的关键。
- `relations[].from` = **上游/调节者**，`relations[].to` = **下游/被调节者**。方向永远 from→to。
- 每个实体/关系**必须带 `source`**（`locator` 定位 + `quote` 原文摘录）。溯源是硬要求。

## 关系受控词表（写 `type` 字段时只能从这里选）

| 材料动词（例） | 写进 `type` | 画成 |
|---|---|---|
| activates / stimulates / promotes / upregulates / induces / phosphorylates / enhances | `activates`（或上述任一） | **实心箭头 →** |
| inhibits / suppresses / blocks / downregulates / represses / decreases / antagonizes | `inhibits`（或上述任一） | **端头横杠 ⊣** |
| converts to / produces / generates / catalyzes / leads to / results in | `produces` / `converts_to` / `catalyzes` / `leads_to` | **实心箭头 →** |
| is a / subtype of / instance of | `is_a` | **空心三角 ▷** |
| translocates to / transports to | `translocates_to` | **虚线箭头 ⇢** |
| binds / interacts with / associates with / complexes with | `binds` | **直线（无箭头）** |
| is part of / consists of / contains / has part | `is_part_of` / `contains` | **菱形 ◇** |

**三条红线（违反即错图，比难看致命）**：
1. **抑制永远画横杠，激活永远画箭头**——`inhibits`/`blocks`/`downregulates` 归抑制族、`activates`/`promotes`/`induces` 归激活族，脚本会按词表强制映射，不要自己"写箭头但想表达抑制"。
2. **上下游不颠倒**——遇被动语态先归一化：`B is inhibited by A` / `A is activated by B` 都要变成 **A→B**（"by" 后面的是上游调节者）。写反了就是方向错误。
3. **包含≠并列**——`X 由 A、B、C 组成` / `A 是 X 的一部分`，要写成 `container: X` 包住 A/B/C，或用 `is_part_of`；**不要**画成 X→A、X→B、X→C 三条并列箭头。

## 图例与颜色映射规则（图例=数据逐项一致）

- 颜色 = `颜色(实体.type)`，由脚本按类别**首次出现顺序**从色盲安全色板取色；图例与节点用**同一张映射**，所以逐项一致是构造性保证。
- 若材料**给出了显式的颜色/分类对应**（如数据表写 "up-regulated→red, down-regulated→blue"），把该分类写进 `entities[].type`（如 `type: "up"` / `type: "down"`），并在 `legend` 里显式给出每个 category 的 `color` 与 `label`——脚本校验「图例类别 == 实体类别集合」，不一致会报 `legend_*` 错误并在 `uncertainty` 标注，绝不静默。
- **数值/单位只在材料里有才写**；材料没给的浓度/时间/倍数一律不写（题面明确："图里出现来源材料中并不存在的基因名、浓度、时间点或单位"是扣分项）。

## 输出：result.json 结构

```json
{
  "case_id": "...",
  "status": "success | partial | blocked | failed",
  "summary": "...",
  "sources": {"provenance_markdown": "...", "manifest": {...}, "assets": {...}},
  "uncertainty": [{"kind":"error|warning|render_warning","code":"...","message":"..."}],
  "change_records": [{"step":"validate|layout|export_svg|...","detail":"..."}],
  "entities": [...], "relations": [...], "legend": [...], "manifest": {...},
  "<output_contract 字段1>": <值>, ..., "output_contract_resolution": [...]
}
```

- `status` 必须诚实：0 校验错误 → `success`；有实体但含关系/结构错误（已跳过并标注）→ `partial`；无有效实体或找不到 spec → `blocked`。
- `uncertainty` 里凡被记录为 `error` 的项，`status` 必须降级，不能「记了却不影响结论」。
- `change_records` 不写时间戳（保证可复现），只写步骤与事实。

## 导出合规参数（期刊常用，脚本已内置）

- SVG：矢量、分层 `<g id="layer-...">`、文字走 `<text>/<tspan>` **不转路径**、字体由 `<style>:root{--diagram-font}` 一处替换。
- PNG：300 dpi（`--dpi` 可调），白底。
- PDF：矢量文字（非位图）；含中文且本机无 CJK 字体时，自动改走 reportlab 内置 `STSong-Light` CID 字体（免嵌入，Acrobat/Chrome/macOS 预览等查看器内置，中文可正常显示）。
- 若要换字体：`--font-family "Noto Serif CJK SC"` 重新导出；或直接编辑 SVG 里 `:root` 的 `--diagram-font`。

## 实体标签的语文优先

- 科研示意图通常用**英文**命名实体（蛋白/基因/通路的规范名多是英文），材料是英文就照抄英文。
- 材料是中文且必须保留中文时：SVG（可编辑源，字体族栈兜底）与 PDF（STSong-Light CID 字体）都能正常显示中文；PNG 光栅在**无中文字体的评测镜像里会显示方框**——脚本会写入 `uncertainty` 诚实标注，不隐瞒不假装。宁可标「PNG 豆腐块、以 SVG/PDF 为准」，也不要假装渲染成功。

## 异常与诚实处置

| 情况 | 处置 |
|---|---|
| 找不到 spec / 无材料实体 | `status=blocked`，`uncertainty` 写明原因（且 result.json 一定落盘） |
| 关系引用了不存在的实体 / 用了词表外动词 | 校验报 `error`，`status=partial`，坏边跳过并标注 |
| 图例与实体类别不符 | 报 `legend_*` 错误，不静默 |
| 材料自相矛盾 / 难以判断方向 | 写进 `uncertainty`（被动语态会触发 `relation_passive_dir` 警告，提醒复核方向） |
| CJK 标签但环境无中文字体 | SVG 正常；PDF 自动转 STSong-Light（可显示中文）；PNG 可能方框，已 `uncertainty` 诚实标注 |
| matplotlib 缺失 | 只出 SVG，PNG/PDF 如实记为「未渲染」，不假装成功 |
| spec/entities/relations 字段形态畸形 | 归一化层防御，降级为空并 `status=blocked/partial`，绝不崩溃 |

## 限制与边界

- 本 Skill **不做统计图表数值计算**，不替科研人员判断统计学上是否显著；数据图的数值计算交给数据图题。
- 布局是**确定性自动布局**（最长路径层化 + 方向 flow），对复杂交叉/多层嵌套的图可能不如手绘美观；但保证正确性优先于美观，且布局随 spec 重跑可复现。
- 语义对错（"A 是否真的抑制 B"）依赖语言模型的抽取质量，脚本只做**结构+词表+图例**校验；方向正确性由 `source.quote` 溯源到原文供复核，无法在脚本层 100% 自动判定。
- 已提供的示例（`examples/`）是自造科研材料，**不是**任何正式测评案例，也未经平台评测。

## 最小调用示例

```bash
# 1) 看这个案例（自造材料）的契约字段
python3 src/reproduce.py --case examples/case.json --list-contract
# 2) 落骨架（S0 兜底，防超时 0 交付）
python3 src/reproduce.py --case examples/case.json --scaffold --out /tmp/out
# 3) 直接用它内嵌的 diagram_spec 出图（证明链路可用）
python3 src/reproduce.py --case examples/case.json --out /tmp/out --work /tmp/work
# 产物：/tmp/out/diagram.svg|png|pdf + diagram.manifest.json + result.json
```

> `examples/case.json` 的 `diagram_spec` 与 `gold` 是**示例标注**，用于展示接口与自查，不是冒充正式案例答案。