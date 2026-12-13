# 04 · 可编辑源文件与导出合规

> 交付物要同时有「可继续编辑的源文件」和「符合期刊/模板要求的导出件」。

## 1. 可编辑 SVG 的完成标准（题面原话）

1. **分层**：`<g id="layer-background|title|containers|entities|entity-labels|relationships|relation-labels|legend">`，编辑器里可单独开关/改色/移动；
2. **文字可编辑**：所有标签 `<text>/<tspan>`，**不转 `<path>` 轮廓**（改一个标签不用重画）；
3. **字体可替换**：字体由 `<style>:root{--diagram-font}` 一处控制，改一行即全局换字体；也可 `--font-family` 重新导出。

验收手段（`scripts/selfcheck.py` 已内置对应断言）：
- SVG 里存在 `<text`；
- 标签文字不在任何 `<path .../>` 的坐标数据里；
- 存在分层 `<g id="layer-...">`；
- 抑制关系的连线上存在 `mrk-bar`（横杠）、激活存在 `mrk-arrow`（箭头）。

## 2. 导出参数

| 产物 | 参数 | 说明 |
|---|---|---|
| `diagram.svg` | 矢量 | 源文件；文字可选中、可搜索 |
| `diagram.png` | 300 dpi（`--dpi` 可调） | 光栅预览；`W/72×300` 像素级分辨率 |
| `diagram.pdf` | 矢量 | 文字保持矢量（非位图）；可直接进论文 |

重定向到不同分辨率：`python3 src/reproduce.py ... --dpi 600`。

## 3. 字体与 CJK

- 默认字体栈：`DejaVu Sans, Noto Sans CJK SC, Microsoft YaHei, sans-serif`（SVG 可编辑）。
- PNG/PDF 的字体由 matplotlib 负责：脚本会探测并注册系统中的 CJK 字体（Noto Sans CJK / WenQuanYi / Microsoft YaHei / SimHei 等）；**找不到**时给出 warning 并写进 `uncertainty`（PNG/PDF 汉字可能显示方框，SVG 不受影响）。
- 换字体不换图：`--font-family "Noto Serif CJK SC"`，或编辑 SVG `:root` 的 `--diagram-font`。

## 4. 期刊合规自检清单（人可复核）

1. 分辨率 ≥ 300 dpi（位图）；
2. 文字是矢量（PDF/SVG里可选中）；
3. 线宽 ≥ 0.5 pt（脚本默认 1.2–1.6 px @ 72dpi，符合打印最小线宽）；
4. 颜色为色盲安全色板（Paul Tol muted），黑白打印仍可分辨边界（节点有边框）；
5. 图例与图内颜色一致（构造性保证）。

注意：本 Skill 不负责具体期刊的**排版模板**（那属于 paper2ppt/排版题），只保证"源文件+导出件"齐备且参数可复核。

## 5. 复现性

- 渲染不写时间戳、不引入随机数；同一 spec → 同一 SVG/PNG/PDF/result.json（换行符除外，Linux 为 LF）。
- `diagram.spec.json` 是渲染的唯一输入（可回放）；`diagram.manifest.json` 是可核对清单。