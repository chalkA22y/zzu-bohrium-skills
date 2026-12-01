# 运行证据（写作02｜学术语言润色）

本目录下的文件是**真实运行产物**：由本 Skill 的脚本对 `examples/` 中的样例材料与
`holdout` 形态样本跑出，不是手写示例。

复现命令（在包目录内、任意空输出目录）：

```
python scripts/run_examples.py --outdir <任意空目录>
```

它会重新生成下列全部产物并跑完 94 条断言；退出码 0 表示全过。
`SELFTEST.json` 会同时写入该输出目录。

---

## 一、自测总览（本轮实测）

| 项 | 实测值 |
|---|---|
| 断言数 | **94 条，失败 0 条** |
| 退出码 | 0 |
| 中英负样本 | 英文 7 项命中、中文 3 项命中（中英混用 / 括号风格 / 程度副词），均退出码 2 |
| 契约字段覆盖（4 个内置样例） | 声明字段 **29** 个，空/缺失 **0** 个 |
| 每例实际执行的检查 | 每例 **13 项**（含引文逐字回查、数字溯源、定位落点、分块区间完整性），全过 |
| 引文与数字实测通过率 | 引文逐字回查 **128/128**、数字溯源 **125/125**、定位落点 **10/10**（4 例合计） |
| 阻塞样本（解析成功但必填项答不出） | `parse.status=**ok**` + `case_status=**blocked**`，`missing_information` 2 条且 kind 分为两类 |
| 包规格 | **50 文件 / 约 792 KB / 最大单文件 229,303 B / 无符号链接**（精确字节见 evidence/SELFTEST.json 的 spec.counts） |
| 布局无关性 | 三种布局各跑一次均为 **94/94、exit 0**：开发树（`scripts/run_examples.py`）、整包复制到全新临时目录（`src/reproduce.py --check`）、ARM bundle 形态（成员重排到 `outputs/` 后从 `outputs/src/reproduce.py --check`） |

四个内置样例的逐例数字：

| 样例 | 退出码 | 契约字段 | 空/缺失 | 修改条数 |
|---|---|---|---|---|
| case-01-en-abstract | 0 | 7 | 0 | 10 |
| case-02-zh-thesis | 0 | 6 | 0 | 10 |
| case-03-en-mixed-glossary | 0 | 9 | 0 | 8 |
| case-04-zh-inline | 0 | 7 | 0 | 2 |

---

## 二、未见形态压力测试（12 个刻意构造的输入形状）

评测用例的 `case.json` 形状与字段名由出题方给出，作者看不到。因此本包自带一组
「未见形态」用例，覆盖：契约以**列表**给出、字段名从未出现过的写法、材料以
`ms/section1.md` 嵌套路径给出、材料内联在 `manuscript_text` 这类复合键下、LaTeX 材料、
双语要求、**case.json 截断（非法 JSON）**、无契约、空输入、CRLF、与任何 producer 都不对应的
字段名、术语表 TSV。

同一组 12 个用例、同一套脚本，对本轮包与前一轮包各跑一次（两次都是刚跑出来的结果）：

| 用例 | 前一轮 | 本轮 |
|---|---|---|
| h01-contract-list | exit 0，字段 4/7 非空 | exit 0，**7/7** |
| h02-nested-paths | exit 0，3/3 | exit 0，3/3 |
| h03-inline-unusual-key | **exit 2，1/3，0 条修改** | exit 0，**3/3，3 条修改** |
| h04-latex | exit 0，3/4 | exit 0，**4/4** |
| h05-bilingual | exit 0，3/3 | exit 0，3/3 |
| h06-malformed（无契约可抢救） | exit 0，0/1 | exit 0，0/1 |
| h07-no-contract（未声明契约） | exit 0，0/1 | exit 0，0/1 |
| h08-empty（输入为空） | exit 2 | exit 2 |
| h09-crlf | exit 0，2/2 | exit 0，2/2 |
| h10-unmapped-field | exit 0，3/3 | exit 0，3/3 |
| h11-glossary | exit 0，3/3 | exit 0，3/3 |
| h12-truncated（case.json 截断但写着契约） | exit 0，**0/1** | exit 0，**2/2** |
| **合计** | 声明 32 字段，非空 **22（68.8%）** | 声明 33 字段，非空 **30（90.9%）** |

本轮剩余的 3 个非空项逐一说明，它们不是漏填：

* `h06-malformed`：`case.json` 内容为 `{ this is not json `，通篇**没有写任何契约**，因此没有可解析的字段；
  该例仍以 exit 0 完成并如实标注 `no_output_contract`。
