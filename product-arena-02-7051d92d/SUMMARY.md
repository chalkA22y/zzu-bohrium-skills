# 学术语言润色 Skill —— 一页速览

**题目**：写作02｜学术语言润色（`product-arena-02-7051d92d`）
**交付物**：`/app/output/result.json`（严格按 `case.json` 的 `output_contract` 动态字段名生成）
**引擎**：纯标准库 Python，规则驱动、确定性、无网络、无模型调用、单案例实测 0.1–0.5 秒

## 1. 怎么跑

```bash
python scripts/polish.py --input /input --output /app/output   # 正式入口
python src/reproduce.py --check                                # 复现本仓库所有实测数字
sh verify.sh                                                   # 同上，POSIX 一键
```

`python src/reproduce.py --check` 与 `sh verify.sh` 都会**重跑**示例并逐条打印断言；
退出码 0 = 全部通过。`--check` 让它在任何断言失败时返回非零。

## 2. 输出里恒定存在的六个键（与契约字段无关）

| 键 | 回答什么 | 取值 |
| --- | --- | --- |
| `parse.status` | 输入**读得懂吗** | `ok` / `partial`（如 `case.json` 被截断）/ `failed` |
| `case_status` | 合同的必填项**答完了吗** | `complete` / `incomplete` / `blocked` / `failed` |
| `missing_information` | 答不出哪些字段、为什么 | `[{field, kind, detail, hint}]`，`kind` ∈ `object_not_present` / `not_reported_in_source` / `parse_failed` |
| `answer_evidence` | 每条答案的引用、页码、行/段/句、数字与证据类型 | 逐字段 `verified` + `verification_reason` |
| `verification` | **实际跑过**的检查 | 13 项，每项 `pass` + 实测 `detail` + `checked`/`failed` |
| `document_structure` | 标题 / 章节 / 段落结构，每条带可定位位置 | 页码仅在输入自带分页标记时非空 |

设计原则：**状态由校验决定，不由乐观决定**。`complete` 的充要条件是「全部必填字段都有值 **且** 证据校验全过」；
答不出必填项就写 `missing_information` 并记 `blocked`。两个状态相互独立，所以
`parse.status=ok` + `case_status=blocked` 这种组合是真实可达的（自测里有真实样本，不是文字自述）。

## 3. 实测数字（全部可由第 1 节命令重跑复现）

| 项 | 实测值 |
| --- | --- |
| 自测断言 | **94 条，失败 0 条**，退出码 0 |
| 每例实际执行的检查 | **13 项全过**（4 个内置样例） |
| 引文逐字回查 | **128 / 128**（4 例合计） |
| 数字溯源 | **125 / 125**（只统计答案对原文的引用内容，不统计引擎自述与行号等簿记） |
| 定位落点 | **10 / 10** |
| 契约字段覆盖 | 声明 29 个字段，空/缺失 **0** |
| 阻塞样本 | `parse.status=ok` + `case_status=blocked`，`missing_information` 2 条、kind 分为两类 |
| 包规格 | **50 文件 / 约 792 KB / 最大单文件 229,303 B / 无符号链接**（≤50 文件、≤500KB/文件、≤2MB 总计；精确字节由 scripts/spec_check.py 现场实测，见 evidence/SELFTEST.json 的 spec.counts） |
| 布局无关性 | 开发树 / 全新临时目录副本 / ARM bundle（`outputs/` 下）**三种布局各 94/94、exit 0** |

## 4. 本轮修掉的一个真缺陷（有前后对照）

`scripts/pl_util.py::split_blocks` 在**软换行**（一个自然段跨多物理行）的稿件上漏推 `offset`，
使后续块与前一块**区间重叠**，改稿按块拼接时把段落尾部**重复拼一次**：
`...0.003).eterogeneity of the profiled cells was significant (p = 0.003).`
单行段落不受影响（4 个内置样例都是单行写法），所以在 r3、`submit-package` 上都能复现，属沿用的既有缺陷。
修法：四个分支统一 `offset = end + 1`（块区间必须单调不减、互不重叠、不越界）。
守门断言 `parse.blocks_well_formed` 在修复前报 **FAIL**、修复后报 **PASS**；
同时 4 个样例的 `polished_draft.md` / `terminology.json` / `rejected_edits.json` **SHA256 与修复前完全相同**，确认零回归。

## 5. 已知限制（不掩饰）

1. 引擎**检出**改稿与源稿矛盾时会如实标 FAIL，但**仍然落盘**该改稿；「检出后该拒绝还是中止」尚未设计。
2. 引擎不做机器翻译，也不做需要语义判断的重写（以清单交回人工/模型，并用 `scripts/audit_external.py` 复核）。
3. 页码只在输入自带 `--- page N ---` / `[page N]` / `<!-- page: N -->` / 换页符时才有值，其余退化到行/段/句/字符区间（不编造页码）。
4. 术语表登记项里「本次出现 0 次」的行标为 `no_source_occurrence`，它们不计入引文回查的分母。
5. 本仓库无 GitHub 公开链接（`GITHUB_URL.txt` = `N/A`），不虚构。

## 6. 目录

```
SKILL.md                  Skill 本体（契约 / 六字段 / 边界 / 自查）
README.md                 面向人：安装、示例、产物、限制
verify.sh                 一键自检（POSIX sh）
SUMMARY.md                本文件
src/reproduce.py          ARM 入口（布局无关地找 scripts/run_examples.py）
scripts/                  确定性引擎与核验器（polish / pl_* / audit_external / run_examples / spec_check）
references/               规则库、术语约定、风格观察、契约映射
examples/                 4 个正样本 + 2 个负样本
evidence/                 实测证据（SELFTEST.json、案例结果、本包自测总览）
```
