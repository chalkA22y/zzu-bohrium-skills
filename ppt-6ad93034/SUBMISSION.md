# SUBMISSION — evidence-deck（学术 PPT 生成，证据映射）

## 好任务

科研人员频繁把同一份材料"翻译"成幻灯片：组会、开题、答辩、评审。这一步的难点不在复制
段落，而在**取舍与重排**——哪些结果单独占页、方法压到几条、图 3 和图 4 谁先出现。现有
Agent 的典型失败：整段塞进文本框把页面压满；关键数字抄错或按印象取整；图表放占位图或
凭空生成曲线；改一页顺手改坏母版。本作品解决：**从科研材料确定性地产出结构清楚、每页
可追溯回原文、可编辑的学术 PPT**，并附可检查的版式预览。

## 好作品

一条命令完成端到端：

```bash
python src/reproduce.py --input /input --work /app/work --output /app/output
python src/reproduce.py --self-test    # 14 项断言全过退出码 0
```

- **输入**：`/input/case.json`（材料内嵌文本或 `material`/`pdf` 文件）+ `/input/task.md`
  （听众/页数/时长/语言约束）。JSON-Schema 风格的 `output_contract` 会被识别为契约，不会
  误当正文。若 case.json 带 `existing_pptx`/`starting_deck` 与 `edits`，自动进入**编辑模式**。
- **生成流程**：句子切分（保留字符偏移）→ 按叙事角色打分抽取主张（question/method/
  result/limitation/claim）→ 页级规划（每页有明确角色与要点预算）→ 从原文数据表重绘图表
  （matplotlib 图 + python-pptx 原生可编辑条形图双写）→ 生成可编辑 .pptx → 预览 → 写
  `result.json`。
- **编辑流程（最小原位）**：读入已有 .pptx（**python-pptx 只改文本，保留母版/配色/页脚**），
  支持 `retitle`（改目标页标题）与 `compress`（长正文按句截断），每条改动记 `before→after`。
- **真实渲染（诚实）**：优先用 office-renderer / LibreOffice 把真实 .pptx 渲染成 PDF
  （`preview_kind=native_office`）；无则降级 reportlab/matplotlib 自绘并标
  `preview_kind=fallback_reportlab`，绝不冒充真实渲染。中文 PDF 用 reportlab 内置
  STSong CID 字体（无字体文件也能正确显示）。
- **证据映射**：每页 `page_evidence_map[i].evidence[]` 含 `source_start`/`source_end`/
  `section`/`source_excerpt`（原文字符偏移精确到字节），任何数字都能核回原文。
- **契约字段落盘**：`output_contract`（JSON-Schema）的每个字段，按字段名（权 3）+描述（权 1）
  关键词匹配到产物值，**直接写到 result.json 顶层以契约自己的字段名**（评测器按这些名取数），
  匹配记录留在 `output_contract_resolution`；映射不到的填 `null` 并标 `matched:false`。
- **诚实层**：材料缺失/无数据表/缺图分别降级 `blocked`/`partial`，并写入 `sources`/
  `uncertainty`/`change_records`，**不伪造数字、不放假图**。
- **输出**：`presentation.pptx`（生成）或 `edited_presentation.pptx`（编辑）、
  `presentation.preview.pdf`、`previews/slide_*.png`、`result.json`。

## 好效果

- **可复跑**：脚本不读网络、不随机（matplotlib 仅渲染），同一输入产出确定结果；布局无关，
  在开发树 / 技能包 / ARM bundle 三种布局下都能定位脚本。
- **自检含负样本与编辑路径**：验证器会把篡改过的数字判为违规（`negative_control_caught`）；
  正样本 20 处数字/主张全部逐字命中原文、偏移合法；编辑模式（retitle/compress）验证母版保留、
  change_records 非空。
- **契约字段落到顶层**：demo 案例 4 个契约字段全部以契约自己的字段名出现在 result.json
  顶层且值非空（`editable_pptx`/`page_evidence_map`/`render_preview`/`status`）。
- **跨平台一致**：Windows（Py 3.12）与 Linux 沙箱（Py 3.10.6）自检均 19/19，数字一致；
  中文 PDF 在字体空白的 Linux 上仍用 STSong 正确渲染（`pdf_cjk_ok=true`），PNG 缺字体则
  `png_cjk_ok=false` 如实标注。
- **边界诚实**：PDF 文本提取走 pdf-text-tool → pypdf/fitz/pdfminer 降级链；编辑模式只支持
  retitle/compress 两类最小动作，复杂的重排/增删页/改配色不在范围（见 SUBMISSION「边界」）。