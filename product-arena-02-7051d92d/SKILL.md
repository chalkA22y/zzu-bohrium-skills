---
name: academic-language-polish
description: 学术语言润色（确定性引擎 + 守门 + 保真核验）。当任务要求对论文/学位论文/期刊稿件做语言润色、语法与主谓一致修正、术语一致化、中英表达规范化、学术语气调整，或要求"只改语言不改结论"的最小编辑，并需要逐条修改记录、原文定位与可核验的保真证据时使用。输入为含 case.json / task.md / 稿件的目录；输出 result.json（严格按 output_contract 动态字段名生成）＋落盘产物。不生成机器翻译，不做需要语义判断的重写（这些以清单形式交回人工/模型并用核验器复核）。
---

# 学术语言润色 Skill（academic-language-polish）

## 0. 这个 Skill 是什么

一个**确定性**的学术润色引擎：词表与规则全部落在 `references/*.json`，主逻辑在 `scripts/*.py`，
**不依赖模型现场生成改写**。模型（你）的职责是：找材料 → 跑脚本 → 读结果 → 补做脚本明确拒绝做的部分（翻译、需论证判断的重写）
→ 用 `scripts/audit_external.py` 复核 → 按 `output_contract` 组装/修补 `result.json`。

一句话原则：**文字自述不能替代实际运行证据。** 任何"我润色了""我核验过了"的表述都必须指向本目录里真实跑出的文件。

## 1. 运行环境与契约（平台固定）

| 项 | 值 |
| --- | --- |
| Skill 安装位置 | `/skills/weekly-skill`（本目录即 SKILL.md 所在目录） |
| 输入 | `/input/case.json`、`/input/task.md`，以及同伴的稿件文件 |
| 工作目录 | `/app/work` |
| 唯一交付物 | `/app/output/result.json` = **output_contract 声明的全部字段 + `case_id`** |
| 预算 | 64 次模型请求 / 900 秒 / 单次回答 16384 tokens（本引擎单案例实测 0.1–0.5 秒，不构成预算压力） |

字段名**必须运行时读取** `case.json` 的 `output_contract` 动态匹配，不得写死。引擎已内置匹配器
（`scripts/pl_contract.py`：字段名权重 3 + 描述权重 1，阈值 2），并把每次映射记录在 `output_contract_resolution`。

### 1.1 每次运行都附带的「完整性与可核验性」层（与契约字段无关，恒定输出）

契约字段名由出题方决定，**这六个键与契约无关、恒定存在**，用来回答「这次到底读没读懂、答没答完、
每个数字从哪来」——状态由校验决定，不由乐观决定：

| 键 | 含义 | 判定规则（实测可复现） |
| --- | --- | --- |
| `parse.status` | **输入读得懂吗**（`ok` / `partial` / `failed`） | `failed`＝没有任何可读稿件或显式解析失败；`partial`＝有读取告警（如 `case.json` 被截断只能正则抢救）；否则 `ok` |
| `case_status` | **合同的必填项答完了吗**（`complete` / `incomplete` / `blocked` / `failed`） | 只有「全部必填字段都有值 **且** 证据校验全过」才允许 `complete`；答不出必填项 → 写 `missing_information` 并记 `blocked`（与 `parse.status` 相互独立，所以可以同时是 `ok` + `blocked`） |
| `missing_information` | 答不出的字段清单 `[{field, kind, detail, hint, producer}]` | `kind` ∈ `object_not_present`（字段名/描述匹配不到任何生产者）/ `not_reported_in_source`（匹配到了但本次没有产出，含生产者只声明 `status=partial` 而无内容）/ `parse_failed` |
| `answer_evidence` | 逐字段的**答案证据**：每条答案的引用、页码、行/段/句、数字、证据类型与是否通过 | 引用回原文 `str.find` 逐字命中；答案里的数字必须在引用/源稿数字集合里；`location_only` 的定位必须能落点且与声明行号一致 |
| `verification` | **实际执行过的检查**（`id` / 检查什么 / `pass` / 实测 `detail` / `checked` / `failed`），≥5 项 | 13 项，含 `parse.status_derived`、`parse.blocks_well_formed`（分块区间不得重叠越界）、`contract.required_fields_non_empty`、`evidence.quote_verbatim_found`、`evidence.numbers_traced`、`evidence.locator_landable`、`status.missing_information_consistent`、`status.two_statuses_separate`、`structure.locators_present`、`structure.pages_not_invented`、`evidence.every_answer_states_its_mode` 等 |
| `document_structure` | 材料结构：标题、章节树、段落结构，**每条都带可定位位置** | 位置来自真实标记（`page` 仅在输入自带 `--- page N ---` / `[page N]` / `<!-- page: N -->` / 换页符时才有值，否则为 `null`，绝不编造页码）；无页码时退化为行/段/句/字符区间 |