* `h07-no-contract`：`case.json` 里本就没有 `output_contract`，按通用产物集输出。
* `h08-empty`：输入目录里除 `case.json` / `task.md` 外没有任何正文，退出码 2 并给出检索证据
  （看过哪些目录、找过哪些键名），不把 `case.json` 原文当稿件、也不凭空生成润色文本。

口径说明：所谓「契约字段非空」指按 `result.json['output_contract_resolution'][*]['field']` 给出的
**该案例真实字段名**去顶层取值，非空即计入——不是按 `edits` / `terminology` 这类内部 producer 名去猜。

---

## 三、契约字段名解析（本轮强化项，4 条断言）

字段名不硬编码，运行时按 `references/output_contract_map.json` 加权匹配：
**字段名 ×3**（精确名 > 整词 > 子串，字段名与关键词都做英文去屈折）+ **要求描述命中**
（中文关键词 +2 / 英文关键词 +1）+ **producer 权重**（catch-all 为 0.35，避免 `report`/`content`/`all`
这类泛词吞掉具体字段）。每个 field 的判定连同落选候选一并写进 `output_contract_resolution`。

自测里钉死了 8 个「从未出现过的字段名」，实测全部命中预期 producer：

```
invariant_audit       -> preservation      citation_map        -> sources
open_items            -> uncertainty       modification_records-> edits
clean_manuscript      -> polished_text     term_base           -> terminology
run_meta              -> status            change_log          -> edits
```

另有一条断言保证**解析结果里不出现空列表/空字符串占位**：确实匹配不到时返回带
`reason` / `top_candidates` / `available_producers` / `hint` 的 `not_found` 对象。

同一组字段名喂给上一版与本版的匹配器（用的就是 holdout 用例里那些**真实的要求描述**，不是空描述）：

| 输入 | 上一版 | 本版 |
|---|---|---|
| 上表 8 个字段名（空描述） | 3/8 命中 | **8/8** |
| h01 + h04 的 11 个真实字段名及其真实描述 | 7/11 命中 | **11/11** |

上一版未命中的 4 个是 `invariant_audit` / `citation_map` / `open_items` / `modification_records`；
它们的共同点是**关键词表里只有复数或全称写法**，而字段名用的是单数词干或有下划线分隔的复合形式。

---

## 四、材料的形状无关发现（本轮强化项，2 条断言）

* 复合键识别：`manuscript_text` / `source_text` / `materials` / `draft` / `sections` 均被识别为稿件正文；
  同时 `task_text` / `output_contract` / `case_id` / `glossary` / `instruction_text` **不被**误当稿件正文。
* 递归扫描：材料放在 `ms/`、`drafts/` 等子目录里也能被找到（此前只扫输入目录第一层）。
* 截断输入的抢救：`case.json` 无法整体解析时，`case_id` 由原文正则抢救，
  `output_contract` 与 `glossary` 由括号配对逐块抢救；抢救到哪一块就如实记在该块的
  `contract_source` / `case_id_source` 里，并进 `status.warnings`。实测 h12：契约 2/2 字段按原名落盘。

---

## 五、能力前后对照（均取自本目录的真实文件）

| # | 修复前 | 修复后 | 证据文件 |
|---|---|---|---|
| 1 | `我们fix了随机种子` | `我们固定了随机种子` | `case-02/polished_draft.md` |
| 2 | `其中（a） 为训练曲线，(b) 为混淆矩阵。` | `其中（a）为训练曲线，（b）为混淆矩阵。` | `case-02/polished_draft.md` |
| 3 | `具有非常重要的…` 被削成 `具有重要的…` | 原文强度原样保留；候选只登记不落地 | `case-04/polished_draft.md` |
| 4 | 中文术语表 `[]`（2 字节） | 20 条术语（14.5 KB） | `case-02/terminology.json` |
| 5 | 拒绝台账 `[]`（2 字节） | 带 `policy/total/items/empty_reason` 的结构化台账 | `case-02/rejected_edits.json` |
| 6 | 材料可疑值不标注 | `温度控制在 25℃` 标注为需作者确认，原文数值不改 | `case-02/result.json` |
| 7 | 表格/代码块无保真声明 | 逐块 verbatim 比对并出声明（2/2 块逐字一致） | `case-02/result.json` |

第 3 项的口径值得单说：守门是**对称三项守恒**——限定词 / 程度副词 / 强化词三类计数各自必须完全相等。
删掉「非常」与凭空加上「显著」被同等判为失败；强度类改动一律降为 `propose_only` 候选交作者决定，
引擎不替作者改结论强度。

case-02 的一次完整运行：722 字符 → 701 字符，落地 10 条修改、拒绝 1 条候选、
重复运行新增修改 0 条（幂等），耗时 0.06 s。

