# PHASE 4 报告：把「交付审计」这一族字段补进技能包

> 对象：`build/product-arena-08-3027d350`（郑大玻尔 AI 产品挑战赛 阅读01｜文献文档解析）
> 基线：两次已提交成绩 55.33 / 56.00（attempt 121236 / 121287），同题榜首 84。
> 本文件只写**跑出来的数**。凡是没跑过的一律不写；凡是保留的失败项一律留在结论里。
> **本轮未提交**（没有执行 `playground submit`），也没有改动评测器、没有自评分数。

---

## 1. 改了什么（文件级清单）

| 文件 | 动作 | 说明 |
|---|---|---|
| `scripts/audit.py` | **新增**（1076 行） | 交付审计层：两个状态、缺失声明、文档结构、答案核验、逐条检查 |
| `scripts/assemble.py` | 改 | 骨架先落盘即带完整元字段；`route_fields()` 改为返回 `{filled, missing, unmapped, resolution, struct, tables, doc_struct}`；成功路径调 `audit.audit(...)`；两条失败路径调 `audit` 的建场函数 |
| `scripts/run_case.py` | 改 | `--payload` 路径也调 `audit.enrich()` 把元字段抬到结果根；`--validate` 增印 `parse_status / case_status / missing_information / answer_evidence / verification` |
| `scripts/layout.py` | 改（**加法**） | `analyze()` 输出的 `sections` 补 `page / ordinal / bbox / pages / char_count`（原来只有 `level/title/line_count`，导致章节页码在结构层全丢） |
| `scripts/structure.py` | 改（**加法**） | `sections_with_locators()` 在没有原始 `lines` 时回退用上一条摘要，页码不再丢 |
| `scripts/selfcheck.py` | 改 | 12 项 → **15 项**，新增三条默认离线检查（见 §6） |
| `examples/input/blocked-case.json` | **新增** | 验收用例：输入可读但必备项不存在 |
| `examples/input/local-case.json` | 改 | 契约里 `figures` 换成 `reading_order`（该样本有 0 张图），使本地示例跑出 `complete`；「答不出」的形态由 `blocked-case.json` 专门承担 |
| `examples/output.example.json` | 改 | 换成 `local-case.json` 的**真实运行产物**（仅截断样例列表，计数未改） |
| `README.md` / `SKILL.md` / `references/03-quality-gates.md` / `arm_manifest.json` | 改（文档同步） | 七字段说明、两个状态口径、自检 15/15、新增闸门 7；manifest 的 `selfcheck` 与三份 artifact 校验和按**当前实测值**刷新，并登记 `scripts/audit.py` |
| `RESULTS.md`、`demo/`（6 个文件）、`src/reproduce.py`、`extract_pdf.py`、`evaluate.py`、`ab_compare.py`、`classify_bridged.py`、`bootstrap.py`、`references/01,02`、`eval/`、`evidence/` | **未动** | `RESULTS.md` §14 与 `demo/` 原文一字未改 |

---

## 2. 六个必改点的落点，以及字段的真实样例

### 2.1 `parse.status` 与 `case_status` 拆开（状态由校验决定）

`audit.audit()` 里两个结论独立推导：

- `parse.status`：`ok`（后端产出坐标+行且未降级）/ `partial`（降级或骨架）/ `failed`（无后端、无 PDF、提取异常、零行）；
- `case_status`：`failed`（解析失败）→ `blocked`（有必填字段答不出）→ `incomplete`（字段都有值但有答案未通过核验、或有未解析项）→ `complete`（全部字段有实质内容**且**全部答案核验通过）。
- 平台 `status` 由它派生：`failed`→`failed`，`complete`→`complete`，其余→`partial`。
- 骨架（`--scaffold`）固定 `incomplete`，元字段全部标 `pending`、`score 0.0`。

真实输出（`demo/cn-sample.pdf`，`local-case.json`）：

```json
"parse": {"status": "ok", "pages": 3, "lines": 114, "backend": "pymupdf", "degraded": false},
"case_status": "complete",
"case_status_reason": "每个必填字段都有实质内容，且 26 条答案全部通过逐字引用校验。",
"status": "complete"
```

骨架（`run_case.py --scaffold`，进游戏第一步先落盘；实测）：