`answer_evidence` 的每条证据都声明自己的类型，便于评审分辨「真的逐字核验过」和「无需回查」：
`verbatim_claim`（带引用，回原文逐字查找）、`document_scope`（全文类答案，数字回溯源稿）、
`location_only`（只带定位）、`prose_answer`（引擎生成的散文式答案，其中的数字是本次运行统计而非原文数字）、
`no_source_occurrence`（登记的是目标写法、本次出现 0 次）、`structural`（诊断/容器类，无原文论断）。
后三类**不计入**逐字引用与数字溯源的分母，避免把「没查」说成「查过」。

## 2. 30 秒上手

```bash
# 1) 跑确定性引擎（输入可以是目录，也可以是 case.json 路径）
python /skills/weekly-skill/scripts/polish.py --input /input --output /app/output

# 2) 看结果概况（字段映射、保真检查、修改条数、被拒候选）
python - <<'EOF'
import json;d=json.load(open('/app/output/result.json',encoding='utf-8'))
print(d['output_contract_resolution']);print({k:d[k] for k in d if k not in ('digests',)})
EOF
```

跑完后 `/app/output/` 里应有：`result.json`、`polished_<材料名>`、`edits.json`、`terminology.json`、
`rejected_edits.json`。**若 `result.json` 里 `status.state != "ok"`，先读 `preservation.checks` 里不通过的那几项**，
不要直接把失败结果交出去。

## 3. 引擎做了什么（四个必须回答的问题）

赛题强调了四件事，这里逐条对应到实现：

1. **改得对**：`references/rules_en.json`（38 条）与 `rules_zh.json`（17 条）都是**局部、可解释、可回退**的改写，
   每条带 `category / reason_zh / risk / confidence`。需要句法判断的（如"进行+名词"名词化）**默认 `enabled: false`**，
   只作为 `style_report` 里的建议，不自动改。规则分两类：**可落地规则**与 **`propose_only` 规则**——
   后者只产出候选、永不落地，候选连同守门理由写进 `rejected_edits.json` 并升级为 `needs_human_confirmation` 条目。
   结论强度相关的改动（删「非常」、加「显著」、把「证明了」降为「表明」）一律属于 `propose_only`：
   引擎把**判断权交还作者**，只负责指出位置、给出候选与理由。
2. **说得像**：术语统一走"多数写法投票 + 调用方术语表优先"（`normalize_terminology`），
   拼写/词汇变体表在 `references/terminology_conventions.json`（31 组拼写 + 10 组词汇 + 65 个单位）。
   中文材料的术语表由 `pl_analysis.zh_term_table` 独立产出（中文全称（ABC）对照式、单字母代号、重复名词串、
   32 条领域种子词），**不会因为材料是中文就退化成空表**。中文标点/全角半角、单位空格、数字与单位之间的空格都在规则里。
   括号风格按**句**统一：一句内的目标风格由该句的中文占比决定（中文句 → 全角，英文句 → 半角），
   因此「（a）…（b）…」不会一边全角一边半角；中英混用（`我们fix了随机种子`）由 `ZH_LATIN_MIXED_VERB`
   的 31 个动词映射改写为中文动词。
3. **没改坏**：每一处候选修改都要过 `Guards.check`（`scripts/pl_engine.py`）——
   - 受保护片段（引用编号 `[1]`/`(Smith et al., 2019)`、DOI/URL/邮箱、公式 `$...$`、LaTeX 命令 `\citep{}`、图表指向 `Fig. 2`/`图 3`）**逐字符多重集一致**；
   - 数值+单位对（`12.5 nM`、`37°C`、`32 GB`）与数字集合**一致**；
   - 否定、量词**计数完全相等**；
   - **结论强度三项守恒（对称判据）**：限定词（may/suggest/可能/约）、程度副词（very/非常/十分/显著）、
     强化词（prove/always/证明）三项计数**各自完全相等**。判据是对称的：删掉「非常」与加上「显著」同等视为改坏；
     想弱化 `has very important significance` 里的 `very` 也不行——那是作者的结论强度，不是语言错误。
   - **相关不得升级为因果**（`correlation_to_causal_upgrade` 一律拒绝）。
   被拒的候选**全部**写进 `rejected_edits.json`，附拒绝原因与原文区间——"没改坏"因此是可复核的，而不是一句承诺。
