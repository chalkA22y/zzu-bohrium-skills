---
name: academic-ppt-authoring
description: Organize scattered academic material (papers/data/findings) into a logically structured, evidence-traceable, editable PowerPoint presentation. Use when the task is to turn a paper or research notes into an academic talk deck with per-page claims, figure/table references, speaker notes, and a page-level evidence map that traces every claim back to the source. Never fabricate; quote sources verbatim.
---

# Academic Presentation Authoring — 组织页面，也保留证据映射

把零散科研材料（论文 / 数据 / 发现）组织成**逻辑清晰、有证据支撑、可编辑**的学术汇报演示稿，并为**每一页 / 每一条要点**保留能追溯回原文的证据映射。

## 1. 什么时候用 / 什么时候不用

**用**：任务要求"读一篇论文或一堆研究材料 → 产出可编辑的 .pptx + 讲稿 + 每页证据溯源"（标题/描述含 presentation、slides、汇报、演示、组织页面、证据映射 等）。

**不用**：只是问答论文内容、只是翻译/润色、只是画示意图、用户只要文字大纲不要文件——这些不触发本 Skill。

## 2. 输入

运行时固定输入（平台提供，不要假设其他路径）：

- `/input/case.json` —— 案例。内含（键名可能不同，脚本会防御式探测）：
  - `case_id`
  - `task` / 任务描述（受众、时长、目标页数等约束）
  - `material` / 材料（PDF 路径、.txt/.md 路径，或内联 `text` 字符串）
  - `constraints`（audience / time_minutes / slides / template …）
  - `output_contract` —— 一个 `{字段名: 要求描述}` 的 dict；结果 `result.json` 必须**原样包含这些字段**。
- `/input/task.md` —— 题面（评分维度、交付要求全文，必读）。
- 材料本体：真实 PDF / 文本。**只依据真实文件内容**，不得按错误的领域标签补造数据。

## 3. 三步工作流（每个案例都走一遍）

```
① 抽取+索引 ──► ② 组织成 content_plan ──► ③ 校验+渲染+落 result.json
   (确定性脚本)       (Agent 按 schema 撰写)        (确定性脚本)
```

### 3.1 抽取与索引（脚本，确定性）

```
python <scripts_dir>/src/reproduce.py --case /input/case.json --work /app/work --out /app/output
```

- `src/reproduce.py` 是**布局无关**入口：自动定位 `scripts/`（内含 `build_pptx.py` 为标志）。
- 它会解析 case、抽取材料文本（PDF 走 PyMuPDF/fitz，文本走 UTF-8/GB18030 探测）、构建源索引（章节/图/表/句子/数字，均带页码定位）。

**PDF 材料两步兜底**（`fitz` 可能未装）：

1. 脚本先尝试 `fitz` 直接解析 PDF；装了就正常出正文。
2. 若 `fitz` 不可用：用平台提供的 PDF 工具（pdf-text-tool / 你环境里任何 PDF 转文本能力）把正文存成 `/app/work/material.txt`（或 `source.txt` / `fulltext.txt`），`ingest.py` 会自动发现并读取该文件。此时 `result.json.sources` 会如实标注"material.txt（预抽取文本）"。
3. 两者都拿不到正文：`status=partial`，`uncertainty` 说明"PDF 无法解析、且无预抽取文本"，**绝不编造正文**。

### 3.2 组织内容（Agent 负责，这是"组织"的智能部分）

读抽取出的材料（`/app/output` 之外建议先让脚本把全文和索引落盘以便你读），提炼出**主线**，然后写一份 `content_plan.json` 到 `/app/work/content_plan.json`。

**完整 schema 见 `references/content_plan_schema.md`**。要点：

- `meta`：`title`、`narrative_line`（一句话主线）、`research_question`、受众/时长/页数。
- `sections[]`：每个 section 有 `heading`、`purpose`（它在叙事里的作用）、`slides[]`。
- 每个 slide：`title`、`claim`（本页**唯一**主张）、`bullets[]`（支撑点）、`figure_refs[]`（`fig:N`/`tab:N`）、`evidence[]`、`speaker_notes`、`transition`。
- `evidence[]` 里每条 `quote` 必须是**材料里的原句**（逐字），这是溯源锚点；可带 `source_id`（如 `fig:2`、`sec:Methods`）。

**组织原则（务必遵守）**：

1. **主线四段式**：研究问题 → 方法 → 结果 → 局限；每一段回答"为什么→怎么做→得到什么→边界在哪"。
2. **一页一主张**：每页只装一个能被一句话复述的 claim，bullets 服务于该 claim；不要信息堆叠。
3. **图表与结论一致**：引用的 figure/table 必须确实支撑本页结论；`figure_refs` 用材料里真实存在的 `fig:N`/`tab:N`。
4. **数字只来自原文**：任何百分比、时间、内存、分数等，必须能在材料原文里找到；找不到就不要写，或如实写进 `uncertainty`。
5. **讲稿连贯**：每页 `speaker_notes` 写口语化讲解 + `transition` 写"怎么引到下一页"，保证现场连贯。

### 3.3 校验 + 渲染 + 落盘（脚本，确定性）

```
python <scripts_dir>/src/reproduce.py --case /input/case.json \
    --plan /app/work/content_plan.json --work /app/work --out /app/output
```

脚本会（**不可跳过**）：

