---
name: academic-ppt-template-adaptation
description: Adapt academic material (paper / research notes) into a target PowerPoint template with a genuinely-applied master/layout/placeholder structure, an explicit font-size/color/alignment policy, and a per-item format audit that verifies inheritance and flags deviations. Use when the task is to migrate or fit scholarly content into an academic slide template, keep the deck editable, and prove template/layout consistency without destroying the content-to-source evidence mapping.
---

# Academic PPT Template & Format Adaptation — 模板与格式适配，保留证据映射

把一篇论文或研究材料放进一个**真正套用了母版/版式/占位符**的学术模板里，套用一种**可解释、可核验**的字号/字体/配色/对齐规则，产出**可编辑 .pptx**，并附一份**逐项格式检查记录**。核心不是"换配色"，而是证明：母版→版式→占位符的继承关系真实发生、每一页的文字/数字/图号与源材料一致、整册版式与导出结果能被他人复跑核对。

## 1. 何时用 / 何时不用

**用**：任务要求"读论文/材料 → 按目标模板产出可编辑 .pptx + 格式检查 + 每页证据溯源"（标题/描述含 template、layout、format、字体、字号、配色、对齐、母版、版式、适用模板、汇报 PPT 等）。与"组织页面"（academic-ppt-authoring）不同，本题的重点是**模板适配与格式一致性**：主题字体/主题色、母版/版式继承、字号层级、文本框溢出、图表缩放、批量一致性。

**不用**：只要文字大纲不要文件、只问答论文内容、只画示意图——不触发本 Skill。

## 2. 输入

运行时固定输入（平台提供）：

- `/input/case.json` — 案例。键名不固定，脚本会防御式探测：
  - `case_id`
  - `task` / 任务描述（受众、时长、目标页数等约束）
  - `material` / `text` / `content` … — 材料（PDF 路径、.txt/.md 路径、或内联文本；`material` 也可为 dict，含 `title`/`authors`/`text`）
  - `template` / `template_spec` — 目标模板（dict 规格覆盖、.pptx 模板文件路径、或 .json 规格路径）
  - `constraints`（audience / time_minutes / target_slides / template …）
  - `output_contract` — `{字段名: 要求}` dict；`result.json` 必须原样包含这些字段
- `/input/task.md` — 题面（评分维度、交付要求全文）。

## 3. 四步工作流

```
① 抽取+索引 ──► ② 组织 content_plan ──► ③ 套模板+适配 ──► ④ 格式检查+渲染+result.json
   (确定性脚本)     (Agent 按需撰写/骨架兜底)   (确定性脚本)       (确定性脚本)
```

### 3.1 抽取与索引（脚本，确定性）

```
python src/reproduce.py --case /input/case.json --work /app/work --out /app/output
```

`src/reproduce.py` 是**布局无关**入口：自动定位 `scripts/`（以 `template.py` 为标志），支持开发树 / 技能包 / ARM bundle 三种布局。它解析 case、抽取材料文本（PDF 走 PyMuPDF；文本走 UTF-8/GB18030 探测）、解析目标模板规格。

**PDF 兜底**：`fitz` 不可用时，可先用平台 PDF 工具把正文存成 `/app/work/material.txt`（或 `source.txt`/`fulltext.txt`），`ingest.py` 会读取；否则 `status=partial` 并如实说明，**绝不编造正文**。

### 3.2 组织内容（Agent 负责，有骨架兜底）

提炼主线（研究问题→方法→结果→局限），写 `/app/work/content_plan.json`。Schema：

- `meta`：`title`、`research_question`、`narrative_line`、受众/时长/页数。
- `slides[]`：每页 `role`（title/section/content/two_content/conclusion）、`title`、`claim`（本页唯一主张）、`bullets[]`、`figure_refs[]`（`fig:N`/`tab:N`）、`evidence[]`（`{quote, source_id}`，quote 必须是原文逐字）、`speaker_notes`。

**不写 plan 也能跑**：脚本会从材料**确定性抽取**一份骨架（标题→引言→方法→结果→结论，bullets/claims 都是原文逐字摘录），`source=deterministic-skeleton` 并如实标注。骨架不是成品，但保证了"模板适配+格式检查"这条主线在无 LLM 组织时也能完整产出。