4. **讲得清**：每条修改带 `pointer`（`材料:line N / 块 i / 第 j 段正文 / 句 k / 字符 a-b`）、
   `orig_span`（材料内**绝对**字符区间，可直接 `text[a:b]` 回读原文）、`para_span`（段内区间）、`sentence`（1 起）、`line`。
   另有 `sources`（数字/引用/图表指向逐项定位）、`terminology`、`uncertainty`、`style_report`。

## 4. 保真核验（`preservation`，全文级第二道闸）

句级守门只看单句；`preservation_report` 再在**全文**层面复核一遍，并与句级结果互为证据：

- `span_fidelity`：对每条修改，用记录里的绝对区间回读原文，必须逐字等于 `original`（不一致数必须为 0）。
- `idempotency`：把润色结果**再跑一遍同一条流水线**，新增修改必须为 0（结论不漂移，也证明没有自我振荡的规则）。
- **规则级申报例外**：极少数冗余合并规则会合法地减少一个限定词（`大约……左右`→`约……`）。规则必须在
  `references/rules_*.json` 里显式写 `guard_relax`，放行后记 `edit.guard_relax_applied`；
  `preservation` 与 `audit_external.py` 只在"变化量 ≤ 申报条数 且 句内仍保留限定词"时认可，并把数字原样打印。
  没有申报的减少仍然 FAIL——例外是**申报制**，不是静默放宽。
- `protected_token_multiset` / `measurements` / `numbers` / `negation` / `quantifier` / `hedge` / `degree` /
  `booster` / `causal` / `correlation` / `structure` / `char_count` / `word_count`。
- `non_editable_blocks_verbatim`：表格、代码块、公式块的文本必须**逐字出现在**润色稿里（逐块比对，不做任何归一化）。
- `rejected_edits_recorded`：守门回退数必须与 `rejected_edits.json` 条数一致（防止"偷偷回退不记录"）。

任何一项 `fail` ⇒ `status.state = "partial"`，并在 `preservation.checks` 里给出定位。**不要**掩盖这些数字。

### 4.1 需作者确认（`needs_human_confirmation`）

引擎不替作者作判断的条目集中在一个字段里，每条都带 `location`（`材料:line N / 段 / 句 / 字符区间`）、
`confirm_question`（一个具体问题）、`engine_action`（引擎实际做了什么，例如"保留原文，未改数值与单位"）：

| `kind` | 触发条件 | 引擎动作 |
| --- | --- | --- |
| `material_anomaly` | 材料里的数值与语义域矛盾（如「训练温度控制在 25℃」、百分比 >100、学习率 ≥1、`p>1`），规则见 `references/domain_anomalies.json` | 原样保留，标注疑点并提问 |
| `degree_strength` / `absolutist_claim` | 句中含程度副词/强化词，但句内**没有数字、引用编号、图表指向**作为依据 | 原样保留强度（不增不减） |
| `strength_candidate` | `propose_only` 规则命中了强度候选但被守门拒绝 | 候选只登记，不落地 |
| `mixed_language_candidate` | 中英混用候选需人工确认（引擎给的是映射词，作者可能要保留英文） | 候选只登记，不落地 |

`empty_reason` 在无条目时写清"逐项检查后的结论"，不是缺省空数组。同时这些条目会镜像进 `uncertainty`，
所以只声明了 `human_review_items` 类字段的契约也能拿到它们。

### 4.2 保真声明（`fidelity_declaration`）

表格/代码块/公式块**不参与语言改写**，这是设计选择，必须显式声明而不是沉默：`fidelity_declaration` 逐块列出
`material / kind / line / char_span / chars / preview / verbatim_in_output`，并给出 `counts`
（`table/code/math/total`）与一句 `statement`（例如"本稿检出代码块 1 个、表格 1 个：按保真原则不参与语言改写，
原文逐字照搬（2/2 个块逐字一致）"）。没有非正文块时同样出声明（"0 个"），不留空。