```json
"status": "partial", "parse": {"status": "partial", "reason": "骨架阶段：尚未解析。"},
"case_status": "incomplete",
"case_status_reason": "骨架阶段：尚未解析，字段全部是占位（见 output_contract_resolution 的 answered=false），还没有任何答案可核验，所以既不宣布缺失、也不允许写成 complete。",
"missing_information": [],            // 还没判过，就不宣布缺失
"missing_fields": ["evidence","parse_result","reading_order","sections","tables","uncertainty"],  // 平台口径：还没有值的字段
"answer_evidence": {"checked": 0, "verified": 0},
"output_contract_resolution": [{"field": "parse_result", "matched_producer": "pending", "score": 0.0, "answered": false}]
```

这里刻意让 `missing_information` 与 `missing_fields` 分工：前者是**审计结论**（判定答不出才写），
后者是**平台口径**（还没有值的字段）。骨架两者都为「未判」，所以 `case_status` 只能是 `incomplete`。

### 2.2 `missing_information` 用 `[{field, kind, detail}]`，非空即 `blocked`

`kind` 只有三种：`object_not_present` / `not_reported_in_source` / `parse_failed`。
空盒子（`count==0` 或 `status=empty/unavailable/degraded`）**不算答了**。

### 2.3 加厚 `document_structure`（每一项都带 `page`）

字段：`source / title / authors / affiliations / abstract / section_tree / sections / captions / tables / equations / references / headers_footers / footnotes / cross_page / page_index / note`。

真实样例（`papers/bert.pdf`，16 页真实论文）：

```json
"source": {"file": "bert.pdf", "backend": "pymupdf", "degraded": false,
           "pages": 16, "lines": 1760, "bbox_convention": "top-left origin, [x0, y0, x1, y1], PDF points"},

"sections": [
  {"level": 0, "title": "", "page": 1, "pages": [1], "line_count": 5, "char_count": 208,
   "bbox": [116.52, 67.92, 481.03, 86.59]},
  {"level": 1, "title": "Abstract", "page": 1, "pages": [1], "line_count": 26, "char_count": 1065,
   "bbox": [158.89, 222.02, 203.38, 237.58]},
  {"level": 1, "title": "1 Introduction", "page": 1, "pages": [1, 2], "line_count": 84,
   "char_count": 3849, "bbox": [72.0, 554.8, 154.81, 570.36]},
  {"level": 1, "title": "2 Related Work", "page": 2, "pages": [2], "line_count": 4,
   "char_count": 157, "bbox": [72.0, 488.28, 161.09, 503.83]}
],

"tables": [{
  "table_index": 0, "page": 7, "page_span": [7, 7], "may_continue_on_next_page": false,
  "bbox": [82.87, 100.79, 480.83, 146.12], "n_cols": 5, "row_count": 4, "row_count_in_cells": 4,
  "header": ["Human", "-", "-", "", "82.3 91.2"],
  "rows": [{"row": 0, "page": 7, "cells": ["Human", "-", "-", "", "82.3 91.2"]},
           {"row": 1, "page": 7, "cells": ["#1 Ensemble -nlnet", "-", "-", "", "86.0 91.7"]}]
}],

"captions": {"figure_count": 6, "table_count": 10,
  "figures": [{"page": 3, "ordinal": 41, "number": "1", "label": "Figure",
    "bbox": [72.0, 257.41, 525.55, 269.41],
    "text": "Figure 1: Overall pre-training and ﬁne-tuning procedures for BERT. ..."}]},

"equations": {"count": 16, "numbered_count": 0, "equation_numbers": [],
  "items": [{"page": 4, "ordinal": 23, "kind": "inline",
    "bbox": [72.0, 375.85, 290.27, 396.4], "text": "vector of the special [CLS] token as C ∈RH,"}]},

"references": {"entry_count": 78, "line_count": 264, "entries_stored": 40, "truncated": true,
  "merge_rule": "条目 = 上一行以句读收尾且本行以大写/编号开头则起新条",
  "entries": [{"page": 10, "ordinal": 1, "text": "Alan Akbik, Duncan Blythe, and Roland Vollgraf."}]},

"page_index": [{"page": 1, "line_count": 86, "columns": 2},
               {"page": 2, "line_count": 98, "columns": 2}]
```

