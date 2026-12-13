# 运行证据与边界（RESULTS.md）

本文记录本技能在**自造示例材料**与**离线自检**上的真实运行证据。示例材料见
`examples/source-material.txt`（自造，非正式案例）；正式三案例与白板由平台提供，
本作品不代填。

## 1. 离线自检（scripts/selfcheck.py）

同一套断言在 Windows（Python 3.12.14）与 Linux（Python 3.10.6）都跑出
**`SELFCHECK PASS: 12 passed, 0 failed`**：

```
[ok] layout_no_overlap
[ok] layout_flow_order        rank T1=0 T3=2
[ok] svg_layers               分层 <g> 存在
[ok] svg_editable_text        文字为 <text> 且含原文标签
[ok] svg_trace_attr           SVG 内嵌 data-source 追溯
[ok] png_produced
[ok] validate_pass            verified 3/3 nodes, 3/3 edges
[ok] negative_fabricated_quote     verify 拒绝伪造引文 (failures=1)
[ok] negative_dangling_edge        边 E1: to 'NOPE' 未在 nodes 中声明
[ok] negative_unmarked_recycle     捕获漏标 backward 的回流边（成环 + 标记警告）
[ok] negative_duplicate_id         重复节点 id: T1
[ok] deterministic             两次 SVG 渲染逐字节一致
```

四个负样本（伪造引文 / 悬空连接 / 漏标 backward 的回流 / 重复 id）都被核验器拒绝，
证明核验器不是空转——这是「结果可核验性」的硬证据。

## 2. 示例端到端（自造装置 + 技术路线材料）

`examples/scene.json` 含两图：figure-1 连续气液反应装置示意图（10 节点 11 边，含回流与
两支温度传感器信号）、figure-2 技术路线图（4 阶段，含回流返回）。

**Windows 本地**（`python3 src/reproduce.py --case examples/case.json ...`）：

| 项 | 值 |
|---|---|
| status / case_status | `complete` / `complete` |
| verification.verdict / counts | `pass`，10/10（0 警告 0 失败） |
| 逐字追溯 | 14/14 节点、15/15 边全部 `verified` |
| 画布 | figure-1 1220×212；figure-2 292×456 |
| PNG 字体 | `C:/Windows/Fonts/msyh.ttc`（中文正确） |
| PDF | 本地未装 reportlab → `not_produced`（诚实标注） |

**Linux 云端（sdbxagent，Python 3.10.6 / Pillow 12.3.0 / reportlab 5.1.0）**：

| 项 | 值 |
|---|---|
| status / case_status | `complete` / `complete` |
| verification.verdict / counts | `pass`，10/10 |
| 逐字追溯 | 14/14 节点、15/15 边全部 `verified` |
| 产物 | figure-1/2 的 `.svg` `.png` `.pdf` 全部写出（8 个文件） |
| PDF 字体 | `STSong-Light`（reportlab 内置 CID，中文正确，无需系统字体） |
| PNG 字体 | `missing_cjk`（沙箱无中文字体 → 豆腐块，已在 uncertainty 声明） |
| `find_cjk_font()` | `None`（确认该镜像确实没有 CJK 字体文件） |

云端 result.json 的 `uncertainty` 原样：

> "PNG 渲染未找到中文字体，CJK 可能显示为方框；以 SVG/PDF 为准（PDF 用内置 CID 字体、中文正确）"

**跨平台一致性**：画布尺寸两侧逐点一致（1220×212、292×456），布局纯算术、无浮点/OS
依赖；同一 scene 两次渲染的 SVG 逐字节一致（selfcheck 的 `deterministic` 断言）。

## 3. 产物可复核性（抓关键字段）

- **SVG 分层可编辑**：`<g id="layer-title|layer-edges|layer-nodes|layer-legend|layer-notes">`，
  每条 `<text>` 可编辑；每个节点 `<g>` 带 `data-entity-id`/`data-kind`/
  `data-source-locator`/`data-source-quote`，`<metadata>` 内嵌完整追溯 JSON。
- **边方向正确**：回流边（未反应气体回流、选择性未达标返回）标 `direction=backward`，
  沿远侧绕回；主序列沿主轴推进。
- **步骤顺序正确**：`steps` 派生为 `S1→S2→S3→S4`，与正文四阶段编号一致。

## 4. 包规格（实测）

- 文件数 **21**、总计 **139.2 KB**、单文件最大 **27.2 KB**（render.py），全部 ≤500 KB。
- 扩展名全部在 `.md .py .txt .json .sh .tsv .csv .yaml .bib` 白名单内，**无 `.pyc` /
  `__pycache__` / 符号链接 / 二进制**。
- 云端上传 21 文件逐一 sha256 校验 `verified`。

## 5. 设计边界（诚实）

1. **无中文字体的最小 Linux 镜像上，PNG 会豆腐块**（本作品没往包里塞字体，也不联网拉）。
   规避：SVG 是可编辑矢量（查看器有 CJK 字体即正确显示），PDF 用 reportlab 内置
   STSong-Light CID（主流查看器均正确）。设 `CJK_FONT` 环境变量指向任意 CJK 字体即可让
   PNG 也正确。这是本作品唯一"导出后中文可能方框"的残留点，且有明确声明。
2. **图面几何是拓扑驱动的自动布局**，不是 P&ID 级精确管道走向；需要精确走向时可给每个
   节点手工 `x/y`（全部给才整表生效）。
3. **不做数据分析/数值拟合、不判断方案科学合理性、不做期刊排版**（题面明确定界）。
4. **不改写材料**：quote 必须逐字；去标点后才命中的会记 `fuzzy_match` 警告并进
   uncertainty，找不到则 `unverified` 失败——宁可降级不清。
5. 语义抽取（谁是实体、谁连谁、方向如何）由遵循 SKILL.md 的 Agent 完成；本作品把
   布局、渲染、逐字核验、契约字段路由全部做成确定性脚本，重复运行结果一致。