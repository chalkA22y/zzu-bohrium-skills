# 模板规格与格式规则（可复用）

本文档是 `scripts/template.py` 里 `DEFAULT_TEMPLATE_SPEC` 的人类可读说明；`references/template_spec.json` 是它的序列化镜像。二者以代码为唯一真值，JSON 仅作可读/可复用的副本（改代码须同步两处，否则以代码为准）。

## 1. 主题（theme）

- 幻灯片尺寸：16:9，13.333 × 7.5 英寸。
- 主题字体（fontScheme）：
  - major（标题）：latin `Arial`，east-asian（CJK）`Microsoft YaHei`。
  - minor（正文）：latin `Arial`，east-asian `Microsoft YaHei`。
- 主题色（colrScheme）：`dk1 1F2A44`（正文深灰蓝）、`lt1 FFFFFF`、`dk2 1F4E79`（深蓝）、`lt2 EEF2F8`、`accent1 1F4E79`、`accent2 2E74B5`、`accent3 C00000`（强调红）、`accent4 548235`、`accent5 BF8F00`、`accent6 7030A0`。

主题字体/主题色通过改 theme1.xml 的 `a:fontScheme` / `a:clrScheme` 落地（真正的主题层，不是只改每页 run）；同时每个 run 也显式写 latin + `a:ea` + 字号 + RGB 颜色，保证任何阅读器（含回读校验）都能看到一致结果。

## 2. 字号层级（font_hierarchy，单位 pt）

| 层级 | 字号 | 用途 |
|-|-|-|
| title | 28 | 每页标题（封面同） |
| section | 24 | 章节/结论页标题 |
| body_large | 18 | 副标题、章节标签 |
| claim | 16 | 本页唯一主张（加粗斜体） |
| body | 15 | 正文 bullet |
| caption | 12 | 图表说明（保留值） |
| footnote | 10 | 页脚 Sources |

可读下限：正文不低于 12 pt；标题收缩下限 16 pt（绝不下压到不可读）。

## 3. 版心（margins_in）

left 0.5" / right 0.5" / top 0.4" / bottom 0.35"（内容安全区）。所用版式的标题/正文占位符被统一重排进该版心，正文区高度 = 页高 − top − bottom − 标题带 − 页脚带。

## 4. 颜色角色（color_roles）

| 元素 | 主题色槽 |
|-|-|
| title / kicker | accent1 |
| claim | accent2 |
| body | dk1 |
| footnote | dk2 |
| 强调 | accent3 |

## 5. 对齐与间距

- 标题：左对齐、加粗。
- 正文：左对齐；一级 bullet 与段后距 6 pt，二级 3 pt。
- 页脚：左对齐，字号 10，统一 "Sources: …"。
- 版式重排后，标题起位与字号在**所有页一致**（格式检查里逐项核）。

## 6. 溢出与自动适配规则（可解释阶梯）

1. 标题超长：字号从 28 起，每次 −1 pt 收缩至 16（可读下限），仍溢出则**换行**（word_wrap），不截断。
2. 正文 bullet 超每页上限（默认 6 条）：**拆成连续页**（"标题 (cont.)"），保留全部内容，不靠压字号。
3. 正文若较多但未超上限：字号 15 → 逐 0.5 pt 收缩至 12，仍溢出则拆页。

## 7. 模板覆盖（case.template）

case 里的 `template` 字段可三种形态：

- **dict**：与默认规格 deep-merge（深合并），覆盖主题色/字体/字号/版心等任一键。
- **str 指向 .pptx**：加载该模板文件，按 layout name 发现版式（title/section/content/two_content…），**追加**内容而不破坏其已有页。
- **str 指向 .json**：加载该文件作为 dict 覆盖。

外置 `.pptx` 模板的版式索引与其命名约定强相关，属于已知边界。