组织原则（务必遵守）：一页一主张；图表引用必须是材料里真实存在的 `fig:N`/`tab:N`；数字只来自原文；每页 `evidence[].quote` 逐字，找不到就删或写进 `uncertainty`。

### 3.3 套模板 + 适配（脚本，确定性，本题核心）

```
python src/reproduce.py --case /input/case.json --plan /app/work/content_plan.json --out /app/output
```

脚本会：

1. **套模板**：设置幻灯片尺寸；把主题字体（中英搭配：latin 字体 + east-asian 字体）与主题色写入 theme1.xml；把所用版式（标题/章节/正文/双栏）的占位符重排到统一版心；命名母版。
2. **真实继承**：用 `add_slide(layout)` 建页，通过**占位符**填标题/正文；并把版式里的**页脚(footer)/页码(slide-number)占位符显式克隆到每页**（python-pptx 的 add_slide 默认只继承 title/body，页脚页码会静默缺失），页脚写 "Sources: …"、页码写页号——占位符继承从"只有标题正文"补齐到"页眉页脚页码全链路"。
3. **字号/字体/配色/对齐规则**：见 `references/format_rules.md`。每个 run 显式写入 latin 字体 + a:ea（CJK）字体 + 字号 + 主题色；标题左对齐、正文左对齐、页脚统一。
4. **溢出处理**：标题/主张超长 → 在可读下限内收缩（绝不下压到不可读）；正文 bullet 超过每页上限 → **拆页**（保留全部内容，不丢字）。
5. **图表适配**：case 提供真实图片文件时按**等比缩放（contain）**插入，不变形；只有引用无图片时留"Figure fig:N [insert panel]"占位并记录。

### 3.4 格式检查 + 渲染 + 落盘（脚本，确定性）

脚本**重开生成的 pptx**做逐项审计（`format_check.json` + `.md`）：

- **母版/版式真实继承**：每页用 `slide_layout.slide_master is master`（强引用比较）证明版式确属本母版，并记录母版名。
- **占位符零残留**：每页的标题/正文/页脚占位符必须非空（空标题占位符= error，空正文= warn），并给每页 `styled` 判定 + `slides_styled/slides_unstyled` 计数——直接证明不是"只修封面+前三页"。
- **主题字体/主题色回读**：从 theme1.xml 读回，比对规格，证明"主题字体/主题色保留"。
- **逐元素字号/字体/配色/对齐**：标题字号=层级表、正文字号在可读区间、中英字体均在主题集内、颜色=角色色。
- **溢出估计**：按字符宽度估计换行，标记可能溢出的文本框（诚实标注为估计）。
- **批量一致性**：跨页标题位置/字号一致 + 页脚/页码在位。

再生成 `previews/*.png` + 组合 PDF，最后写 `result.json`。**导出渲染的优先级**：① 若你在宿主里能用平台的 **office-renderer** 工具（或本机 LibreOffice），**用它把 `presentation.pptx` 渲染成真 PDF/PNG**（这才是"真实渲染"，能暴露字体替换/图片丢失）；② 脚本本身也会探测 `soffice`，有则自动产出原生 PDF（`preview_kind=native-office-pdf`）；③ 都没有才降级到 matplotlib 文本版式图，并把 `preview_kind` 与 `uncertainty` 如实标注为"非原生渲染"。

## 4. 输出（`/app/output/`）

| 文件 | 内容 |
|-|-|
| `result.json` | `case_id` + 每个 `output_contract` 字段 + `status`/`sources`/`uncertainty`/`change_records`/`statistics` + `output_contract_resolution` |
| `presentation.pptx` | 可编辑演示稿（真实文本 + 真实母版/版式/占位符） |
| `format_check.json` / `.md` | 逐项格式核验记录 |
| `evidence_map.json` / `.md` | 页级证据映射（claim → source 定位 + verified 状态） |
| `content_plan.json` | 落盘的页结构 |
| `previews/*.png` + `previews/deck_preview.pdf` | 文本版式预览 |

