**Public repository:** <https://github.com/chalkA22y/zzu-bohrium-skills/tree/main/product-arena-02-7051d92d>

# academic-language-polish —— 学术语言润色 Skill

> 一个**确定性**的学术润色引擎：核心理念是"**改得对、说得像、没改坏、讲得清**"。
> 词表与规则全在 `references/*.json`，处理逻辑全在 `scripts/*.py`；模型负责路由与补位，不负责现场编改写。

- 适用：论文/学位论文/期刊稿件/审稿回复的语言润色（语法与主谓一致、术语一致化、学术语气、单位与标点、中英表达规范），且要求"只改语言、不改结论、保留来源"。
- 不适用：机器翻译、需要论证判断的整段重写、审稿意见回复正文的撰写（这些以清单交回模型/人，并用核验器复核）。

## 1. 快速开始

```bash
# 跑一个案例（--input 可以是目录，也可以是 /input/case.json 本身）
python scripts/polish.py --input /input --output /app/output

# 一键自检：4 个正样本 + 1 个自动生成的阻塞样本 + 2 个负样本（英/中）+ 包规格，共 94 条断言（全绿才提交）
python scripts/run_examples.py --outdir ./example-runs

# 独立复核任意改稿/译文的不变量
python scripts/audit_external.py --original orig.md --candidate cand.md [--target-lang en]

# 包规格（≤50 文件 / 单文件 ≤500KB / 总计 ≤2MB / 无符号链接）
python scripts/spec_check.py
```

**依赖与版本**：Python 3.8+，**仅标准库**（`argparse/json/os/re/re/unicodedata/hashlib/subprocess/time/traceback`），
无第三方包、无网络访问、无可执行文件、无符号链接。实测环境 Python 3.13（Windows 中文环境）。
Node.js 非必需。安装方式 = 复制本目录即可（平台会安装到 `/skills/weekly-skill`）。

## 2. 输入与输出

**输入**（形状无关，`scripts/pl_case.py` 按序发现）：

| 来源 | 说明 |
| --- | --- |
| `case.json` | `case_id`、`output_contract`（**运行时读取，字段名不写死**）、`glossary`、`materials`、`constraints` |
| `task.md` | 任务要求（会被抽成 `requirements` 并逐条做机器可判定的检查） |
| 稿件文件 | `.md/.txt/.tex/...`；`case.json` 里的文件引用、长文本内联字段、目录扫描三种方式 |
| 术语表 | `glossary.tsv/csv/json`、`terms.*`、`术语表.*`（制表符/逗号/箭头/表格行均可解析） |

**输出**：`result.json`（= `output_contract` 声明的**全部字段** + `case_id`；额外带 `skill/generated_at/output_contract_resolution/rejected_edits/artifacts/diagnostics` 以便复核），
以及落盘产物 `polished_<材料名>`、`edits.json`、`terminology.json`、`rejected_edits.json`。

## 3. 最小调用示例（**示例输出，非正式案例结果**）

完整可跑示例在 `examples/`，每个都带 `task.md` / `case.json` / 稿件：

```bash
python scripts/polish.py --input examples/case-01-en-abstract --output ./ex01 --mark-example
```

输入（节选）→ 输出（节选）：

| 原文 | 改文 | 规则 | 位置 |
| --- | --- | --- | --- |
| `we proposes a computational framework` | `we propose a computational framework` | `EN_SVA_WE` | 第 2 段正文第 3 句 |
| `5mL microfluidic measurements` | `5 mL microfluidic measurements` | `EN_UNIT_SPACE` | 同句 |
| `results shows a 12.5% improvement` | `results show a 12.5% improvement` | `EN_SVA_PLURAL_SUBJECT` | 第 5 句 |
| `it is important to note that the relationship` | `the relationship`（删除套话并大写首字母） | `EN_IT_IS_IMPORTANT_TO_NOTE` | 第 2 句 |
| `analysed with a linear mixed model` | `analyzed with a linear mixed model` | `TERM_spell_01` | 第 6 句 |

对应 `result.json` 片段（示意）：

```json
{ "edit_id": "E0005", "rule_id": "EN_SVA_WE", "original": "we proposes",
  "revised": "we propose", "category_zh": "语法/主谓一致",
  "pointer": "draft.md:line 5 / 块 2 / 第 2 段正文 / 句 3 / 字符 314-325",
  "orig_span": [314, 325], "confidence": "high" }
```

**以上为示例输出，非正式案例结果**；正式评测的 3 个案例由平台提供、结果不在本仓库。

## 4. 产物长什么样

