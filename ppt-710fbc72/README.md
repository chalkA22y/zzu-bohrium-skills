# Academic PPT Template & Format Adaptation

把学术材料（论文/研究笔记）放进一个**真正套用了母版/版式/占位符**的学术模板，套用可解释的字号/字体/配色/对齐规则，产出可编辑 `.pptx`，并生成逐项**格式检查记录**与**页级证据映射**。

## 一句话用法

```bash
python src/reproduce.py --case /input/case.json --work /app/work --out /app/output
# 可选：Agent 先写好内容组织 plan
python src/reproduce.py --case /input/case.json --plan /app/work/content_plan.json --out /app/output
```

## 环境检查

```bash
python src/reproduce.py --check
```

## 自检（在干净副本里跑，勿在 50 文件包内生成字节码）

```bash
PYTHONDONTWRITEBYTECODE=1 python scripts/selftest.py
```

预期 `SELF-TEST: 2 passed, 0 failed`。其中 falsification 用例会注入一条伪造 quote（必须标 unverified）与一处字体/字号偏差（必须被格式检查标记），证明核验器不是空转。

## 最小示例

```bash
python src/reproduce.py --case examples/demo-case/case.json --work /tmp/demo-work --out /tmp/demo-out
```

产出（`/tmp/demo-out/`）：`presentation.pptx`、`format_check.json/.md`、`evidence_map.json/.md`、`content_plan.json`、`result.json`、`previews/*.png` + `previews/deck_preview.pdf`。

## 目录

```
SKILL.md                技能说明（frontmatter + 用法 + 异常处理 + 自查）
src/reproduce.py        布局无关入口（--case / --plan / --check）
scripts/
  common.py             工具 + CJK 字体发现 + 溢出估计
  template.py           默认模板规格 + 主题/版式/占位符构建 + 版式发现
  ingest.py             防御式解析 case.json（材料/模板/约束/契约）
  plan.py               内容骨架（确定性摘录）+ plan 校验
  adapt.py              套模板 + 占位符填充 + 字号/配色/溢出/图表
  format_check.py       回读式逐项格式审计
  preview.py            matplotlib 文本版式预览（PNG + PDF）
  result.py             result.json + 证据映射
  pipeline.py           编排
  selftest.py           自检（含负样本 falsification）
references/             格式规则、方法、模板规格
examples/demo-case/     合成示例（非正式案例）
environment/resources.yaml
requirements.txt
```

## 关键方法（详见 `references/`）

1. **模板三段论**：主题写入 theme1.xml（fontScheme/colrScheme）→ 版式占位符重排到统一版心 → `add_slide(layout)` 通过占位符填内容。继承关系可回读证明。
2. **中英字体分开落**：西文 `run.font.name`，中文 `rPr/a:ea` typeface。
3. **格式检查靠回读不靠记忆**：重开 pptx 逐元素读回字号/字体/颜色/对齐，与规格比对。
4. **反捏造**：evidence quote 逐字子串匹配 + 数字核对。
5. **溢出**：标题/主张收缩到可读下限；正文超上限拆页（不丢内容）。溢出检查为字符宽度启发式（诚实标注为估计）。

## 依赖与局限

- 硬依赖：python-pptx；Pillow / matplotlib 用于预览；PyMuPDF 可选（PDF 材料）。
- 评测镜像无 LibreOffice：预览是 matplotlib 文本版式图，**不是**原生 Office→PDF 渲染（`result.json` 的 `preview_kind` 如实标注）。
- Linux 无 CJK 字体：预览里中文可能缺字；pptx 本体不受影响（字体名照常写入）。
- 外置 `.pptx` 模板按 layout name 启发式发现版式，与其命名约定强相关。
- 溢出估计是启发式，非真实字形度量。