章节树（`section_tree`，真实嵌套，不是 21 个平铺根节点）：

```
- [L0 p1-[1] 5 行] (前言)
  - [L1 p1-[1] 26 行] Abstract
  - [L1 p1-[1, 2] 84 行] 1 Introduction
  - [L1 p2-[2] 4 行] 2 Related Work
    - [L2 p2-[2] 48 行] 2.1 Unsupervised Feature-based Approache…
    - [L2 p2-[2, 3] 66 行] 2.2 Unsupervised Fine-tuning Approaches
    - [L2 p3-[3] 10 行] 2.3 Transfer Learning from Supervised Da…
  - [L1 p3-[3, 4] 77 行] 3 BERT
    - [L2 p4-[4, 5] 144 行] 3.1 Pre-training BERT
    …
  - [L1 p10-[10, 11, 12, 13, 14, 15, 16] 740 行] References
```

### 2.4 `answer_evidence`：每条答案回原文逐字重查

口径：每条答案带 `{page, quote}`；先在该页找，再全文找；归一化只做「折叠空白 + 去软连字符」；
宽松匹配（连空白一起去掉）只作证据、**不计入 verified**。表格答案另做
`table/row/column/value` + 数字溯源；派生数字（逐页行数）用重算而不是引用。

BERT 真实结果：

```json
{"checked": 124, "verified": 124, "pass_rate": 1.0, "verified_on_other_page": 0,
 "relaxed_only": 0, "unverified": 0, "page_hint_checked": 124, "page_hint_correct": 124,
 "digits_checked": 156, "digits_traced": 156,
 "table_cell_checks": {"checked": 101, "passed": 101},
 "items": [{"field": "parse_result", "page": 1,
            "quote": "BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding Jacob Devlin …"}]}
```

### 2.5 `verification`：11 项真实执行过的检查，逐条 pass/fail

`papers/bert.pdf` 的完整清单（**含 1 项 fail，保留可见**）：

```
[pass] contract_coverage          :: 必填 6 个，已答 6 个，未答 0 个。
[pass] page_number_range          :: 全部页码落在 [1, 16] 内。
[pass] quote_verbatim             :: checked=124 verified=124 relaxed_only=0 unverified=0 pass_rate=1.0
[pass] page_hint_correct          :: 带页码提示 124 条，页码正确 124 条。
[pass] number_traceable           :: 数字 token 156 个，可溯源 156 个。
[pass] table_cell_consistency     :: 单元格答案 101 条，通过 101 条。
[fail] table_grid_alignment       :: 表格行 27 条，网格与行文本对齐 11 条；对不上的那些行，
                                     row/column 只对网格有效、不对源文件行号有效
[pass] derived_number_recompute   :: 重算项 16 个，一致 16 个。
[pass] missing_declaration_consistency :: missing_information 声明 0 个字段：（无）。
[pass] reading_order_no_cross_column_jump :: 跨栏跳转 0 次
[pass] platform_contract_fields   :: CONTRACT.md 第 3 节的 7 个通用根字段全部存在且非空。
verdict = {"checks": 11, "passed": 10, "failed": 1, "cross_column_jumps": 0}
```

### 2.6 契约字段镜像到结果根 + `output_contract_resolution`

`audit.enrich()` 把 7 个元字段 + `cross_column_jumps` 抬到结果根，`missing_fields` 与
`missing_information` 做并集，`status` 按 `case_status` 派生。`output_contract_resolution`
是**列表**，逐字段写清被哪条路由命中（真实值）：

```json
[{"field": "parse_result", "matched_producer": "markdown", "score": 1.0,
  "matched_keywords": ["parse", "result"], "required": true, "answered": true,
  "value_type": "str", "empty_kind": null},
 {"field": "figures", "matched_producer": "figures", "score": 1.0,
  "matched_keywords": ["figure", "fig"], "required": true, "answered": true,
  "value_type": "dict", "empty_kind": null}]
```

语义没命中的字段落到通用摘要器（`score 0.25`、`status=low_confidence`），而不是整片留空。

---

## 3. 真实 PDF 实测（本机、本轮代码、`$env:PYTHONPATH=<pymupdf 目录>`）

命令模板：