```
result.json                    ← 唯一交付物；含契约字段 + case_id + 完整诊断
polished_<材料名>              ← 可编辑稿件，逐字可复制回原工程
edits.json                     ← 逐条修改：原文/改文/类型/理由/风险/置信度/绝对区间/行号/段号/句号
terminology.json               ← 术语表：规范写法、出现次数、判定依据、位置（中文材料必有登记项，不为空壳）
rejected_edits.json            ← 守门回退的候选修改及原因（"没改坏"的证据，不是失败清单；空时带 empty_reason）
```

### 4.1 恒定附带的六个「完整性与可核验性」字段

契约字段名由出题方决定，但下面六个键**与契约无关、每次运行都在**，用来回答「读懂了吗 / 答完了吗 / 每个数字从哪来」：

| 键 | 一句话 |
| --- | --- |
| `parse.status` | 输入读得懂吗（`ok` / `partial` / `failed`）；`partial` 例如 `case.json` 被截断只能正则抢救 |
| `case_status` | 合同的必填项答完了吗（`complete` / `incomplete` / `blocked` / `failed`）——**只有全部字段有值且证据全过才写 `complete`** |
| `missing_information` | 答不出的字段清单，带 `kind`（`object_not_present` / `not_reported_in_source` / `parse_failed`）与 `hint` |
| `answer_evidence` | 逐字段答案证据：引用、页码、行/段/句、数字、证据类型、是否通过 |
| `verification` | **实际跑过的 13 项检查**，每项带实测 `detail` 与 `checked` / `failed` |
| `document_structure` | 标题/章节/段落结构，每条都带可定位位置（页码只在输入自带分页标记时才有值，否则 `null`） |

两个状态**互相独立**，所以真实存在「`parse.status=ok` 且 `case_status=blocked`」的组合：
输入读得了，但某个必填项这次确实产出不了。自测里就是用一个现构造的阻塞样本把这条跑出来的
（见 `evidence/SELFTEST.json` 的 `blocked_case`），不是靠文字自述。

## 5. 保真与守门（可信度来源）

每处候选修改都要过对称守门：受保护片段/数值单位/数字/否定/量词**必须不变**；
**限定词、程度副词、强化词三项计数各自完全相等**（删「非常」与加「显著」同等视为改坏结论强度）；
**相关→因果一律禁止**。全文层面再做 `span_fidelity`（记录能逐字回读原文）、`idempotency`（重跑不产生新修改）、
`non_editable_blocks_verbatim`（表格/代码/公式逐字未变）等检查，并输出 `fidelity_declaration` 逐块核验。
另有独立核验器 `audit_external.py`，从原始文本重新推导 13 项不变量（含 `mixed_language` 中英混用、
`bracket_style` 括号风格、`degree` 程度守恒），可用来复核**模型译文**与**人工改稿**。

负样本两组：`examples/_negative/injected-defects.md`（英文，6 类缺陷，实测抓到 7 项）与
`examples/_negative/zh-injected-defects.md`（中文，中英混用/括号风格不一致/程度副词被误删，三项各自被抓到），
两者都必须判 FAIL（退出码 2）。

## 6. 目录结构

```
SKILL.md                  Skill 本体（用途/契约/调用/边界/自查）
README.md                 本文件（面向人：安装、示例、限制、维护）
GITHUB_URL.txt            公开仓库地址（本作品为本地交付，见文件内说明）
references/
  rules_en.json           英文规则 38 条（语法/冠词/主谓/语域/单位/冗余/标点，含 2 条 propose_only）
  rules_zh.json           中文规则 17 条（标点/冗余/套话/省略号/引号/中英混用/括号风格，含 2 条 propose_only）
  terminology_conventions.json  31 组拼写 + 10 组词汇 + 65 个单位 + 间距政策
  lexicon_semantic.json   限定词/程度副词/强化词/否定/量词/因果/相关词典 + 中文误计屏蔽词
  domain_anomalies.json   材料可疑值的声明式检查（温度/百分比/学习率/概率）
  style_observations.json 只提示不改的风格观察（含严重度与建议）
  output_contract_map.json 契约字段 → 生产者映射表
  style_guide.md          风格指南（可独立复用的改稿公约）
  method.md               方法与证据（指标定义、判据、限制）
examples/                 4 个自造样例（3 个带独立稿件 + 1 个材料内联）+ 中英各 1 个负样本
scripts/                  polish / pl_case / pl_contract / pl_engine / pl_analysis / pl_util
                          audit_external / spec_check / run_examples
verify.sh                 一键自检（POSIX sh；自测产物写到临时目录，不改本包）
SUMMARY.md                一页速览（契约六字段、实测数字、已修缺陷、已知限制）
```

