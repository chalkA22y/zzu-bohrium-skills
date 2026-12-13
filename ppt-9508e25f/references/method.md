# Method — 可复核的规则与依据

本 Skill 的核心逻辑全部由确定性 Python 承载（不靠模型现场生成），因此重复运行
结果稳定、每条结论都能被第三方复核。下面是每一条规则与它对应的代码位置。

## 1. 溯源 = 逐字子串定位（`scripts/source_index.py::find_quote`）

- 材料先做 NFKC 归一化（上标/全角/不间断空格折叠），再统一小写、压缩空白。
- `evidence[].quote` 用同一归一化规则做**子串匹配**；命中即 `verified`，并返回
  `{document, page, char_start}` 三级定位。
- 未命中再做一句级 `difflib.SequenceMatcher` 相似度：`>= 0.85` 记 `fuzzy`（说明是
  改写而非逐字引用，诚实降级），否则记 `unverified` 并写入 `issues`。

**为什么不是"集合成员"或"关键词命中"**：子串匹配能区分"原文有这句"与"原文只
有这些词"。集合成员检查对词汇置换/捏造完全免疫（这是既往题的教训）。

## 2. 图/表引用 = 命名实体核对（`scripts/source_index.py::build_index`）

- 用正则 `Figure N` / `Fig. N` / `Table N` 抓图/表说明，产出 `fig:N`/`tab:N` 的
  id 集合，附带页码与说明文本。
- `slide.figure_refs` 与 `evidence.source_id` 里的 `fig:N`/`tab:N` 若不在集合里，
  记 `unverified_ref` 并在 `issues` 里点名。

## 3. 反捏造 = 度量数字核对（`scripts/validate_plan.py::_metric_numbers`）

只对"度量型"数字敏感（避免误报年份/小节号）：百分比、`>=2` 位小数、`Nx`/`N×`
倍数。这些数字必须出现在原文；否则记 `unverified_number`（疑似捏造）。普通整数、
年份、页码不在此检查范围内，避免噪声。

**边界（已知，不夸大）**：该检查是"数字必须见原文"，**不**验证数字与量纲的绑定
（原文有独立数字 `2` 时，"2%" 仍可能通过）。要做数字-量绑定需更大改动，如实记录
在此。

## 4. 主线 = 显式四段式 + 一页一主张（`scripts/skeleton.py` + SKILL.md 第 3.2 节）

- 主干固定为 问题→方法→结果→局限 四段，每段回答一个明确问题。
- 每页只允许一个 `claim`（单主张），bullets 是其支撑，避免信息堆叠。
- 叙述连贯由 `speaker_notes` + `transition` 承载。

## 5. 契约字段解析（`scripts/emit_result.py::resolve_contract`）

- 运行时读 `case.json` 里的 `output_contract`（dict），**不硬编码字段名**。
- 对每个字段名 + 要求描述做关键词匹配，映射到 15 个规范槽位（outline / key_points
  / evidence_map / pptx / speaker_notes / uncertainty / …）。
- 匹配不到 → 填 `{"status":"not_found","reason":...}`，**不填空值冒充完成**。
- 每个已解析字段同时 lift 到 `result.json` 顶层（运行时契约要求"result.json 包含
  output_contract 声明的所有字段"），并保留 `output_contract_resolution` 列表供验收。

## 6. 可编辑落地（`scripts/build_pptx.py`）

- 全部用 `python-pptx` 的真实文本框 + 演讲者备注，**不导成图片**，保证可编辑、
  可复制、可改写。
- 每内容页结构：章节 kicker → 标题 → "Key message"（claim 高亮）→ bullets →
  图/表占位 → 底部 "Sources: ..." 脚注 → 演讲者备注。

## 7. 预览（`scripts/render_preview.py`）

- 优先 `soffice/libreoffice --headless --convert-to pdf`（真实渲染）→ PDF 转 PNG。
- 无 LibreOffice 时用 PIL 画内容线框，并在 `result.json.preview_kind` 标注
  `content-wireframe`，不把线框冒充真实渲染。
- CJK 字体经 `find_font()` 探测；找不到时线框中文可能为方框（不影响 pptx 本体）。

## 8. 早落盘（`scripts/pipeline.py`）

- `run()` 一进入就先写 `result.json` 的 `in_progress` 骨架，保证 900s 预算内任何
  中断都有诚实的部分产物，而非空手而归。