---
name: evidence-deck
description: >-
  Turn academic material (a paper, report, or data) into an editable,
  evidence-mapped academic PowerPoint (.pptx), with per-page source mapping,
  chart redrawing from real numbers, inspection previews, and honest status.
  Use when the task asks to generate or edit an academic presentation / PPT /
  slides from research material, and when every page must be traceable back to
  the source. Triggers: 学术PPT, 生成PPT, 论文转PPT, 汇报slides, 组会/答辩/开题
  PPT, academic deck/slides, evidence-mapped presentation.
---

# evidence-deck — 学术 PPT 生成与编辑（原句驱动 · 证据可追溯 · 产物可编辑）

把科研材料（论文 / 报告 / 数据）组织成**可编辑**的 PowerPoint，并让**每一页都能追溯到原文**；
也支持对**已有 PPT 做最小编辑**（改标题/压缩要点），保留母版/配色/页脚不改坏。
核心承诺：**页上出现的每一个数字、每一句主张都来自原文切片，绝不生成凭空的数字或图片。**

## 何时使用

- 需要把一篇论文/报告做成组会、开题、答辩或评审汇报 PPT。
- 评分要求「内容准确、证据可追溯、pptx 可编辑、可导出/预览」。
- 需要把材料中的**真实数据表**重绘成图表，并保留图表编号/单位/引用。
- 给定一份**已有的 .pptx**（如「从现有模板改一版」）要改标题/压缩某页要点，且不能改坏母版。

## 关键流程（务必按此顺序）

1. **读输入**：`/input/case.json`（含科研材料 + 可选 `output_contract`）与 `/input/task.md`
   （含听众、页数、时长、语言等约束）。材料可能是内嵌文本字段（`text`/`abstract`/
   `sections`/`paragraphs`…），或引用 `material`/`pdf` 文件路径。
   **若 case.json 带 `existing_pptx`/`starting_deck` 且目录下存在该 .pptx，则为「编辑已有 PPT」
   模式**（见下），否则为「生成」模式。
2. **跑管线**（一条命令，确定性产出）：

   ```bash
   python /app/submission/src/reproduce.py --input /input --work /app/work --output /app/output
   ```

   或在技能包内：`python src/reproduce.py`（缺省 `--input /input --output /app/output`）。
   脚本布局无关：会自动在 `scripts/`、`outputs/scripts/`、`results/scripts/` 中定位依赖。
3. **读回产物并复核**：`/app/output/presentation.pptx`（生成模式）或
   `edited_presentation.pptx`（编辑模式）；`presentation.preview.pdf` 或 `presentation.pdf`、
   `previews/slide_*.png`；`result.json`。
4. **材料是 PDF 时的文本提取顺序**：① 先用 runtime 提供的 `pdf-text-tool`（或 ocr-tool）把正文
   提取为文本；② 若无该工具，管线自身会依次试 `pypdf`/`fitz`/`pdfminer`；③ 都取不到就产骨架并
   如实标注 `status=blocked/partial`。**只有取材成功才产出正文页。**

## 真实渲染（诚实标注 preview_kind）

- .pptx 是可编辑真值。"导出预览"优先用 **office-renderer / LibreOffice**（`soffice --headless
  --convert-to pdf`）把**真实 .pptx** 渲染成 PDF，此时 `result.json` 标注
  `preview_kind="native_office"`、`preview_is_native=true`。
- 无 office-renderer 时降级为 reportlab/matplotlib 从规划重绘，`preview_kind="fallback_reportlab"`、
  `preview_is_native=false`——**如实标注，绝不把自绘预览冒充真实渲染**。
- 中文预览：PDF 用 reportlab 内置 `UnicodeCIDFont('STSong-Light')`（无需字体文件/联网即可正确显示
  中文）；PNG 缩略图是否有中文取决于环境有无 CJK TTF，result 里 `pdf_preview_cjk_ok` /
  `png_preview_cjk_ok` 两个布尔如实标注。

## 输入形态（灵活，不得假设键名）

- `case.json` 里任何长文本字段都会被识别为正文（`text`/`full_text`/`abstract`/`content`/
  `sections`/`paragraphs`…）；JSON-Schema 风格的 `output_contract` 会被识别为契约、不会误当正文。
- 材料文件：`material`/`materials`/`file`/`pdf`/`source` 键引用 `input` 目录下的 `.pdf`/`.docx`/`.txt`/`.md`。
- `task.md` 上「N slides/pages/页」「N minutes/分钟」「audience/听众 t」会被解析为约束。