```bash
python scripts/assemble.py --case examples/input/example-case.json --pdf <论文>.pdf \
                           --out result.json --work work/
```

| 样本 | 页 | 行 | 章节 | 表格 | 公式 | 参考条 | 答案 checked/verified | 通过率 | `parse` | `case_status` | 检查 | 耗时 |
|---|---:|---:|---:|---:|---:|---:|---|---:|---|---|---|---:|
| `demo/cn-sample.pdf`（合成，3 页） | 3 | 114 | 14 | 1 | 0 | 6 | 26 / 26 | 1.0 | ok | complete | 10/11 | 0.46 s |
| `bert.pdf`（arXiv 1810.04805v2） | 16 | 1760 | 21 | 6 | 16 | 78 | 124 / 124 | 1.0 | ok | complete | 10/11 | 1.26 s |
| `roberta.pdf`（arXiv 1907.11692） | 13 | 1354 | 24 | 9 | 10 | 19 | 123 / 123 | 1.0 | ok | **blocked**（figures=0） | 8/11 | 1.10 s |
| `attention.pdf`（arXiv 1706.03762v7） | 15 | 626 | 24 | 3 | 14 | 42 | 70 / 70 | 1.0 | ok | complete | 9/11 | 0.97 s |
| `resnet.pdf`（arXiv 1512.03385v1） | 12 | 1272 | 7 | 10 | 44 | 64 | 194 / 194 | 1.0 | ok | complete | 9/11 | 1.26 s |
| `gpt3.pdf`（arXiv 2005.14165v4） | 75 | 4158 | 53 | 4 | 198 | 20 | 212 / 212 | 1.0 | ok | complete | 9/11 | 5.98 s |
| `gpt4.pdf`（arXiv 2303.08774v4） | 100 | 4787 | 40 | 3 | 7 | 252 | 146 / 146 | 1.0 | ok | complete | 9/11 | 3.63 s |

- **页/行/章节/表格/参考条与 `RESULTS.md` §3、§14 的既有实测数完全一致**（BERT 1760 行 / 21 章 / 6 表 / 78 条，RoBERTa 1354 / 24 / 9 / 19），
  我的 `layout.py` 改动是纯加法，**没有把任何既有数字改小或改大**。
  为验证这一点，本轮又跑了一次 `scripts/evaluate.py --pdf bert.pdf --pdf roberta.pdf --repeat 2`
  并与包内 `eval/real-papers.json` 逐字段对比：**只有 `timing_s` 有机器噪声差异，其余全同**。
- **确定性：4 篇真实论文各跑两遍，`result.json` 逐字节一致**（本机 sha256 前 16 位：
  attention `42d9a5380f6af645`、resnet `9a0a3818bb8d7d0d`、gpt3 `34cad6a1b32cc7cb`、gpt4 `4943c3054a67d2d5`）。
  这与 `RESULTS.md` §14 的「4/4 输出哈希一致」结论同向，且这次覆盖的是**新增字段**。
- **答案逐字核验在真实论文上是 100%**：7 个样本合计 `checked = 795`、`verified = 795`。
  数字溯源 543/543（resnet）、156/156（bert）、151/151（roberta）等全部通过。
- **耗时**：100 页 / 4787 行的 GPT-4 报告 3.63 秒，75 页 GPT-3 5.98 秒，距 900 秒预算两个数量级。

### 3.1 保留在结论里的失败项

| 检查 | 失败样本 | 说明 |
|---|---|---|
| `table_grid_alignment` | **全部 7/7** | 表格候选的网格行与源文件行文本对不上（BERT 11/27、RoBERTa 21/27、中文样本 0/4）。这是**真实缺陷**：本实现只做启发式候选区块，没做单元格级重建，`row/column` 对网格有效、对源文件行号无效。 |
| `reading_order_no_cross_column_jump` | 5/7（roberta 2、attention 9、resnet 12、gpt3 31、gpt4 111） | 跳转**全部集中在表格/公式页**（gpt4 的 111 次里 92 次在 p15–p17，gpt3 的 31 次里 26 次在 p2/p37）。这类页面上同一视觉行本来就横跨两栏（通栏表格行），所以这是**判据的误报上界**，不等于真错序；BERT 0 次、中文样本 0 次与 §12 的既有结论一致。 |
| `contract_coverage` | roberta、blocked 用例 | 契约要求的对象在文档里确实没有（RoBERTa 0 张图；中文样本 0 个公式），按规则报 `blocked` 而不是编一个。 |

