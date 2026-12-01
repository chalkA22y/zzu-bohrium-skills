# 方法与证据（Method & Evidence）

本文件回答两个问题：**这套逻辑凭什么可信**，以及**别人怎么复核它**。所有数字都可用仓库内脚本重跑复现。

## 1. 架构：确定性内核 + 模型补位

```
/input/case.json + task.md + 稿件
        │
        ├─ pl_case.py        形状无关地找出：case_id / output_contract / glossary / 材料 / 任务文本
        ├─ pl_analysis.py    术语组、缩写审计、风格观察、长句审计、任务要求抽取
        ├─ pl_engine.py      规则 apply_rules（span 本地编辑） + Guards 守门 + 术语归一 + span 校验
        ├─ polish.py         串联、写 result.json 与落盘产物、preservation、uncertainty、metrics
        └─ pl_contract.py    output_contract 动态字段匹配（名称权重 3 + 描述权重 1，阈值 2）
        │
/app/output/result.json（契约字段 + case_id）＋ polished_*/edits.json/terminology.json/rejected_edits.json
```

设计取向：**能被推理检验的部分交给脚本，需要判断力的部分交给模型**。脚本负责"不越界"（守门 + 保真核验），
模型负责"更聪明"（翻译、重写、论证判断），两者用 `audit_external.py` 连接。

## 2. 编辑模型：span 本地编辑

一处修改 = 原稿绝对区间 `[a,b)` 上的替换。引擎不做全文重写（不"重新生成一段话"），原因：
重写难以证明保真，也难以给出可核验的定位。因此：

- 每条 `edit` 记录 `original/revised/orig_span(绝对)/para_span(段内)/sentence/line/pointer`；
- 多规则在同一段落依次应用时，维护**绝对一致**的坐标映射（`wmap`），先右后左替换，互不干扰；
- 句首删除（如 `It is important to note that `）把后续首字母大写**并入同一次编辑**，
  避免"删一个词"和"改一个字母"两次编辑互相重叠——这是实测踩过的坑（重叠守门会误杀真正的删除）。

## 3. 守门（Guards）：方向性语义守恒

对每处候选修改，在**句子**层面比较修改前后的多个计数：

| 指标 | 规则 | 理由 |
| --- | --- | --- |
| 受保护片段多重集 | 必须相等 | 引用/公式/DOI/图表指向是事实锚点 |
| 数值+单位对、数字集合 | 必须相等 | 数值是科研材料的生命线 |
| 否定、量词 | 必须相等 | 改否定或量词＝改结论 |
| 限定词（hedge） | 必须相等 | 削弱谨慎与加强谨慎都不该由润色代劳 |
| 程度副词（degree） | 必须相等 | 删「非常」与加「显著」同等视为篡改结论强度 |
| 强化词（booster） | 必须相等 | 既不得把倾向写成规律，也不得把作者的强断言改软 |
| 因果/相关 | 因果不得增加，相关不得减少 | 相关→因果是科研写作最危险的越界 |

三项强度指标采用**对称判据**：任何方向的增删都判失败。理由是"结论强度"属于作者的判断，
润色工具既没有实验记录也没有论证上下文；想弱化 `very important` 或强化 `significant` 都必须走
`propose_only` 规则产出候选，再由 `needs_human_confirmation` 交给作者决定。

不满足 ⇒ 候选**回退**，写入 `rejected_edits.json`，带 `reason` 与 `detail{before,after}`。

**唯一允许的例外是"规则级申报"**：少数冗余合并规则会合法地减少一个限定词（`大约……左右`→`约……`，句内仍保留限定词）。
这类规则必须在 `references/rules_*.json` 里显式声明 `guard_relax`，守门只对申报的类别放行，
放行后把 `guard_relax_applied` 记到该条 edit 上；`preservation` 与 `audit_external.py` 只在
"计数变化量 ≤ 申报条数 且 句内仍保留限定词"时认可它，并把这个数字原样打印出来。没有申报、或超出申报量的减少仍然判 FAIL。
中文没有词边界，短词条（`非`、`不`）会在 `非常`、`不断` 里误计，所以词典带 `exceptions_zh` 屏蔽，
并且同类别内**最长匹配优先**（`约为` 命中后不再数 `约`）。