## 输出契约（result.json 顶层字段）

`case_id`、`mode`（generate|edit）、`status`（success|partial|blocked）、`editable_presentation`、
`page_evidence_map`（每页 `{slide_index, role, title, claims, evidence[]}`，evidence 每条含
`source_start`/`source_end`/`section`/`source_excerpt`）、`preview_pdf`、`preview_pngs`、
`preview_kind`、`preview_is_native`、`pdf_preview_cjk_ok`、`png_preview_cjk_ok`、`sources`、
`uncertainty`、`change_records`（编辑模式为 each `{action, before, after}`）、
`verification`（positive_pass + negative_control_caught）、`stats`。

**关键**：若 case.json 带 `output_contract`（JSON-Schema），管线按字段名/描述关键词把每个契约字段
映射到对应产物值（权重字段名 3 + 描述 1，阈值 2），并把**值直接写到 result.json 顶层以契约自己的
字段名**（评测器按这些名字取数），匹配记录保留在 `output_contract_resolution`。无法映射的字段填
`null` 并标 `matched:false`，绝不静默丢弃。

## 图表/数据原则（绝不编造）

- 只从**原文数据表**重绘图表（matplotlib 出图 + python-pptx 原生可编辑图表双写）。
- 图表类型支持 `bar`（默认）与 `line`（折线，带数据点）；case.json 里 `chart_type: "line"`（或
  `figures[0].type` / `figure_spec.type`）即指定折线，其余回退 `bar`。
- 找不到数据表时**放显式占位**（注明「原始 Figure N 无法复核，仅引用图注」），**不放假曲线/假图**。
- 图表标题、单位、图注沿用原文措辞。当前**不支持**散点/箱线（需两列数值数据，超出本版范围）。

## 编辑已有 PPT（最小路径）

case.json 含 `existing_pptx`/`starting_deck`（目录下要有对应 .pptx）与 `edits` 指令时，走编辑模式：

- 读入原 .pptx（**python-pptx 只改文本，不动母版/配色/页脚**，对应「改一页不改坏母版」的失败形态）。
- 支持动作：`retitle`（替换目标页最大字号文本框）、`compress`（把长正文按句截断到 N 句，逐字前缀 +
  省略号，不编造）。
- 输出 `edited_presentation.pptx` + `change_records`（每条 `{action, before, after}`）。

## 页级叙事角色

`title → overview → research question → method → results → figure/table → limitations → conclusion`。
每页有明确角色；听众/页数/时长约束会尽量遵守（超页会在 `uncertainty` 中说明）。

## 异常与诚实原则

- 材料缺失 / PDF 无文本引擎 / 无数据表 / 缺图：分别降级为 `blocked` 或 `partial`，并在
  `result.json` 的 `sources`/`uncertainty` 点名，**不伪造软件状态也不伪造科学数据**。
- 复跑需保证确定性：脚本不读网络、不随机；matplotlib 仅用于渲染，不影响正文。
- 预算：3 个固定案例 × 3 次重复，单案例 64 次模型请求 / 900s / 16384 tokens；本技能把
  重活收敛为**一次确定性 Python 调用**，把模型请求留给读输入与复述。

## 自检

```bash
python src/reproduce.py --self-test
```

跑内置 demo 案例，校验：pptx 存在且可被 python-pptx 重新打开（可编辑）、pdf/png 预览存在、
证据映射非空、每个 evidence 有合法 `source_start/end`、正样本验证通过、**负样本（篡改数字）被
验证器抓住**、**契约字段按契约名落到 result 顶层**、`preview_kind` 标注存在、**编辑模式可跑且
保留母版**。全部通过退出码 0。

## 已知边界

- 不负责论文精读/综述、不负责科研绘图算法本身、不负责 Office 软件；只做「取舍重排 + 证据
  映射 + 可编辑成稿 + 版式预览 + 最小编辑」。
- PDF 文本提取依赖环境里的 pdf-text-tool / pypdf / fitz；无引擎时如实标注，不假装成功。
- PDF 预览中文用 reportlab STSong CID 字体（可正确显示）；PNG 预览中文在无 CJK TTF 的 Linux 上
  可能显示方框，result 里 `png_preview_cjk_ok` 如实标注，不影响 .pptx 内的可编辑正文。
- 编辑模式只支持 retitle / compress 两类最小动作；复杂的重排/增删页/改配色不在此范围。