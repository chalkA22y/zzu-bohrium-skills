# evidence-deck

学术 PPT 生成与编辑技能：把科研材料（论文/报告/数据）组织成**可编辑**的 PowerPoint，并让
**每一页都能追溯到原文**。页上的数字、主张都是从原文切片按字取出的证据，绝不凭空生成。

## 目录

```
SKILL.md                 技能入口（frontmatter + 流程 + 异常）
src/reproduce.py         布局无关入口（--input/--work/--output/--self-test）
scripts/                 确定性 Python 核心
  locator.py  pkgroute.py  布局无关定位与导入路由
  ingest.py                输入摄取（文本/PDF/DOCX/契约识别）
  claims.py                句子切分 + 角色主张抽取 + 数据表/图注识别
  plan.py                  页级叙事规划
  build.py                 python-pptx 可编辑成稿
  editdeck.py              编辑已有 .pptx（retitle/compress，保留母版）
  chart.py                 matplotlib 重绘图 + python-pptx 原生可编辑条形图
  render.py                reportlab PDF 预览（STSong 中文）+ matplotlib 逐页 PNG
  verify.py                正/负样本核验
  pipeline.py              端到端编排 + result.json（契约字段顶层落盘）
  selftest.py              --self-test
  fontfix.py               matplotlib 中文字体解析
examples/case.json        最小学术材料示例（自造，非正式案例）
examples/cn-case.json     中文材料示例（验证 STSong 中文预览）
examples/task.md          该示例的任务约束
```

## 依赖

- 必需：`python-pptx`
- 渲染/图表：`matplotlib`、`reportlab`（缺 reportlab 时仅缺 PDF 预览，其余不受影响）
- PDF 文本提取（可选，按可用性降级）：pypdf / fitz(PyMuPDF) / pdfminer，或环境里的 pdf-text-tool

平台沙箱已确认：Python 3.10.6 + pptx + matplotlib + PIL + numpy/pandas/scipy + svglib + reportlab。

## 运行

```bash
# 单案例
python src/reproduce.py --input <case_dir> --work <work_dir> --output <out_dir>
# 自检（内置 demo 案例，全断言通过退出码 0）
python src/reproduce.py --self-test
```

## 输入输出

见 `SKILL.md`「输入形态」与「输出契约」两节。