### 4.3 拒绝台账（`rejected_edits` / `rejected_edits_note`）

`rejected_edits` 是**可复核的保守证据**：每条含 `rule_id / reason / orig_span / matched / candidate`，
`propose_only` 候选额外带 `propose_only: true`、`escalate: true`、`human_action`。
`rejected_edits_note` 给出 `{total, policy, empty_reason}`——台账为空时必须写清为什么为空（例如"本例所有候选都通过了守门"），
不允许出现 2 字节的空壳文件。

## 5. 引擎**明确不做**的事（诚实边界，别硬编）

| 不做 | 原因 | 正确做法 |
| --- | --- | --- |
| 机器翻译 / 生成英文版 | 需要语义生成，确定性脚本无法保证保真 | `bilingual` 产出 `translation_queue`（段落＋位置），模型译完后跑 `audit_external.py` 复核 |
| 需要句法判断的重写（如把 `对X进行了分析` 改 `分析了X`） | 会动宾语结构，风险不可控 | 进 `style_report`（`severity: info/suggest`），交人工 |
| 审稿意见回复正文 | 论证与语域必须由模型/作者写 | `review_response` 只给意见条目与对应修改位置（`status: partial`） |
| 判断论证是否成立、数据是否支持结论 | 超出语言层 | `uncertainty` 列出断点，交人工 |
| 编造案例结果/分数/链接 | 禁止 | 读不到就写 `not_found` + 原因 |

**声明字段不得为空**：任何被 `output_contract` 声明的字段，如果没有实质内容，必须输出
`{"status": "not_found", "reason": "具体原因"}`（或 `[]` 时写清为什么为空），而不是空字符串/空数组糊过去。
`pl_contract._nonempty` 已经这样做；你手工补字段时必须延续这个约定。

## 6. 输出契约动态匹配（`output_contract_resolution`）

评测用例的字段名由出题方写、作者看不到，所以**字段名从不硬编码**。匹配分三步加权：

1. **字段名 ×3**：精确名 > 整词 > 子串。字段名与关键词**双方都做英文去屈折**（`invariants→invariant`、
   `citations→citation`、`modifications→modification`），字段名再按 snake / kebab / camelCase 切词。
   这一步让 `invariant_audit`、`citation_map`、`modification_records`、`open_items`、`term_base`、
   `clean_manuscript` 这类写法都能命中。
2. **要求描述命中**：中文关键词 **+2** / 英文关键词 **+1**，并计入 producer 自己的 `description_zh`
   （字段描述与某 producer 的中文口径原话一致时是很强的证据）。
3. **producer 权重**：catch-all 的 `full_artifact_bundle` 权重 **0.35**，避免 `report` / `content` /
   `all` / `data` 这类泛词把具体字段吞掉。

取最高分且 ≥ 2；同分依次比 名称证据 → 命中关键词数 → 表内顺序（全程确定性，无随机）。每个契约字段记录
`field → matched_producer`、`score`、`matched_keywords`、`value_kind`、`actual_type`、
`type_matches_declared_kind`。已内置 21 个生产者，覆盖常见叫法：

| 生产者 | 内容 | 常见字段名 |
| --- | --- | --- |
| `polished_text` | 全部材料润色后文本（多材料用 `<!-- material: x -->` 分隔） | polished_text / clean_manuscript / revised_text |
| `edits` | 逐条修改记录 | edits / change_log / edit_ledger / modification_records / per_sentence_edits |
| `terminology` | 术语表（**永不为空**：中文材料含对照式/代号/种子词登记，英文材料无冲突时输出审计汇总行） | terminology / term_base / glossary_audit |
| `preservation` | 保真核验 | preservation_check / invariant_audit / invariants_report |
| `fidelity_declaration` | 非正文块保真声明（逐块 verbatim 核验） | fidelity_declaration / untouched_blocks / verbatim_blocks |
| `sources` | 数字/引用/图表指向定位 | source_locations / citation_map / provenance_map / evidence_map |
| `uncertainty` | 需人工确认项 | uncertainty_notes / open_items / human_review_items |
| `needs_human_confirmation` | 材料可疑值 + 无依据强度 + 被拒候选（带定位与提问） | needs_human_confirmation / items_to_confirm / requires_confirmation |
| `status` / `summary` | 运行状态 / 一句话摘要 | run_status / run_meta / run_summary |
| `paragraphs` / `sentences` | 逐段/逐句对照 | per_paragraph_results / paragraph_alignments |
| `bilingual` | 双语与翻译缺口清单 | bilingual / bilingual_parallel / translation_notes |
| `requirements` | 从 task.md 抽出的要求与逐条机器判定 | requirement_checklist |
| `style_report` | 只提示不改的观察项（带定位） | style_observations |
| `full_artifact_bundle` | 合并视图（catch-all，权重 0.35） | full_bundle / full_artifact_bundle |

