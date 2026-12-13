# 方法说明（method）

## 为什么这样设计

基础 Agent 的典型失败是"论文原文整段粘进默认模板、母版与版式没真继承、文本框溢出靠压字号、图表拉伸变形、只修前几页、导出后被替换字体/丢图"。本 Skill 的增量是一个**确定性模板适配层 + 回读式格式检查层**，全部落在 python-pptx（评测镜像已装），不依赖联网。

## 三条硬规则（可复核，不是"让模型润一下"）

1. **模板三段论**：主题（theme1.xml 的 fontScheme/colrScheme）→ 版式（占位符重排到统一版心）→ 占位符填充（`add_slide(layout)` + `slide.placeholders`）。三段都可被 `format_check` 回读证明。

2. **中英字体分开落**：西文走 `run.font.name`，中文走 `rPr/a:ea` 的 typeface。回读时两者都在主题集内才判"字体规范一致"。

3. **格式检查靠回读不靠记忆**：生成器把字号/颜色/对齐写进去后**重开文件**逐元素读回，再与规格比对。这能抓住"生成时以为设了、实际没落盘"（例如占位符继承导致 run 字号为 None）一类问题。

## 可验证性设计

- `format_check.json` 每个元素带 `latin/ea/size_pt/color/align`，任一偏离都进 `issues` 并标 severity。
- `evidence_map` 每条 quote 带 `status`（verified/fuzzy/unverified）与 `source_id`，逐字子串匹配判定。
- `selftest` 注入负样本（伪造 quote + 字体/字号偏差），若核验器空转则自检失败。

## 与 sibling skill 的分工

- 本题（09 ppt-template）：**模板适配 + 格式检查**；输入是"材料 + 目标版式"，输出是"套了模板、格式一致、证据可溯源的可编辑 pptx"。
- 08 ppt-authoring：内容组织（研究问题→方法→结果→局限的主线 + 每页 claim）。
- 07 ppt-gen：内容到页的生成与图表。三者共用同一套"逐字溯源 + 回读校验"的方法论，侧重点不同。