1. **逐条核验证据**：`evidence[].quote` 是否能在材料里**逐字定位**（NFKC 归一化后子串匹配）；能→`verified`，接近但不逐字→`fuzzy`，找不到→`unverified`。`source_id` 为 `fig:N`/`tab:N` 的必须能在材料里找到图/表说明，否则记录 `unverified_ref`。
2. **数字溯源**：claim/bullets 里"度量型"数字（百分比、≥2 位小数、Nx 倍数）若不在原文 → 记录为 `unverified_number`（疑似捏造）。
3. **生成 .pptx**：可编辑文本（标题 / key message / bullets / 图占位 / 每页底部 Sources 脚注 / 演讲者备注）。
4. **生成证据映射**：`evidence_map.json` + 人可读 `evidence_map.md`（每页 → claim → 来源定位 + verified 状态）。
5. **生成预览**：`previews/*.png`（有 LibreOffice 则真实渲染，否则内容线框，`result.json` 里如实标注 `preview_kind`）。
6. **写 `result.json`**：`case_id` + `output_contract` 声明的每个字段（按关键词匹配到规范槽位）+ `status`/`sources`/`uncertainty`/`change_records`/`statistics`。

**校验是硬约束**：任何一条 `unverified` 证据都会把 `status` 从 `success` 降为 `partial`，并在 `uncertainty` 里点名。不要在拿到 `unverified` 后继续宣称"完成"——修 quote 或删掉该条主张。

## 4. 输出（`/app/output/`）

| 文件 | 内容 |
|-|-|
| `result.json` | `case_id` + 每个 `output_contract` 字段 + `status`/`sources`/`uncertainty`/`change_records`/`statistics` + `output_contract_resolution`（字段→槽位映射，供验收） |
| `presentation.pptx` | 可编辑演示稿（真实文本，非图片） |
| `evidence_map.json` / `.md` | 页级证据映射（claim → source 定位 + verified 状态） |
| `previews/*.png` | 每页预览（`preview_kind` 标注是真实渲染还是线框） |
| `_digest.json` | 精简摘要（标题/主线/统计/状态） |

`status` 取值：`success`（全部证据逐字定位且无未核实数字）/ `partial`（有 unverified 证据、无材料、或走确定性骨架）/ 不声称 `blocked` 之外的状态（材料完全缺失时才如实写并说明）。

## 5. 异常处理（诚实，不掩盖）

- **材料缺失 / 打不开**：`extract_material` 把错误放进 `errors`，`result.json.sources[].error` 记录；`status` 至少 `partial`，`uncertainty` 说明。**绝不编造正文**。
- **PDF 解析失败**：记录 `pymupdf unavailable` / `pdf parse error`，改用已抽到的页面；没有就如实降级。
- **`output_contract` 字段无法匹配**：填 `{"status":"not_found","reason":"..."}`，**不填空串/空表假装完成**（评分原文：已声明字段给空占位 = 不完整）。
- **中文乱码**：所有 Python 输出强制 UTF-8（`PYTHONIOENCODING=utf-8`）；`GB18030` 兜底解码。
- **超预算（900s / 64 次请求 / 16384 token）**：尽早落盘——`pipeline.run` 一进去就先写 `result.json` 的 `in_progress` 骨架，确保失败也有诚实的部分产物。

## 6. 关键方法（可复核的规则，不是"让模型润一下"）

1. **溯源 = 逐字定位**：不是"我读了论文"，而是 `quote` 的子串 matching，带 `page/char_start`。
2. **图/表引用 = 命名实体核对**：`fig:N`/`tab:N` 必须命中材料里的 `Figure N`/`Table N` 说明。
3. **反捏造 = 度量数字核对**：百分比/精确小数/倍数若不出现在原文即标 `unverified_number`。
4. **主线 = 显式四段式 + 每页单 claim**：结构可被 `outline`/`key_points` 直接复核。

详见 `references/method.md`。

## 7. 限制（已知边界，说实话）

- **不做科学正误判定**：验证的是"可追溯到原文"，不是"结论对不对"。
- **骨架模式不含语义理解**：无 `--plan` 时只做结构化抽取（章节→页），`research_question` 等留空并如实标注 `skeleton`，这是草稿不是成品。
- **预览可能是线框**：无 LibreOffice 时 `previews` 是内容线框图（PIL），不是 pptx 的真实渲染；`preview_kind` 明确标注。
- **CJK 预览字体**：无 CJK 字体时线框图里的中文可能显示为方框（不影响 pptx 本体，PowerPoint 会自行解析字体）。
- **假设材料含常规章节标题**：无标题的纯散文材料会退化为单个 "Material Overview" 页。

## 8. 自查方法

跑内置自检（在**技能包或干净副本**里，勿在 50 文件包内生成字节码）：

```
PYTHONDONTWRITEBYTECODE=1 python scripts/selftest.py
```

它用内存中的合成案例跑完整流水线，断言：产物存在、pptx 可打开且含文本、证据映射非空、全部逐字 verified、`output_contract` 字段被 lift 到 `result.json` 顶层、**并注入一条捏造 quote 断言被标 `unverified` 且 `status=partial`**（证明校验器不是空转）。空断言集合 = 失败。

## 9. 最小调用示例

见 `examples/demo-case/`（合成材料 + 任务 + 示例 plan，**明确标注为示例，非正式案例**）。运行：

```
python src/reproduce.py --case examples/demo-case/case.json \
    --plan examples/demo-case/example_plan.json --work /tmp/demo-work --out /tmp/demo-out
```

产出 `presentation.pptx` + `evidence_map.md` + `result.json` + `previews/`。示意输出已在 `examples/` 说明中标注为示例。