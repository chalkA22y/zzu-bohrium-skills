# paper2ppt — 论文转学术 PPT

把一篇论文变成**可编辑、可放映、证据可回溯**的学术 PPT。核心是「结构重写 + 反编造核验」，
不是「把段落贴进页面」。

## 一句话用法

```bash
# 复现完整流程（论文文字已提取到 paper.txt，主线叙事在 slides_plan.json）
python src/reproduce.py \
  --case /input/case.json \
  --paper /app/work/paper.txt \
  --plan  /app/work/slides_plan.json \
  --out   /app/output --work /app/work

# 自带示例自检（应输出 SELF-CHECK 6/6，退出码 0）
python src/reproduce.py --self-test
```

## 目录

```
SKILL.md                     # Agent 执行协议（先读这个）
src/reproduce.py             # 布局无关复现入口（--case/--paper/--plan/--self-test）
scripts/
  paper_model.py             # 论文 -> 事实模型（章节/图/表/参考文献/每个数字的位置）
  plan.py                    # 页计划 schema + 无模型兜底大纲 auto_outline
  build_deck.py              # python-pptx 生成可编辑 .pptx
  verify.py                  # 反编造 + 证据映射核验
  render_preview.py          # Pillow 逐页 PNG 预览
  contract.py                # output_contract 字段名动态解析
  run_deck.py                # 端到端编排
  selfcheck.py               # 自检（7 项断言，含负样本与中文解析）
references/
  method.md                  # 方法说明与已知边界
  plan-schema.md             # slides_plan.json 字段表 + 示例
  output_contract_map.json   # output_contract 字段 -> 产物 的关键词映射
examples/
  case.json / task.md / paper.txt            # 自造示例论文（GridFormer，非真实论文）
  slides_plan.example.json                   # 10 页主线叙事示例（全通过核验）
```

## 输入形式（健壮）
论文正文可在 `case.json` 的 `text`/`content`/`paper_text`/`material.text` 等字段内联，
也可 `material.file` 指向一个 .txt/.md 文件，或由 `--paper` 显式传入（Agent 用平台
`pdf-text-tool` 从 PDF 提取后写盘）。输出 `deck.pptx` + `evidence_map.json` + `previews/`
+ `result.json`。

## 产物说明
| 文件 | 说明 |
|-|-|
| `deck.pptx` | 可编辑演示文件（文字/图注/备注可编辑，16:9，Calibri + Microsoft YaHei） |
| `evidence_map.json` | 页级证据映射：每页要点 → 论文图/表/章节/段落定位与原文切片 |
| `previews/slide_*.png` | 逐页预览（Pillow 绘制；沙箱无 LibreOffice，非字体级精确渲染） |
| `result.json` | `case_id` + 全部 `output_contract` 字段 + `status`/`sources`/`uncertainty`/`change_records` + `output_contract_resolution` + `verification` |

## 适用范围与限制
- **适用**：有完整正文（文字可提取）的期刊/会议论文、学位论文、综述、preprint → 组会/评审汇报 PPT。
- **限制**：不嵌入论文原栅格图（图页用「编号+图注」诚实占位）；PDF 需 Agent 先提文字
  （平台沙箱无 PyMuPDF）；主线语义质量 = Agent 写的 `slides_plan.json`，确定性 `auto_outline`
  仅为兜底基线；集合成员式核验能拦「编造/改写」的数字，但不做数字-量绑定。
- **不负责**：科研绘图本身的图形美化、论文写作润色、公式/流程图的图形设计与重绘。

## 复现与验证
1. `python src/reproduce.py --self-test` → `SELF-CHECK 7/7`（含负样本：编造数字/悬空图表必被拦；含中文论文解析）。
2. 把整包复制到全新临时目录再跑一遍，确保不依赖开发树路径。
3. 云端/换机确认 `deck.pptx` 能打开、能编辑、备注保留（不依赖本机字体路径）。