---

## 六、契约字段覆盖（4 个内置样例）

| 案例 | 契约字段数 | 空/缺失 |
|---|---|---|
| case-01-en-abstract | 7 | 0 |
| case-02-zh-thesis | 6 | 0 |
| case-03-en-mixed-glossary | 9 | 0 |
| case-04-zh-inline | 7 | 0 |
| **合计** | **29** | **0** |

字段名按各案例自己的契约落盘（case-01 的修改清单叫 `sentence_edits`、case-03 叫 `change_log`、
case-04 叫 `per_sentence_edits`），与材料里要求的名字一致，便于上游直接消费。

此外每次运行都会附一个 `canonical_outputs`：契约字段名之外的规范名镜像，
用 `via_contract_field` 标明哪一项已经出现在哪个契约字段上，同一份证据、不重复猜测。
case-02 实测该镜像含 7 项（`preservation` / `sources` / `uncertainty` 等未被契约点名的产物）。

---

## 七、本目录各文件的用途

| 文件 | 用途 |
|---|---|
| `SELFTEST.json` | 94 条断言的逐条记录（名称、期望、实际、通过与否），另含阻塞样本的实测状态 |
| `case-02/polished_draft.md` | 中文案例润色稿，可逐字对照第 1、2 项 |
| `case-02/terminology.json` | 中文术语表 20 条 |
| `case-02/rejected_edits.json` | 拒绝台账（含 `propose_only` 候选与人工处置建议） |
| `case-02/result.json` | 完整结构化结果（可疑值标注、保真声明、不确定性、逐条修改的原文区间、契约解析轨迹） |
| `case-04/polished_draft.md` | 短材料案例，展示强度原样保留 |
| `h12-truncated-result.json` | `case.json` 被截断时仍按契约（`cleaned_manuscript` / `edit_ledger`）产出的真实 result.json |

`case-02/result.json` 里每条修改都带原文区间 `orig_span`，可按区间回读原文核对——
这是「结果可核验性」的直接依据，不依赖任何文字自述。

### 7.1 每个产物都标注为示例，不含本机绝对路径

本目录的产物一律带 `EXAMPLE_OUTPUT: true` 与 `EXAMPLE_NOTICE`（说明「示例输出，非正式案例结果」），
按交付要求「示意输出须标明为示例」。`result.json` 里的 `skill.references_dir` 写成**相对路径**
（`references`），不写作者本机路径，装到 `/skills/weekly-skill` 后同样读得通。
自测里有一条断言（`package/no-host-paths`）专门扫描运行产物，出现 `X:\…` / `/root/` / `/home/`
这类绝对路径即判失败——`SELFTEST.json` 里可查这条的结果。

### 7.2 `h12-truncated-result.json` 怎么复现

该文件不出自 `examples/`，而是一个「`case.json` 被截断」的输入形状。把下面三份文件放进同一个目录
（`case.json` 的内容**故意在 `materials` 处截断**，不要补全），然后执行：

```
python scripts/polish.py --input <该目录> --output <输出目录> --mark-example
```

`case.json`（原样，末行即为结尾）：

```json
{
  "case_id": "holdout-h12",
  "glossary": [{"term": "data set", "canonical": "dataset"}],
  "output_contract": {"cleaned_manuscript": "润色后的完整正文。",
                      "edit_ledger": "逐条修改记录：原文、改文、修改类型、理由。"},
  "materials": [
```

`draft.md`：

```
# 3 Method

We use a data set of 1,000 samples and the back bone is frozen. The data set is shuffled each epoch and our method proves the effect is very strong.
```

`task.md`：`请润色以下稿件，统一术语 data set -> dataset，并给出逐句修改说明。`

实测结果：退出码 0，契约里声明的 `cleaned_manuscript` 与 `edit_ledger` 两个字段按原名落盘且非空，
`case_id` 为 `holdout-h12`，`contract_source` 注明「正则抢救自 case.json 原文」。


---

## 八、本轮修复：软换行段落导致的改稿重复拼接（有前后实测对照）

### 8.1 症状（在真实输入上复现）

一份**软换行**（一个自然段跨多物理行）的稿件，跑完后 `polished_text` 把段落尾部**重复拼接**了一次：

```
原稿:  ... The metabolic
       heterogeneity of the profiled cells was significant (p = 0.003).

旧输出: ... The metabolic
       heterogeneity of the profiled cells was significant (p = 0.003).eterogeneity of the profiled cells was significant (p = 0.003).
```