---

## 4. 「输入可读但必备项答不出」用例的真实输出片段

`examples/input/blocked-case.json` 问的是「公式与公式编号」，而 `demo/cn-sample.pdf` 没有公式。
命令 `python scripts/assemble.py --case examples/input/blocked-case.json --out result.json`（exit 0）：

```json
{
  "case_id": "blocked-demo-001",
  "status": "partial",
  "parse": {"status": "ok", "pages": 3, "lines": 114, "backend": "pymupdf", "degraded": false},
  "case_status": "blocked",
  "case_status_reason": "有 1 个必填字段答不出来，已逐条写进 missing_information（parse.status=ok，解析本身没问题）。",
  "missing_fields": ["formulas"],
  "missing_information": [
    {"field": "formulas",
     "kind": "object_not_present",
     "detail": "全文未检出数学符号或编号公式；该 PDF 可能不含公式，或公式是图片。（字段路由=equations；契约要求：公式与公式编号列表，逐条含页码；若文档没有公式，必须明确声明缺失并给出判据，不允许编造）"}
  ],
  "answer_evidence": {"checked": 26, "verified": 26, "pass_rate": 1.0},
  "verification": {"checks": 11, "passed": 9, "failed": 2,
                   "fails": ["contract_coverage", "table_grid_alignment"]}
}
```

同一份 PDF、换成 `local-case.json`（问 PDF 里确实有的东西）时是 `parse=ok` + `case_status=complete`。
**这就是两个状态必须分开的证据：同一个「读得进」的输入，结论可以是 complete 也可以是 blocked，取决于契约问的东西在不在。**

---

## 5. 三种布局各自跑通（都 exit 0）

| 布局 | 怎么摆 | 跑什么 | 结果 |
|---|---|---|---|
| 开发树 / 技能包（`scripts/`、`demo/`、`examples/` 同级） | 原样 | `python scripts/assemble.py --case examples/input/local-case.json` | exit 0，`complete`，6/6 字段，checked 26/26 |
| 全新临时目录副本 | 整包 `Copy-Item` 到 `_p4copy\fresh` | `python src/reproduce.py --case examples\input\local-case.json` | exit 0，`complete`，6/6，`sections=14 tables=1 pages=3 checked=26/26 checks=10/11` |
| 同上副本（第二个用例） | 同上 | `python scripts\assemble.py --case examples\input\blocked-case.json` | exit 0，`blocked`，4/4 字段，`missing_formulas` |
| ARM bundle（成员重排到 `outputs/`，并另存一份 `results/`） | `<bundle>\outputs\…`、`<bundle>\results\…` | `python outputs/src/reproduce.py --case examples/input/local-case.json` | exit 0，输出与副本**逐字段同签名** |
| 同上，从 bundle 根跑 `results/` 那份 | | `python results/src/reproduce.py --case results/examples/input/blocked-case.json` | exit 0，`blocked`，同签名 |

另：`--validate` 路径也走了一遍（`run_case.py --payload --validate`，exit 0），新增打印全部就位：

```json
{"case_id": "local-demo-001", "status": "complete", "parse_status": "ok", "case_status": "complete",
 "field_count": 6, "missing_count": 0, "missing_fields": [], "missing_information": [],
 "answer_evidence": {"checked": 26, "verified": 26, "pass_rate": 1.0},
 "verification": {"checks": 11, "passed": 10, "failed": 1, "cross_column_jumps": 0}, "valid": true}
```

**绝对路径扫描**：对 `scripts/*.py`、`src/*.py`、`demo/*.py|*.mjs|*.cmd`、`*.md`、`references/*.md`、
`*.json`、`examples/**/*.json` 扫 `E:\\workspace|C:\\Users|zzu-p1|papers-real|_p4tmp` → **0 命中**。

---

## 6. 自检与包体

```bash
python3 scripts/selfcheck.py     →  SELFCHECK PASS 15/15   (exit 0)
```

新增的三条（离线、确定性、不依赖正式案例）：

