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

# evidence-deck — 学术 PPT 生成（原句驱动 · 证据可追溯 · 产物可编辑）

把科研材料（论文 / 报告 / 数据）组织成**可编辑**的 PowerPoint，并让**每一页都能追溯到原文**。
核心承诺：**页上出现的每一个数字、每一句主张都来自原文切片，绝不生成凭空的数字或图片。**

## 何时使用

- 需要把一篇论文/报告做成组会、开题、答辩或评审汇报 PPT。
- 评分要求「内容准确、证据可追溯、pptx 可编辑、可导出/预览」。
- 需要把材料中的**真实数据表**重绘成图表，并保留图表编号/单位/引用。

## 关键流程（务必按此顺序）

1. **读输入**：`/input/case.json`（含科研材料 + 可选 `output_contract`）与 `/input/task.md`
   （含听众、页数、时长、语言等约束）。材料可能是内嵌文本字段（`text`/`abstract`/
   `sections`/`paragraphs`…），或引用 `material`/`pdf` 文件路径。
2. **跑管线**（一条命令，确定性产出）：

   ```bash
   python /app/submission/src/reproduce.py --input /input --work /app/work --output /app/output
   ```

   或在技能包内：`python src/reproduce.py`（缺省 `--input /input --output /app/output`）。
   脚本布局无关：会自动在 `scripts/`、`outputs/scripts/`、`results/scripts/` 中定位依赖。
3. **读回产物并复核**：`/app/output/presentation.pptx`（可编辑）、
   `presentation.preview.pdf`（可检查版式）、`previews/slide_*.png`（逐页缩略图）、
   `result.json`（case_id + output_contract 字段 + 诚实 status/sources/uncertainty/change records +
   每页证据映射 `page_evidence_map`）。
4. **如材料是 PDF 且管线找不到文本**：先调用可用的 pdf-text-tool / ocr-tool 把正文提取成
   文本，写进 `/app/work` 下同名 `case.json` 的 `text` 字段（或直接作为 `material` 文本），
   再重跑第 2 步。**只有取材成功才产出正文页；取不到就产骨架并如实标注 status=blocked/partial。**

## 输入形态（灵活，不得假设键名）

- `case.json` 里任何长文本字段都会被识别为正文（`text`/`full_text`/`abstract`/`content`/
  `sections`/`paragraphs`…）；JSON-Schema 风格的 `output_contract` 会被识别为契约、不会误当正文。
- 材料文件：`material`/`materials`/`file`/`pdf`/`source` 键引用 `input` 目录下的 `.pdf`/`.docx`/`.txt`/`.md`。
- `task.md` 上「N slides/pages/页」「N minutes/分钟」「audience/听众 t」会被解析为约束。

## 输出契约（result.json 顶层字段）

`case_id`、`status`（success|partial|blocked）、`editable_presentation`、`page_evidence_map`
（每页 `{slide_index, role, title, claims, evidence[]}`，evidence 每条含
`source_start`/`source_end`/`section`/`source_excerpt`）、`preview_pdf`、`preview_pngs`、
`sources`、`uncertainty`、`change_records`、`verification`（positive_pass +
negative_control_caught）、`stats`。若 case.json 带 `output_contract`（JSON-Schema），会同步按
关键词把字段匹配到产物，写进 `output_contract_resolution`。

## 图表/数据原则（绝不编造）

- 只从**原文数据表**重绘图表（matplotlib 出图 + python-pptx 原生可编辑条形图双写）。
- 找不到数据表时**放显式占位**（注明「原始 Figure N 无法复核，仅引用图注」），**不放假曲线/假图**。
- 图表标题、单位、图注沿用原文措辞。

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
验证器抓住**。全部通过退出码 0。

## 已知边界

- 不负责论文精读/综述、不负责科研绘图算法本身、不负责 Office 软件；只做「取舍重排 + 证据
  映射 + 可编辑成稿 + 版式预览」。
- PDF 文本提取依赖环境里的 pdf-text-tool / pypdf / fitz；无引擎时如实标注，不假装成功。
- 中文排版在无中文字体的 Linux 上预览可能退化为 PDF 标准字体（正文数字/事实不受影响）。