## 7. 自检结果（本仓库实测，可用 `run_examples.py` 复现）

| 断言 | 结果 |
| --- | --- |
| 4 个正样本运行 | 退出码 0，修改 10 / 10 / 8 / 2 条（共 94 条断言全绿） |
| 契约字段覆盖 | 7/7、6/6、9/9、7/7 全部非空（四组字段名各不相同，含 7 个自定义名） |
| preservation 保真检查 | 四个案例全部通过（failures = 0） |
| 完整性与可核验性层 | 每例 `verification` 实跑 13 项检查全过；引文逐字回查 128/128、数字溯源 125/125、定位落点 10/10（4 例合计） |
| 阻塞样本（运行时生成） | `parse.status=ok` + `case_status=blocked`，`missing_information` 2 条且 kind 分为两类 |
| 术语表非空 | 中文材料 18 / 3 项真实登记（对照式/种子词/单代号），无空壳文件 |
| 需作者确认 | 每案 1–3 条（材料可疑值/无依据强度/被拒候选），每条带定位与提问 |
| 保真声明 | 非正文块逐块 verbatim 核验（case-02 表格 1 + 代码 1） |
| 独立核验器 | 三个有独立材料文件的案例全部不变量通过 |
| 负样本控制 | 英文 **FAIL 抓到 7 项**；中文 **FAIL 抓到 4 项**（含混用/括号/程度） |
| 示例标注 | 每个输出带 `EXAMPLE_OUTPUT` 与 `README-EXAMPLE.txt`（不冒充正式结果） |
| 包规格 | **50 文件 / 约 792 KB / 最大单文件 229,303 B / 无符号链接**（精确字节见 evidence/SELFTEST.json 的 spec.counts）（由 `spec_check.py` 实测） |

### 7.1 未见输入形状的压力测试（12 个刻意构造的用例）

评测用例的 `case.json` 形状与字段名由出题方给出，作者看不到，因此包里自带一组形状无关性用例，
覆盖：契约以**列表**给出、字段名从未出现过的写法、材料放在 `ms/section1.md` 嵌套路径、
材料内联在 `manuscript_text` 这类复合键下、LaTeX 材料、双语要求、`case.json` 截断（非法 JSON）、
无契约、空输入、CRLF、与任何 producer 都不对应的字段名、术语表 TSV。

同一组用例、同一套脚本，对上一版与本版各跑一次（两次都是刚跑出来的结果）：

| 指标 | 上一版 | 本版 |
| --- | --- | --- |
| 声明字段总数 / 非空 | 32 / **22（68.8%）** | 33 / **30（90.9%）** |
| 非零退出码的用例 | 2（含 1 个本应正常的输入形状） | 1（唯一的空输入） |
| 8 个「从未出现过的字段名」 | 3/8 命中 | **8/8 命中** |
| 11 个取自真实未见用例的字段名（带其真实要求描述） | 7/11 命中 | **11/11 命中** |

本版剩余的 3 个空字段都不是漏填：两个用例的 `case.json` 里**根本没有写契约**，一个用例的
输入目录**没有任何正文**（退出码 2 并列出检索证据）。逐条明细见 `evidence/EVIDENCE.md` 第二节。

## 8. 适用范围与限制

- **适用**：中英文科研写作的语言层问题；需要"最小编辑 + 可回溯 + 不改结论"的场合；批量稿件的一致化。
- **限制**：不做机器翻译；不做需要句法判断的重写（名词化、语序、连接词替换只提示）；规则覆盖面有限；
  不评价论证是否成立；`idempotency` 只证明不自振荡，不证明"改得最好"。
- **强度类判断交还作者**：该不该保留「非常/显著/证明了」、材料里「训练温度 25℃」是否可信，
  引擎只登记位置与提问（`needs_human_confirmation`），不改原文——见 SKILL.md 第 13 节「适用范围与设计边界」。
- **失败处理**：任何异常都会写出带 `status.state="error"` 与 traceback 的 `result.json`；单项检查失败 → `state="partial"` 并指出具体条目。
  材料缺失/无法判断时输出 `not_found` + 原因，**不编造**。

## 9. 维护

- 新增词条/规则 = 改 `references/*.json`，无需动代码；改完**必须**跑 `scripts/run_examples.py`。
- 版本：`SKILL.md` 与 `references/method.md` 同步记录；当前方法版本 v1（规则 ~66 条）。
- 反馈方式：把复核发现写进 `rejected_edits.json`/`style_report` 的对应条目，形成可追溯的演进记录。