`status` 取值：`success`（pptx 成功 + 格式检查 0 error + 材料存在）/ `partial`（材料缺失、格式 error、或 evidence unverified）。`uncertainty` 一律点名具体原因，不写模板话术。

## 5. 异常处理（诚实，不掩盖）

- **材料缺失/打不开**：`ingest` 把错误放进 `errors`，`status` 至少 `partial`，绝不编造。
- **PDF 解析失败**：记录 `PyMuPDF unavailable` / `pdf parse error`，用预抽取文本兜底，否则如实降级。
- **模板 .pptx 打不开**：记录并**回退到内置默认模板**（见 change_records），不崩溃。
- **字体缺失回退（诚实）**：`result.json.font_env` 报告每个主题字体在当前环境是否真实安装；缺失字体会导致真实渲染被替换（pptx 本体仍存正确字体名），绝不谎称"字体 OK"。
- **output_contract 字段无法匹配**：填 `{"status":"not_found","reason":"..."}`，**不填空串假装完成**。匹配用加权关键词（字段名权重 3 + 需求描述权重 1，词干匹配），最具体生产者优先。
- **中文乱码**：所有 Python 输出强制 UTF-8；`GB18030` 兜底解码。
- **超预算**：`pipeline.run` 一进去就先写 `result.json` 的 `in_progress` 骨架，失败也有诚实的部分产物。

## 6. 关键方法（可复核）

1. **套模板 = 主题 + 版式 + 占位符三段**：主题写 theme1.xml（fontScheme/colrScheme），版式重排占位符到统一版心，页面用 `add_slide(layout)` 填占位符。继承关系可用 `format_check` 回读证明。
2. **中英字体搭配 = latin + a:ea**：`run.font.name` 设西文，`rPr/a:ea` 设中文（python-pptx 不直接暴露 CJK typeface）。
3. **反破坏 = 逐字溯源 + 数字核对**：evidence quote 子串匹配 + 度量数字核对，见 `evidence_map`。
4. **格式检查 = 回读比对**：重开 pptx，逐元素读回字号/字体/颜色/对齐 与规格比对，而不是"生成时我设过所以肯定对"；并校验占位符零残留 + 强母版继承 + 每页 styled。

详见 `references/format_rules.md` 与 `references/method.md`。

## 7. 限制（已知边界）

- **不做科学正误判定**：验证的是"内容与原文逐字一致、模板真实套用、格式规范一致"，不是"结论对不对"。
- **溢出是估计**：python-pptx 无法度量真实字形，溢出检查是字符宽度启发式，已明确标注。
- **预览可能是非原生渲染**：脚本在评测镜像无 LibreOffice 时降级 matplotlib 文本版式图，`preview_kind`/`uncertainty` 如实标注；有 office-renderer 工具或 soffice 时优先真渲染。Linux 无 CJK 字体时预览中文可能缺字（pptx 本体不受影响，字体名照常写入）。
- **外置模板按名发现版式**：`.pptx` 模板路径的版式索引按 layout name 启发式匹配，与其版式命名约定强相关。
- **骨架 = 无语义组织**：不写 plan 时是确定性摘录骨架，不是语义最优组织。

## 8. 自查

在**技能包或干净副本**（勿在 50 文件包内生成字节码）跑：

```
PYTHONDONTWRITEBYTECODE=1 python scripts/selftest.py
```

断言：流水线产出真实 pptx（母版/版式/占位符继承成立，含页脚+页码）+ 主题字体回读一致 + 无格式 error + 证据逐字 verified + output_contract 字段被 lift 到 result.json 顶层；**并注入负样本**：一处捏造 quote（必标 unverified）、一处字体/字号偏差（必被格式检查标记）、一个空标题占位符（必被占位符残留标记且不计入 styled）、以及 output_contract 加权匹配路由，证明各核验器都不是空转。空断言集合 = 失败。

## 9. 最小调用示例

见 `examples/demo-case/`（合成材料 + 任务 + 模板覆盖，**明确标注为示例，非正式案例**）：

```
python src/reproduce.py --case examples/demo-case/case.json --work /tmp/demo-work --out /tmp/demo-out
```

产出 `presentation.pptx` + `format_check.md` + `evidence_map.md` + `result.json` + `previews/`。