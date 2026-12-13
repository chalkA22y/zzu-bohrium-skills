---
name: data-figures
description: 从来源数据表生成可编辑、可追溯、可更新的科研数据图表（柱状/折线/散点/误差棒），输出可编辑 SVG + PNG + PDF + 数据到图元映射 + 校验结果 result.json。适用于任何“依据数据表出图并保留可编辑源与源字段映射”的任务。
---

# 科研数据图表生成与编辑（data-figures）

把「一张来源数据表」变成「能进论文、能复核、改数据能重绘」的科研数据图。
判断本技能是否做对，不看图好不好看，而看三件事（也是评分口径）：

1. **图上的每个图元都能回到源数据字段**——每根柱高、每个点位置、每条曲线 y 值、
   每段误差棒长度，都要能指出它来自源表的哪一行、哪一列；
2. **标注与图例与数据逐项一致**——轴标签与单位、刻度、图例与系列、颜色映射、
   误差棒含义与源数据一致，科学实体名称拼写原样保留；
3. **交付物可编辑、可复核、可重绘**——SVG 文字保持可编辑文本（不转曲线）、
   有渲染 PNG/PDF、改数据后重跑脚本即得新图。

本技能**不负责**：统计方法本身的选择与显著性计算是否成立（那是数据分析方向的事）、
实验方案设计、以及“画得漂不漂亮”的美术判断。

## 什么时候用

- 输入里有**明确来源数据表**（CSV / TSV / XLSX 文件，或 case.json 里内嵌的 JSON
  表格 / Markdown 表格），任务是据此生成柱状、折线、散点、误差棒等数值类图表；
- 需要交付**可编辑矢量图**（投稿要能改字）+ **渲染预览** + **数据映射记录**。

## 什么时候不该用

- 输入是纯示意图 / 机制图 / 流程图（无数据表），应走对应的 diagram/机制图技能；
- 任务是做显著性检验、效应量计算等**统计推断**——本技能只把已有数值画准，
  不替你算 p 值或选方法；
- 没有可解析的数据表（只有图片、只有散文描述），本技能会**如实返回失败**
  而不是编造一条曲线。

## 运行方式（首选：跑单入口脚本）

官方 DeepSeek Harness 把 Skill 装到 `/skills/weekly-skill`，输入在 `/input`
（`case.json` + `task.md`），工作目录 `/app/work`，结果放 `/app/output`。
执行一条命令即可：

```bash
cd /skills/weekly-skill
python3 src/reproduce.py --input /input --work /app/work --output /app/output
```

入口脚本是**布局无关**的（会自动探测 `scripts/`），在开发树、`/skills/weekly-skill`
和 ARM bundle 布局下都能跑。若 `case.json` 不在 `/input` 而需要显式指定，
用 `--case <path>`；需要外部绘图规格时用 `--spec <spec.json>`。

如果数据在 `/input` 里、且图表要求能从数据+任务自动推断，那么上面这一条命令
就能完成全部工作。**只有当自动推断不符合案例的明确要求时**，才需要往下读第 2 节
手写 `figure_spec`。

## 1. 输入怎么读（data_loader）

脚本会自动按优先级找数据：

1. `case.json` 内嵌的表格（键名 `data` / `table` / `series` / `rows` /
   `data_table` / `source_data` / `records` / `values`；形状支持
   list-of-dicts、list-of-lists、dict-of-lists）；
2. `case.json` 指向的数据文件（键名 `data_file` / `table_path` / `csv` /
   `tsv` / `datafile` / `source_file` / `material` 等）；
3. `/input` 目录里的 `.csv / .tsv / .txt / .tab / .xlsx / .xls` 文件；
4. `task.md` 或 `case.json` 文本里的 Markdown 表格。

数据被归一化成 `{header, rows, origin}`，单元格自动做数值/字符串判定，支持
“12.3 ± 0.8”这种「值 ± 误差」单元格（值取 12.3、误差取 0.8）、千分位逗号、百分号。
找不到任何可用数据时，脚本返回 `status=failed` 并在 `uncertainty` / `sources`
里写明试了哪些、为什么失败——**绝不编造数据**。

## 2. 图型规格（figure_spec）

脚本读规格的来源（按优先级）：`case.json` 里的 `figure_spec` / `chart_spec` /
`figure` / `spec` / `plot` → `/input/spec.json` → 自动推断。
规格结构（所有字段都可省略，省略时自动推断）：

```json
{
  "chart_type": "bar",              // bar | line | scatter | errorbar | box
  "x_column": "group",              // 哪个列是 x / 分组轴
  "x_label": "Group", "x_unit": "",
  "y_label": "Concentration", "y_unit": "mg/mL",
  "title": "Figure 1",
  "series": [
    {"column": "control_mean", "label": "Control", "color": "#4C72B0",
     "error_column": "control_sem", "error_kind": "sem"},
    {"column": "treatment_mean", "label": "Treatment",
     "error_column": "treatment_sem"}
  ]
}
```

- `chart_type`：`bar` 柱状、`line` 折线/曲线、`scatter` 散点、`errorbar` 误差棒、
  `box` 箱线。
- `series[].column` 是数值列名；`error_column` 是误差列（可选），其值作为误差棒
  半长；`error_kind` 目前是**元数据**（sem/sd/ci），不用于计算——本技能只把误差
  列数值画成误差棒，不重新计算误差。