## 4. 保真核验（preservation）：全文层面的第二道闸

| 检查 | 定义 | 通过判据 |
| --- | --- | --- |
| `span_fidelity` | 用 `edit.orig_span` 回读原文，逐字比对 `edit.original` | 不一致条数 = 0 |
| `idempotency` | 对润色后的文本**再跑一次同一条流水线** | 新增修改数 = 0 |
| `protected_token_multiset` | 引用编号/作者年份/DOI/URL/邮箱/公式/LaTeX 命令/图表指向 | 多重集相等 |
| `measurements` / `numbers` | 数值+单位对 / 数字集合（空格与 µ/μ 归一化后比较） | 相等 |
| `negation` / `quantifier` | 全文否定 / 量词计数 | 相等 |
| `hedge` / `degree` / `booster` | 全文限定词 / 程度副词 / 强化词计数 | 三者各自相等（对称） |
| `non_editable_blocks_verbatim` | 表格/代码/公式块文本是否逐字出现在润色稿中 | 全部出现 |
| `causal` / `correlation` | 全文因果 / 相关标记 | 不增加 / 不减少 |
| `structure` | 块类型直方图（blank/heading/prose/list_item/table/code/math） | 相等 |
| `char_count` / `word_count` | 规模变化（仅记录，不设阈值） | 记录 |
| `rejected_edits_recorded` | 守门回退数 == `rejected_edits.json` 条数 | 相等 |

除 `preservation` 外，引擎另出两份**声明式**产物：

- `fidelity_declaration`：非正文块（table/code/math）逐块列出位置、字数、`verbatim_in_output`，
  给出 `counts` 与一句 `statement`（无块时也出"0 个"的声明）。这是"表格/代码没被语言规则动过"的正面证据，
  而不是沉默。
- `needs_human_confirmation`：引擎**不代作者判断**的条目（材料可疑值 `material_anomaly`、
  无依据的结论强度 `degree_strength`/`absolutist_claim`、被守门拒绝的 `propose_only` 候选 `strength_candidate`），
  每条带定位、一个问题、以及引擎实际动作（如"保留原文，未改数值与单位"）。无条目时 `empty_reason` 写清是逐项检查后的结论。

`span_fidelity` 与 `idempotency` 是**可判真伪**的两条：前者证明"记录没有伪造"，后者证明"结论不漂移"。
任何一项 fail ⇒ `status.state = "partial"`，不隐藏。

## 5. 独立核验器（audit_external.py）

为什么还要第二个工具：`preservation` 是引擎自己算的，理论上可能"用错的口径自证"。
`audit_external.py` **从原始文本重新推导**全部不变量（不读 `edits.json`、不读引擎内部状态），
因此它能独立判断：**译文/模型改写/人工改稿**有没有改坏东西。它同时给出每条差异的原文定位。

它额外覆盖：残留规则命中（候选稿还没润净；`propose_only` 规则不计入，它们本就不该落地）、块结构变化、
非正文块逐字一致（`non_editable_blocks`）、术语表落实（被禁写法必须清零）、
目标语言检查（要求英文而候选仍是中文则 FAIL）、长度比异常（<0.6 或 >1.8 提示），
以及两项中文专项：`mixed_language`（中文候选稿仍夹用英文动词）与 `bracket_style`（同一句内混用全/半角括号）。

**负样本控制（两组，英/中各一）**：

- `examples/_negative/injected-defects.md`：人工植入 6 类缺陷的改稿（引用 `[4]→[5]`、`12.5%→13%`、`5mL`、
  删 `may`、加 `proves`、把相关写成因果）。实测抓到 7 项（含 `residual_rules`），退出码 2。