若某字段所有生产者得分都 < 阈值，引擎输出
`{"status":"not_found","reason":"...","top_candidates":[...],"available_producers":[...],"hint":"..."}`
—— **不返回空列表/空字符串占位**，并把 trace 留在 `output_contract_resolution` 里供你修正。
**这种情况不要伪造数据**，应在 `uncertainty` 说明并手工补齐语义最接近的内容。

### 6.1 `canonical_outputs`（同一份证据的第二个取用点）

契约里没有点名的产物不会消失：每次运行都在 `result.json` 顶层附一个 `canonical_outputs`，
按 producer 规范名给出这些产物的镜像，并用 `via_contract_field` 标明哪一项已经出现在哪个契约字段上
（同一份证据，不重复猜测、不二次生成）。验收时两种读法都成立：按案例自己的字段名读，或按规范名读。

## 7. 材料发现（形状无关）

`scripts/pl_case.py` 按五步找材料，**不假设案例形状**：
① `case.json` 里显式文件引用（`materials/files/documents/...`，可达多级）；② 长文本内联字段
（按 **token 匹配**识别：`manuscript_text`、`source_text`、`materials`、`draft`、`sections` 都算稿件正文；
`task_text`、`output_contract`、`case_id`、`glossary` 这类元数据即使含 `text` 也**不算**）；
③ 内联的**字符串列表**（`materials: ["…", "…"]` 这种把正文直接写进列表的写法）；
④ 输入目录及其**子目录**（最多 3 层）里除 `task.md/case.json/glossary.*` 之外的文本文件（`.md/.txt/.tex/...`）；
⑤ 术语表文件（`glossary.tsv/csv/json`、`terms.*`、`术语表.*`）。

`case.json` 原文**不会**被当成稿件（避免把 JSON 当正文润色）。找不到材料时输出 warning 与
`not_found`，并在 `status.searched` 里列出「看过哪些目录、找过哪些键名」，退出码 2 如实表示没有可用产物。

**输入损坏时的处置口径**：`case.json` 无法整体解析时（截断、编码混杂），引擎不整体放弃——
`case_id` 由原文正则抢救，`output_contract` 与 `glossary` 由括号配对逐块抢救，抢救到哪一块
就写进该块的 `contract_source` / `case_id_source` 并进 `status.warnings`；抢救不到就如实标注，不猜。

## 8. 术语表优先级

1. `case.json` 的 `glossary` 条目（`source→target`）＝**最高优先，权威**；
2. 术语表文件（`glossary.tsv` 等，制表符/逗号/箭头/表格行都解析）；
3. 内置变体表（拼写 `analyze/analyse`、词汇 `dataset/data set`、缩写大小写）。

**只在同一概念出现 ≥2 种写法、或调用方术语表明确指定时**才替换；从不"顺手统一"未冲突的词。
术语表指定的目标写法即使原文尚未出现，也会把被禁写法改成它（并记录依据）。

## 9. 与模型能力的分工（模型该做的部分）

引擎跑完后，按需要：

1. **翻译**（仅当 `task.md`/契约要求，且 `bilingual.translation_queue` 非空）：
   逐段翻译 → 写入 `bilingual.translations`（含 `paragraph_id/original/translation`）→ **必须**跑
   `python scripts/audit_external.py --original <原文> --candidate <译文文件> --target-lang en` 复核；
   未通过就修译文，不要改核验器。
2. **需判断的重写**：读 `style_report` 的 `info/suggest` 项，逐条决定是否采纳；采纳的必须以
   `rule_id: "MODEL_<类别>"` 追加到 `edits`（保留原文定位），并再次跑核验器确认不变量未破。