- 若同一单元格已是「12.3 ± 0.8」，即使不写 `error_column` 也会自动拆出 0.8 作为误差。

**自动推断**（不给规格时）：图型按 task.md/case 里关键词（误差棒/散点/折线/柱状…
及其英文）判定；x 轴取第一列非数值列（散点取第一列数值列）；数值列作为系列，
列名含 err/sd/se/sem/ci/误差/标准差/标准误 的列被识别为误差列并与其主列配对；
单位从列名后缀 `(unit)` / `[unit]` 解析。推断结果写入 result.json 的
`sources`（`figure_spec` 项的 `detection`），可复核。

## 3. 画图与导出（chart_engine）

matplotlib 后端为 Agg；导出参数统一：

- `svg.fonttype = 'none'` —— SVG 文字保持真实 `<text>`，可在 Inkscape/Illustrator
  里直接改字；
- `pdf.fonttype = 42` 且 `pdf.use14corefonts=False` —— PDF 嵌入 TrueType 真文本，
  可提取/可再编辑；
- PNG 以 300 dpi 导出，供投稿审阅与内嵌；
- 中文字体：检测到标签含 CJK 时会自动注册系统 CJK 字体（Noto/Source Han/
  WenQuanYi/SimHei/微软雅黑…）并回退；没有 CJK 字体时**如实告警**（写进
  `uncertainty`），而不是静默输出方框。

输出文件（在 `/app/output` 下）：`figure1.svg`、`figure1.png`、`figure1.pdf`、
`result.json`、`data_mapping.json`、`source_table.json`。

## 4. 数据→图元映射 + 校验（核心创新）

画完图后，脚本把每个图元**读回**它的几何值，与源表值比对：

- 柱状：`patch.get_height()` 与源单元格值比对；
- 折线：`line.get_ydata()` 逐点比对；
- 散点：`collection.get_offsets()` 的 (x,y) 比对；
- 误差棒：误差值来自源误差列，数值点 y 位置读回比对（几何读回能力在
  `verification` 中如实标注）。

每个图元一条映射记录，字段：
`{id, kind, series, category/x, value, drawn, error, unit, source_row,
source_column, color}`——`source_row` 是源表行号（0 起）、`source_column`
是列名。`verification` 输出 `{checked, matched, failed_items, legend_ok,
unmapped_source_cells, passed}`：`passed` 为真即“读回的几何与源数据全部一致、
图例与系列一致、所有源数值点都被画到”。任何不一致都会**降级 status 并点名**
（写进 `failed_items` / `unmapped_source_cells`），绝不“记了但不影响结论”。

## 5. 输出（result.json）

`result.json` 顶层必含：

- `case_id`（来自 case.json 的 `case_id/caseId/id`）；
- `status`（`success` / `partial` / `failed`）；
- `output_contract` 里声明的**所有**字段 + `output_contract_resolution`
  （`[{field, matched_producer, score, matched_keywords}]`，用字段名+描述做关键词
  匹配到本技能的规范生产槽位）；匹配不上的字段给
  `{"status":"not_matched","reason":...}`，**绝不用空列表冒充结果**；
- `sources` / `uncertainty` / `change_records`（诚实标注来源、版本、异常与修改记录）；
- `figure`（files + stats）、`data_mapping`、`verification`、`source_table`。

## 6. 异常处理

- 无数据 / 缺列：返回 `failed`/`partial`，`uncertainty` 写明缺哪列、试过哪些来源；
- 空值：该点跳过不画，但 `verification.unmapped_source_cells` 会列出所有
  源数值点是否都被画到，缺了会报；
- CJK 字体缺失：告警而非崩溃；
- 导出失败：`errors` 记录，`status` 降级为 `partial`/`failed`；
- 标签过长/遮挡：不做激进自动重排，`uncertainty` 里标注“长标签/遮挡需人工复核”。

## 7. 自查方法

```bash
python3 src/reproduce.py --self-test
```

自检在临时目录端到端跑真实管线，断言：SVG/PNG/PDF 非空、SVG 含可编辑 `<text>`
与单位文本、6 根柱的读回高度与源值一致、result.json 的契约字段非空、
**改一个源值重跑后 SVG 字节改变且新值反映到图**（重绘）、无数据时诚实失败。
`--self-test` 退出码 0 = 全过。

## 8. 适用范围与设计边界（如实）

- **覆盖**：柱状（分组/多系列）、折线（多系列）、散点、误差棒（柱/点式）、
  简单箱线；单一数据表、数值类图型、可解析单位后缀。
- **不覆盖**：热图、多面板组合（subplots 网格）、显著性星号排版（`* / ** / ns`
  的自动遮挡避让）、从 PDF 图里 OCR 提取数据。这些属于更大工程，本技能明确不承诺。
- **统计含义**：`error_kind`（sem/sd/ci）只作为元数据记录，图上的误差棒长度
  **等于**源误差列数值，不重算、不假设分布。
- 长分类标签、多系列颜色冲突（>10 系列）等边缘情况只告警不自动优化。

## 依赖

`matplotlib`、`numpy`；可选 `pandas`（仅 xlsx 读取需要）。见 `requirements.txt`。
平台镜像已预装 matplotlib/numpy/pandas/scipy（见 `environment/resources.yaml`）。