- `examples/_negative/zh-injected-defects.md`：中文改稿，植入中英混用（`固定了→fix了`）、
  同句括号风格混用（`（a）` 与 `(b)`）、程度副词被误删（`非常重要的→重要的`）。
  实测 `mixed_language`、`bracket_style`、`degree` 三项各自命中，退出码 2。

中文没有词边界，很多检查在中文上会静默失效，所以中文缺陷必须单独有负样本。
如果任一组负样本"通过"了，本作品的一切结论都不成立，这两条断言写在 `run_examples.py` 里自动执行。

## 6. 可复现的运行证据

`scripts/run_examples.py` 一次跑完并写出 `SELFTEST.json`，本仓库自测结果（实测，非估计）：

| 案例 | 形态 | 契约字段 | 修改条数 | 守门回退 | preservation | 独立核验 |
| --- | --- | --- | --- | --- | --- | --- |
| `case-01-en-abstract` | 英文摘要，7 字段契约 | 7/7 非空 | 10 | 1 | 全部通过 | 通过 |
| `case-02-zh-thesis` | 中文论文章节＋表格/代码块 | 6/6 非空 | 10 | 1 | 全部通过 | 通过 |
| `case-03-en-mixed-glossary` | 英文＋中文双材料、术语表文件、LaTeX | 9/9 非空 | 8 | 0 | 全部通过 | 通过 |
| `case-04-zh-inline` | 材料内联在 case.json，7 个自定义字段名 | 7/7 非空 | 2 | 1 | 全部通过 | —（材料无独立文件） |
| `_negative/injected-defects` | 英文植入缺陷的改稿 | — | — | — | — | **必须 FAIL（已 FAIL，7 项）** |
| `_negative/zh-injected-defects` | 中文植入缺陷的改稿 | — | — | — | — | **必须 FAIL（已 FAIL，混用/括号/程度）** |

包规格自检：**40 个文件 / 306.5 KB 总计 / 单文件最大 < 500KB / 无符号链接**（限制 50 文件、2MB）。
运行时长：单案例 0.1–0.5 秒（预算 900 秒），全程纯标准库、无网络、无可执行文件。
断言总数 **49 条**（基线 21 条 + 本轮为每个已修缺陷新增的回归断言），全绿。
**布局无关**：脚本只按自身所在目录定位 `references/`，把整包复制到任意目录、从任意 cwd 运行
`src/reproduce.py --check` 均得到同样的 49 条全绿（实测于临时副本）。

## 7. 契约动态匹配的判据

`output_contract` 的字段名与描述在运行时变化，匹配器把每个契约字段与 19 个"生产者"打分：
字段名 token 命中权重 3、描述文本命中权重 1，取最高且 ≥2 者；同分时更具体（token 更长）者优先。
每个字段的 `field → producer / score / matched_terms / value_kind` 记录在 `output_contract_resolution` 中，
**这就是"没有写死字段名"的证据**：三个自造案例分别用了 7 个、6 个、9 个不同名字的字段，全部命中不同生产者。

## 8. 已知限制（不辩解，直接列出）

1. **不做机器翻译**：`bilingual` 只给缺口清单与术语级对齐；译文必须由模型/人写，写完后用核验器复核。
2. **不做需要句法判断的重写**：名词化、语序、逻辑连接词替换一律只提示（`style_report`）。
3. **规则覆盖面必然是有限的**：55 条规则（英 38 / 中 17）+ 词表针对高频、低风险模式；长尾语言问题靠 `style_report` 与人工。
   **结论强度类判断不在自动改写范围内**：只以 `propose_only` 候选 + `needs_human_confirmation` 的形式提出，
   原文逐字保留（见第 3 节的对称判据）。
4. **中文赏析类判断（文采、论证是否成立）不在范围内**，这是语言润色工具，不是论文审稿人。
5. **`idempotency` 只证明不自振荡**，不证明"改得最好"；"改得对不对"由守门 + 人工复核共同保证。
6. **术语统一可能引入作者不喜欢但更一致的写法**（如英式→美式）：术语表可以覆盖，未覆盖时会被记录在 `terminology`。
