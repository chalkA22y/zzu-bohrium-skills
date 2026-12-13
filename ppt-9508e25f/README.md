# Academic Presentation Authoring (学术汇报内容组织 · 组织页面，保留证据映射)

把零散科研材料组织成**逻辑清晰、证据可追溯、可编辑**的学术汇报演示稿。
对应玻尔第二期 PPT 组题目 `ppt-9508e25f`。

## 一句话

`SKILL.md` 指导 Agent 读材料、按四段主线组织成 `content_plan.json`；
`src/reproduce.py` + `scripts/`（确定性 Python）负责**逐字溯源校验、生成可编辑
.pptx、生成页级证据映射、渲染预览、写 result.json**。

## 目录

```
SKILL.md                        技能本体（frontmatter + 完整方法与异常处理）
README.md                       本文件
requirements.txt                依赖清单（评测镜像已预装）
src/reproduce.py                布局无关入口（--case / --plan / --work / --out / --check）
scripts/
  __init__.py  common.py        共享工具：UTF-8、归一化、scripts 目录发现、字体探测
  ingest.py                     解析 case.json + 抽取材料文本（PDF/文本/内联）
  source_index.py               建源索引（章节/图/表/句子/数字，带页码） + 逐字定位
  skeleton.py                   确定性骨架（无 --plan 时的兜底）
  validate_plan.py              反捏造校验（逐字定位 + 图/表核对 + 度量数字核对）
  build_pptx.py                 生成可编辑 .pptx
  evidence_map.py               页级证据映射（json + md）
  render_preview.py             预览（LibreOffice 真实渲染，否则 PIL 线框）
  emit_result.py                result.json + output_contract 字段解析
  pipeline.py                   编排器（早落盘）
  selftest.py                   自检（含负样本，14 断言）
references/
  content_plan_schema.md        content_plan.json 完整 schema
  method.md                     每条规则与代码位置（可复核依据）
examples/demo-case/             最小调用示例（合成材料，明确标注为示例）
  case.json  task.md  material.txt  example_plan.json
```

## 快速验证

```bash
# 依赖检查（退出码 0 且打印版本）
python src/reproduce.py --check

# 自检（14 断言，含"捏造 quote 必须被抓"的负样本）
PYTHONDONTWRITEBYTECODE=1 python scripts/selftest.py

# 示例：合成材料 -> 组织好的 PPT（示例输出，非正式案例）
python src/reproduce.py --case examples/demo-case/case.json \
    --plan examples/demo-case/example_plan.json --work /tmp/demo-work --out /tmp/demo-out
# 无 plan 时跑确定性骨架：
python src/reproduce.py --case examples/demo-case/case.json \
    --work /tmp/demo-work --out /tmp/demo-out-skeleton
```

## 输出（`--out` 目录）

- `presentation.pptx` — 可编辑（真实文本框 + 每页 claim + Sources 脚注 + 演讲者备注）
- `evidence_map.json` / `.md` — 每页 → claim → source 定位 + `verified` 状态
- `result.json` — `case_id` + `output_contract` 各字段 + `status`/`sources`/`uncertainty`/`change_records`/`statistics`
- `previews/*.png` — 每页预览（`preview_kind` 标注真实渲染 or 内容线框）

## 依赖与版本

- python-pptx、Pillow、PyMuPDF（评测镜像 `sdbxagent` 已预装 python-pptx/matplotlib/Pillow/svglib/numpy/pandas/scipy；PyMuPDF 用于解析 PDF 材料，可选）。
- 无第三方运行时之外的手工步骤；路径按"环境变量 → 相对技能包 → 常见系统位置"查找，不在脚本里写死本机绝对路径。

## 限制（如实声明）

1. 验证的是"可追溯到原文"，不是"结论在科学上是否正确"。
2. 无 `--plan` 时是确定性结构化骨架，不含语义理解（草稿，非成品）。
3. 无 LibreOffice 时预览是 PIL 线框，不是 pptx 真实渲染（`preview_kind` 标注）。
4. 度量数字核对只验证"数字见于原文"，不验证数字-量纲绑定。

## 合规声明

包内不含 `__pycache__` / `*.pyc` / 符号链接；文件数 ≤ 50、单文件 ≤ 500KB、
总量 ≤ 2MB（见自检报告）。示例输入输出均明确标注为**示例，非正式测试案例**。