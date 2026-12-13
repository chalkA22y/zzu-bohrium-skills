# 布局与导出（references/02-layout-and-export.md）

## 布局（scripts/layout.py）

- **分层（ranked layout）**：沿主流向做最长路径分层（Kahn），**回流边不参与分层**，
  所以主序列沿一个方向推进，回流边沿远侧绕回，天然区分上下游。
- **动态层间距**：每层沿主轴的推进量 = 该层最宽的节点 + 层间间隙，标签多长都不重叠。
- **层内排序**：两层 barycenter 启发式减少交叉，但排序结果恒由输入决定（确定性）。
- **连线**：正交折线；回流边走下方（lr）或右侧（tb）绕回。
- **方向语义**：边 `direction` 是唯一几何语义来源。`forward` 沿主轴，`backward` 绕回
  且从分层/成环判定中剔除。`from`→`to` 永远是实际流向，箭头永远指向 `to`。

## 渲染（scripts/render.py）——三个后端共享同一画图路径

| 后端 | 产出 | 文字 | 字体策略 |
|---|---|---|---|
| SvgCanvas | 主交付：分层 SVG | `<text>` 可编辑 | `font-family` CJK 族栈，查看器负责显示 |
| PilCanvas | PNG 预览（2×） | ImageDraw.text | 找系统 CJK 字体；找不到降级并告警 |
| PdfCanvas | 矢量 PDF | drawString | reportlab 内置 `STSong-Light` CID（无需字体文件，中文不会方框） |

### 字体解析（find_cjk_font）

按优先级找 CJK 字体文件：`$CJK_FONT`/`$DSH_CJK_FONT` 环境变量 → Windows
（msyh.ttc/simhei/simsun）→ macOS（PingFang/STHeiti/Hiragino）→ Linux
（/usr/share/fonts 等，按文件名含 noto/sourcehan/wenquanyi/simhei/... 匹配）→
matplotlib 字体管理器。找不到返回 None，PNG 用 DejaVu 兜底（CJK 会豆腐块），并在
`export_checks.png.font=missing_cjk` 与 `uncertainty` 声明，**以 SVG/PDF 为准**。

### SVG 分层与追溯（可编辑性核心）

- 分层：`<g id="layer-title|layer-edges|layer-nodes|layer-legend|layer-notes">`，
  带 `inkscape:groupmode="layer"` `inkscape:label`，Inkscape 直接识别成图层面板。
- 文字：全部 `<text>`，不是路径/栅格。
- 追溯：每个节点 `<g>` 带 `data-entity-id`/`data-kind`/`data-source-locator`/
  `data-source-quote`；每条边带 `data-edge-id`/`data-edge-kind`；`<metadata>`
  内嵌完整 `{nodes, edges}` 追溯 JSON。

## 导出检查（result.json 的 export_checks）

`svg_produced`、`png.produced/width/height/font`、`pdf.produced/font`、`render_error`。
这些是"真的产出并成功写出文件"的运行证据，不是自述。