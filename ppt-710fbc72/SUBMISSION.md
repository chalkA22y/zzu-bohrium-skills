# SUBMISSION — 学术 PPT 模板与格式适配（09-ppt-template）

## 好任务

科研人员在做汇报时，最常见也最耗时的不是"想内容"，而是"套模板"：论文原文被整段粘进默认模板、母版与版式没真正继承、标题溢出靠把字号压到看不清、图表拉伸变形、只把前三页修好其余还是旧样式、导出 PDF 后字体被替换。这些问题的共同点是**过程不可复核、失败无法定位**。本题把这些写成一个可被 Agent 稳定调用的能力：把给定的论文/研究材料放进一个**真正套用了母版/版式/占位符**的目标模板，套用**可解释的字号/字体/配色/对齐规则**，产出**可编辑 pptx**，并附**逐项格式检查记录**——让"像一份 PPT"变成"能进真实科研流程的 PPT"。

## 好作品

一个确定性 Python 技能（python-pptx，评测镜像已装，无需联网）：

- **入口**：`python src/reproduce.py --case /input/case.json [--plan content_plan.json] --out /app/output`（布局无关，支持开发树/技能包/ARM bundle 三种布局）。
- **模板三段论（真正套用，可回读证明）**：主题字体/主题色写入 theme1.xml（fontScheme/colrScheme）→ 所用版式占位符重排到统一版心 → `add_slide(layout)` 通过占位符填标题/正文/页脚。中英字体分开落（西文 `name` + 中文 `a:ea`）。
- **字号/配色/对齐规则**：标题 28→正文 15→页脚 10 的层级；主题色角色（标题 accent1、正文 dk1、页脚 dk2）；标题/正文左对齐、跨页一致。见 `references/format_rules.md`。
- **溢出与图表**：标题/主张收缩至可读下限（绝不下压）；正文超上限**拆页**（不丢内容）；图片等比缩放（contain）不变形，图号与正文引用统一记录。
- **格式检查（回读式）**：重开生成的 pptx，逐元素读回字号/字体/颜色/对齐 + 母版/版式继承 + 主题字体回读 + 溢出估计 + 批量一致性，生成 `format_check.json/.md`。
- **证据映射不被破坏**：每页 claim→源定位 + 逐字 quote 核验（verified/fuzzy/unverified），骨架模式下 bullets 就是原文摘录，天然"未改写事实"。
- **输出**：`presentation.pptx` + `format_check.*` + `evidence_map.*` + `content_plan.json` + `result.json`（含 output_contract 字段 + 诚实 status/sources/uncertainty/change_records）+ 预览 PNG/PDF。

## 好效果

- **相对基础 Agent 的增量**：基础 Agent 会把文本堆进默认空白版式、不设主题、溢出就压字号、不校验也不留格式记录。本技能交付的是"主题真实写入 + 版式继承可查 + 逐项格式核验报告 + 逐字证据溯源"四件套，全部可复跑。
- **可验证性**：`scripts/selftest.py` 跑通 2/2（流水线全绿 + 负样本 falsification：伪造 quote 必标 unverified、字体/字号偏差必被格式检查标记），证明核验器不是空转。
- **跨平台**：同一技能包在 Windows（本机）与 Linux 云沙箱（Python 3.10.6 / python-pptx 1.0.2）产出数字一致（见交付报告实测证据）。
- **诚实边界**：评测镜像无 LibreOffice，预览为 matplotlib 文本版式图（非原生 Office 渲染），`result.json.preview_kind` 与 `uncertainty` 如实标注；溢出检查为字符宽度启发式。