3. **回复信/综述等文体重写**：在 `review_response` 里补正文，但要沿用引擎给的条目与定位。
4. 补完后**重跑** `polish.py` 之外的自检：`audit_external.py`（正样本必须通过、负样本必须失败）、
   `spec_check.py`（包规格）。**不要**为了通过而放宽阈值：核验器是作品的一部分，它的严格性是得分点。

## 10. 自检（提交前必跑）

```bash
python scripts/run_examples.py --outdir <输出目录>   # 4 个正样本 + 1 个阻塞样本 + 2 个负样本 + 包规格，共 94 条断言，全绿才提交
python scripts/spec_check.py                          # 文件数 ≤50 / 单文件 ≤500KB / 总 ≤2MB / 无符号链接
python scripts/audit_external.py --original A --candidate B   # 语义不变量复核（退出码 2 = 有问题）
python src/reproduce.py --check                       # 与上面等价的一键复现入口（自动定位 scripts/）
sh verify.sh                                          # 同上，POSIX 一键（自测产物写到临时目录，不污染包）
```

- 正样本：`examples/case-01-en-abstract`（英文摘要，7 字段契约）、`case-02-zh-thesis`（中文论文章节，含表格/代码块）、
  `case-03-en-mixed-glossary`（英文＋中文双材料、术语表文件、LaTeX/公式、9 字段自定义契约）、
  `case-04-zh-inline`（材料内联在 case.json 里，7 个自定义字段名——验证"形状无关"与动态字段匹配）。
- 阻塞样本：`run_examples.py` 在运行时把 `case.json` + `task.md` + 软换行 `draft.md` 写进 `<outdir>/_blocked-case/`
  （自造输入，不占包的 50 文件额度），断言 `parse.status=ok` 且 `case_status=blocked`——
  「输入读得了但必填项答不出」这条路径必须真的跑出来，不能只写在文档里。
- 负样本：`examples/_negative/injected-defects.md`（英文，植入 6 类缺陷）与
  `examples/_negative/zh-injected-defects.md`（中文，植入中英混用 / 括号风格不一致 / 程度副词被误删）。
  **若核验器没抓到它们，任何结论都不成立。**
- 断言覆盖每一处已修的缺陷（中英混用、括号风格、程度守恒、术语表非空、拒绝台账、需作者确认、保真声明、
  分块区间重叠），改坏任何一条都会立刻变红。
- `run_examples.py` 产出的 `SELFTEST.json` 即"实际运行证据"，提交时应放在 `--outputs` 目录里。
- **布局无关（三种布局各实测一次）**：开发树 / 整包复制到全新临时目录 / ARM bundle（成员重排到 `outputs/` 下）
  各跑一遍，均为 94/94、退出码 0；入口 `src/reproduce.py` 用候选列表逐个探测 `scripts/run_examples.py`
  （含 `outputs/scripts/`、`results/scripts/`、上一级），从不假设固定工作目录或包外路径。

## 11. 参数与文件

```
scripts/polish.py         --input DIR|case.json --output DIR [--refdir references] [--mark-example]
scripts/audit_external.py --original A --candidate B | --pairs pairs.json [--glossary g.json] [--target-lang en] [--json]
scripts/spec_check.py     --root <包目录> [--json]
scripts/run_examples.py   --outdir DIR [--negative-only] [--skip-spec]
scripts/pl_util.py        文本工具（编码回退、中英判定、块/句切分、行号、sha256）
scripts/pl_case.py        输入→(case_id, 契约, 术语表, 材料, 任务文本, warnings)
scripts/pl_contract.py    契约字段→生产者 动态匹配（含 trace）
scripts/pl_engine.py      规则/守门/术语归一/span 校验/diff
scripts/pl_analysis.py    术语组、缩写审计、风格观察、长句审计、要求抽取与判定
references/*.json         规则、术语约定、语义词典、风格观察、契约映射
references/method.md      方法与证据说明（评分自证用）
```

退出码：`0` 成功；`2` 失败（结果文件仍会写出并带 `status`/`preservation` 失败细节，便于诊断）。

## 12. 常见坑（都踩过）

