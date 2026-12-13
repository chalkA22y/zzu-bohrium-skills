# data-figures — 科研数据图表生成与编辑 Skill

从来源数据表生成可编辑、可追溯、可更新的科研数据图表（柱状 / 折线 / 散点 / 误差棒 /
箱线），交付可编辑 SVG、300-dpi PNG、矢量 PDF，以及把每个图元映射回源表
行列的数据映射与一致性校验结果。

## 目录结构

```
SKILL.md               技能入口说明（给 Agent 读）
README.md              本文件（使用 / 方法 / 限制）
requirements.txt       依赖声明
src/reproduce.py       单入口（布局无关）：读 /input -> 画图 -> 写 /app/output
scripts/
  locator.py           scripts 目录定位标记
  data_loader.py       来源数据提取（CSV/TSV/XLSX/内嵌 JSON/Markdown 表格）
  figure_spec.py       图型规格解析 + 自动推断（图型/x/系列/单位/误差列）
  chart_engine.py      画图 + 数据->图元映射 + 读回校验 + SVG/PNG/PDF 导出
  fontfix.py           可编辑 SVG/PDF 的 rcParams + CJK 字体回退
  contract.py          output_contract 解析 -> result.json 组装
  pipeline.py          run_case 总装
  selftest.py          端到端自检（在临时目录跑，不污染包）
examples/              最小调用示例（示例，非正式案例结果）
```

## 运行

```bash
python3 src/reproduce.py --input /input --work /app/work --output /app/output
python3 src/reproduce.py --self-test
python3 src/reproduce.py --input examples --work /tmp/w --output /tmp/o --spec my.json
```

## 关键方法

1. **数据归一化**：CSV / TSV / XLSX / 内嵌 JSON / Markdown 表格一律归一化为
   `{header, rows, origin}`，单元格做数值/字符串判定，支持 `12.3 ± 0.8` 值±误差、
   千分位与百分号。
2. **图型规格**：`chart_type`（bar/line/scatter/errorbar/box）+ x 列 + 系列列 +
   可选误差列 + 单位/标签；缺省时按关键词 + 列名模式自动推断，推断依据落进
   `result.json` 可供复核。
3. **数据→图元映射**：画完后从 matplotlib 读回每个图元几何值，与源单元格比对；
   每个图元存 `{source_row, source_column, value, drawn, error, unit, color}`。
4. **编辑与更新**：`svg.fonttype=none`（可编辑文本）、`pdf.fonttype=42`（内嵌真）
   ；脚本由数据驱动，改数据重跑即得新图（自检里显式验证了这一点）。
5. **诚实交付**：无数据/缺列/CJK 字体缺失/导出失败都如实标注，
   `status` 用 success/partial/failed，`sources`/`uncertainty`/`change_records`
   齐全，绝不编造数字或来源。

## 限制

- 覆盖数值类单一数据表图型；不覆盖热图、多面板组合、显著性星号自动避让、
  从 PDF 图像 OCR 提数。
- 误差棒长度 = 源误差列数值本身；`error_kind`（sem/sd/ci）只作元数据，不重算统计量。
- >10 系列颜色冲突、超长分类标签只告警不自动优化。

## 依赖与来源

- 依赖 `matplotlib`、`numpy`；可选 `pandas`（xlsx）。见 `requirements.txt`。
- 字体：优先用 matplotlib 自带 DejaVu；含中文时回退到系统 Noto / Source Han /
  WenQuanYi / SimHei / 微软雅黑，均无则告警。
- 本 README 与 SKILL.md 描述一致；示例产物在 `examples/`，明确标注为示例。