1. `读得进但答不出 → parse ok + case blocked`：合成一份 2 行分析 + 契约要求 `formulas`（0 条）→ 断言 `parse=ok`、`case_status=blocked`、`kind=object_not_present`、结构项带 `page`；
2. `逐字引用核验会拒绝编造的答案`：真 quote → verified 1；编造 quote → verified 0 且 `case_status` 降级为 `incomplete`；
3. `七个元字段被放到结果根上`：`run_case.build_result()` 后根上有 7 个键，`missing_fields` 与 `missing_information` 一致，`blocked` 只能报 `partial`。

包体（清 `__pycache__`/`*.pyc` 后实测，含本报告）：**41 个文件 / 727,904 B（约 711 KB）**
（本报告自身每改一次会让总字节浮动十几字节，量级不受影响），
单文件最大 `demo/cn-sample.pdf` 223,518 B，其次 `examples/output.example.json` 63,005 B、
`scripts/audit.py` 51,259 B —— 全部满足 ≤50 文件 / 单文件 ≤500 KB / 总计 ≤2 MB。

---

## 7. 一段诚实话

这一轮只做了一件事：把这个包**缺的那一整族交付字段补齐**，并且让它们由脚本算出来而不是由文字承诺。
具体是新增 `scripts/audit.py`（两个状态、`missing_information` 三分类、加厚 `document_structure`、
逐字回查的 `answer_evidence`、11 项真实执行的 `verification`、`output_contract_resolution`），
把它接进 `assemble.py` 与 `run_case.py`（元字段抬到结果根、平台 `status` 按 `case_status` 派生），
顺手修了两个真实缺陷：`analyze()` 丢章节页码（导致"每项都带页码"落不了地）、
`section_tree` 因 `level 0` 被 `or 1` 吞掉而退化成平铺（21 个根、children 全空）。
同时把自检从 12 项加到 15 项，文档（README/SKILL/闸门/manifest）与实测对齐。

**实测**：7 个样本（3 页合成 + 4 篇真实 arXiv 论文 + 两篇经典双栏）**全部 exit 0**；
4 篇真实论文各跑两遍 `result.json` **逐字节一致**；
答案逐字核验合计 **795/795 = 100%**（含 100 页 GPT-4 的 146/146）；
`parse.status` 与 `case_status` 的分离用真实用例证明了（同一份可读 PDF：一份契约 `complete`，一份契约 `blocked`）；
三种布局（开发树 / 技能包副本 / ARM bundle）**都跑通且输出同签名**；
`RESULTS.md` §14 与 `demo/` 一字未动，既有实测数字（页/行/章节/表格/参考条/桥接行）复跑后**未漂移**。

**没解决的问题（不留着好看，留在这里）**：

1. **表格仍是候选区块，不是单元格级重建。** `table_grid_alignment` 在 7/7 个样本上 fail，
   这是真实的缺陷不是噪声；`row/column` 只对内部网格有效，第三方拿它对不上源文件行号。
   要真修得加渲染 + 视觉重建（或 pdfplumber 的 table 策略再对齐），本轮没做。
2. **跨栏跳转检查在表格/公式页上误报明显**（gpt4 111 次、gpt3 31 次，92%/84% 集中在少数表页）。
   我选择保留原始计数、在报告里说明成因，而不是改判据把它藏掉——改判据会让「0 次」失去意义。
3. **RoBERTa 的 `figures` 是 0**，所以用 `example-case.json` 那份契约跑它就是 `blocked`。
   这是事实（该文图表题注确实少），但如果隐藏案例的契约强依赖 figures，得分会被 `blocked` 拖累。
4. **参考文献条目合并规则对中文无空格编号不友好**（`[2]陈刚…` 不会起新条），
   本地中文样本 6 条能对上是巧合与判据一致，不等于规则普遍正确。
5. **`equations.numbered_count` 在 BERT 上是 0**（该文公式没有 `(n)` 编号或没被识别），
   公式识别对"编号在右侧且含强数学符号"的判据仍偏严。
6. 本轮**没有提交**，所以以上改动对隐藏案例分数的影响**未知**；已知的两个真实得分是 55.33 / 56.00，
   同题榜首 84，本轮至少把 `document_structure` / `answer_evidence` / `verification` /
   `output_contract_resolution` / 两个状态这一整族字段从「完全没有」变成「有实测支撑」。