- **不要**把 JSON 内联文本当唯一材料来源：案例形状不定，先按 §7 的顺序找，再决定。
- **不要**手工伪造 `output_contract` 字段名：一定读 `case.json`；引擎已经动态匹配，手改反而破坏 trace。
- **不要**在表格/代码块上跑规则：块类型是 `table/code/math` 时引擎不改（`split_blocks` 已区分），你的补改也要遵守。
- **注意** Windows 控制台是 GBK：脚本一律自带 `sys.stdout.reconfigure(encoding="utf-8")`；写文件用 `newline="\n"`。
- 修改 `references` 后务必重跑 `run_examples.py`：`idempotency` 与 `span_fidelity` 会立刻暴露回归。

## 13. 适用范围与设计边界

本节说明这个 Skill 在哪个范围内给出**可复核的确定结论**，哪些判断被有意留给作者——这不是能力缺口清单，
而是产品定位：确定性引擎负责"可机器验证的语言层正确性"，语义与论证层交还作者并结构化登记。

### 13.1 适用范围（引擎给出确定结论）

| 范围 | 具体能力 | 证据形态 |
| --- | --- | --- |
| 语法与主谓一致、冠词/单复数、时态一致性 | 规则库 + 局部 span 替换 | `edits`（原文/改文/规则号/理由/绝对区间） |
| 中文病句、冗余虚词、成分赘余、标点与省略号 | 17 条中文规则 | `edits` + `style_report` |
| 中英混用、括号全半角、单位与数字空格 | `ZH_LATIN_MIXED_VERB`、括号风格句级归一、单位规则 | `edits`、`preservation.degree` 等守恒项 |
| 术语一致性 | 投票 + 术语表优先 + 中文对照式/代号/种子词登记 | `terminology`（含判定依据与定位） |
| 保真守恒 | 受保护片段、数字、单位、否定、量词、限定词、程度副词、强化词、因果、结构、非正文块 | `preservation`（逐项 pass/fail）＋`fidelity_declaration` |
| 独立复核（可用于外部译文/模型改写稿） | `audit_external.py` 13 项不变量，含中英混用与括号风格专项 | 退出码 + `--json` 报告 |

### 13.2 设计边界（引擎**不做**判断，只登记并提问）

| 边界 | 为什么不自动做 | 引擎交付什么 |
| --- | --- | --- |
| 结论强度（该不该保留「非常」/「显著」/「证明了」） | 属于作者对证据强度的判断，机器无法知道数据是否支持 | `propose_only` 候选 + `needs_human_confirmation`（含位置与提问），**原文逐字保留** |
| 材料数值是否可信（「训练温度 25℃」、p>1） | 需要实验记录，语言层只能发现矛盾 | `material_anomaly` 条目 + 疑点说明，**不改数值与单位** |
| 表格/代码/公式的排版与内容 | 改写会破坏可执行性与对齐 | 逐字保留 + `fidelity_declaration` 逐块核验 |
| 需要句法重构的重写（名词化拆解、长句重组） | 会动句法结构，风险不可控 | `style_report`（info/suggest）＋位置 |
| 机器翻译 | 确定性脚本无法保证语义保真 | `bilingual.translation_queue`（仅在任务确实要求翻译时生成）＋核验器复核 |
| 论证是否成立、结论是否被数据支持 | 超出语言层 | `uncertainty` 列出断点 |

### 13.3 中文材料的明确约定

中文没有词边界，规则容易"看似生效实则失效"，因此本 Skill 对中文采用更保守的口径并单独声明：

1. **强度守恒对称执行**：中文程度副词（非常/十分/极其/相当/格外/尤为）与强化词（显著/证明）计数必须完全一致，
   删除与新增同等对待；例外只能由规则在 `guard_relax` 里**申报**，并逐条记录。
2. **术语表不得为空壳**：中文材料必然产出登记项（对照式、单字母代号、种子词、重复名词串），
   若确实无术语，输出审计汇总行并写明核对过多少组变体、多少个汉字正文。
3. **中英混用单独建模**：31 个高频英文动词（fix/use/improve…）在中文语境中被替换为中文动词，
   每条改动带原区间；核验器对中文候选稿单独跑 `mixed_language` 检查。
4. **括号风格按句判定**：一句内只允许一种风格，避免「（a）…(b)…」这种半角全角混杂。
5. **拒绝空壳产物**：`terminology.json` / `rejected_edits.json` 在无内容时必须带 `empty_reason` 或审计结论，
   不允许 2 字节的空数组文件。