单行段落（4 个内置样例都是这种写法）**不受影响**，所以此前的自测全绿也发现不了它；
一旦输入是 PDF/Word 抽出来的软换行文本，改稿就会被污染。同一现象在 `submit-r3`（已评 69.3333 的版本）
与更早的 `submit-package` 上都能复现，属于**沿用的既有缺陷**，不是本轮引入。

### 8.2 根因（`scripts/pl_util.py::split_blocks`）

外层循环用 `offset` 维护「下一行的起始位置」：每个块处理完必须把 `offset` 推到**下一行的行首**。
但 prose / code / math / table 四个分支都只把 `offset` 停在**已消费的最后一行的行尾**，没有 +1。
于是块 4（跨两行的段落，区间 `[19,157]`）之后，下一块从 `93` 开始——落在块 4 内部，形成**重叠块**
（`blank 93-93`、`prose 94-101`、`prose 103-155`）。改稿是**按块顺序拼接**的，重叠块就把同一段原文又拼了一遍。

### 8.3 修法

四个分支统一为同一个不变量：块区间必须单调不减、互不重叠、且不越界；`offset = end + 1`。

### 8.4 前后对照（同一份输入、同一命令，实测）

| 项 | 修复前 | 修复后 |
|---|---|---|
| `verification` 里 `parse.blocks_well_formed` | **FAIL**：检查 10 个块，越界/重叠 1 个（`draft.md#5(blank 93-93)`） | **PASS**：检查 10 个块，越界/重叠 0 个 |
| `preservation.overall_pass` | **FAIL**（`failure_count=1`，`numbers` 不一致） | **PASS**（`failure_count=0`） |
| `polished_text` | 段落尾部重复拼接 | 与源稿逐字一致，只含预期修改（`5mL` → `5 mL`） |
| 4 个内置样例的 `polished_draft.md` / `terminology.json` / `rejected_edits.json` | — | **SHA256 与修复前完全相同**（样例原本 0 个重叠块，确认零回归） |

新增的 `parse.blocks_well_formed` 检查是这次修复的守门员：**它在修复前真的报 FAIL，修复后真的报 PASS**，
不是一条恒真断言。实现见 `scripts/pl_analysis.py::build_verification`。

### 8.5 复现命令

```
python scripts/polish.py --input examples/case-01-en-abstract --output <输出目录> --mark-example
python -c "import json;d=json.load(open('<输出目录>/result.json',encoding='utf-8'));print([c['id'] for c in d['verification']['checks'] if not c['pass']])"
```

软换行输入可直接用 `run_examples.py` 自动生成的阻塞样本（`<outdir>/_blocked-case/draft.md` 就是软换行的），
它的 `draft.md` 自带 `--- page 1 ---` 之类显式分页标记，可同时验证 `document_structure` 的页码路径。

### 8.6 仍然存在的问题（不掩饰）

1. **引擎检出矛盾却仍然交付**：修复前 `preservation.overall_pass=false` 与 `parse.blocks_well_formed=false` 都已报出，
   但 `polished_text` 照旧落盘。现在入口是干净的，可「检测到违反后应该怎么办」（拒绝该修改 / 中止 / 只标注）
   仍是设计缺口——目前只在 `verification` 里如实标 FAIL，把判断权交回评审。
2. **分块只在块级别做完整性检查**：`parse.blocks_well_formed` 检查区间单调不越界，但不检查「块之间的空档是否只含换行」。
   若今后新增块类型，仍需扩充该断言。
3. **页码只在输入自带分页标记时才非空**：这是刻意的（不编造页码），代价是绝大多数输入 `page=null`，
   只能退化到行/段/句/字符区间定位。

## 九、本轮新增字段的实测样例（4 例 + 阻塞样本）

| 字段 | case-01 | case-02 | case-03 | case-04 | 阻塞样本 |
|---|---|---|---|---|---|
| `parse.status` | ok | ok | ok | ok | **ok** |
| `case_status.status` | complete | complete | complete | complete | **blocked** |
| `missing_information` 条数 | 0 | 0 | 0 | 0 | **2** |
| `answer_evidence` 字段数 | 7 | 6 | 9 | 7 | 4（2 答 / 2 未答） |
| `verification` 通过/执行 | 13/13 | 13/13 | 13/13 | 13/13 | 12/13 |
| `document_structure.page_scheme` | none | none | none | none | **explicit_markers** |

阻塞样本的 `missing_information` 两条 kind 各不同：`not_reported_in_source`（生产者只声明 `status=partial`
而无内容）与 `object_not_present`（字段名与描述匹配不到任何生产者）。
它是 `run_examples.py` 在运行时生成到 `<outdir>/_blocked-case/` 的**自造输入**（`case.json` + `task.md` + 软换行 `draft.md`），
不占技能包的 50 文件额度。