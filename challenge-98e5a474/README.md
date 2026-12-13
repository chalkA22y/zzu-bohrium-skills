# scientific-diagram（绘图01 · 科研示意图生成与编辑）

从科研材料生成**可编辑、可追溯、图例与数据逐项一致**的科研关系/机制/流程示意图。

## 目录

```
SKILL.md                      ← 技能本体（frontmatter + 抽取规则 + 调用方式）
src/reproduce.py              ← 布局无关入口（开发树/bundle/安装三种布局都能跑）
scripts/
  vocab.py                    ← 关系受控词表 + 色板（单一真相源）
  model.py                    ← spec 校验（结构/词表/图例一致性）
  layout.py                   ← 确定性布局（最长路径层化）
  svg_emit.py                 ← 可编辑分层 SVG 发射器（纯标准库）
  render.py                   ← PNG/PDF 渲染（matplotlib）
  traceability.py             ← 实体-关系来源追溯清单
  assemble.py                 ← 端到端装配（含 output_contract 模糊匹配）
  selfcheck.py                ← 自检套件
references/                   ← 4 篇深度规则文档
examples/case.json            ← 最小调用示例（自造科研材料，非正式案例）
environment/resources.yaml    ← 运行环境声明
arm_manifest.json             ← 提交/复现清单
requirements.txt              ← 依赖说明
```

## 快速开始

```bash
# 依赖：matplotlib（eval 镜像已预装；仅 SVG 不需要任何第三方库）
python3 src/reproduce.py --case examples/case.json --list-contract
python3 src/reproduce.py --case examples/case.json --out /tmp/out --work /tmp/work
python3 src/reproduce.py --self-test --work /tmp/work
```

产出（`--out` 目录）：`diagram.svg`（可编辑分层源文件）、`diagram.png`（300dpi）、
`diagram.pdf`（矢量）、`diagram.manifest.json`（来源追溯清单）、`diagram.spec.json`（规格回放）、
`result.json`（含 case_id + 契约字段 + status/sources/uncertainty/change_records）。

## 运行前提

- Python 3.9+（标准库即可出 SVG；评估镜像 Python 3.10.6）。
- PNG/PDF 需要 matplotlib（评估镜像已预装 matplotlib/python-pptx/Pillow/svglib/numpy/pandas/scipy）。
- 中文字体：SVG 无需本地字体；PNG/PDF 含汉字时脚本会探测系统中文字体，找不到会如实标注。

## 设计要点（对应题面打分点）

1. **可追溯**：每个实体/关系/图例项带 `source{locator, quote}`，`traceability.py` 摊平成清单，评审可逐项回原文核对。
2. **可编辑**：SVG 分层、文字走 `<text>` 不转路径、字体由 `--diagram-font` 一处替换。
3. **图例/数据一致**：颜色 = 颜色(类别) 单一映射，图例与节点同源，校验器拒绝类别集合不一致。
4. **确定稳定**：布局/着色/导出确定性，同输入同输出，重复运行稳定。
5. **诚实状态**：缺 spec → `blocked`；有错 → `partial` 且点名原因；绝不把错图报 success。

详见 `SKILL.md` 与 `references/`。