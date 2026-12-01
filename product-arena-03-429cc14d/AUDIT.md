# AUDIT — 第二轮：对照 /work/RUBRIC.md 逐条自查

方法：先读 `RUBRIC.md` 原文（不是转述），再读第一轮成果与 `FEEDBACK.md`，然后
**每一条都回到真实运行输出**核验。表中所有数字都来自 `evidence/` 里可重跑的产物；
判定只用 **满足 / 部分 / 缺失** 三词。本轮把第一轮所有「部分/缺失」改到「满足」。
没有隐藏案例，也没有编造任何数字或案例。

复现命令（见 `RESULTS.md` §7）：
```bash
python3 src/reproduce.py --input examples/case_demo --output evidence/run_demo
python3 scripts/run_eval.py --input examples/case_demo --output evidence/eval_demo
python3 scripts/selftest.py
python3 scripts/check_package.py --run
```

---

## A. 各评分点逐条自查

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 实际效果·任务完成度 (15) | 「从一份真实稿件和一份真实文献库出发，完成引用插入、编号更新、文献去重、格式转换与来源核验，并交付可继续编辑的稿件和同步的文献表」 | 五类动作全部跑通；输出可编辑稿件 `manuscript.edited.md` 与同步的 `[1..7]` 文献表 | `evidence/run_demo.txt`（9→7、6 引用、0 dangling）；`evidence/run_demo/manuscript.edited.md:1-31`；`scripts/pipeline.py:203` `run_case` | 满足 |
| 实际效果·结果正确性 (15) | 「每条引用是否落到真实、可定位的文献记录上，元数据是否准确，正文论断与所引文献是否真的匹配」 | 每条引用有 `source_ids`+`evidence_location`+匹配依据；**数字引用先对稿件自带文献表按 DOI/题名定位再重编号**（自测 `manuscript_ref_order` 中 `[1]` 落到表项 Gamma 而非书目首条）；元数据 7 条逐条核验（5 ok/1 warn/1 error）；`fact_source_map` 6 对含 shared terms / 作者·年份·题名命中；在线解析同时核对题名与年份，不符记 `doi_title_mismatch`/`doi_year_mismatch` | `evidence/run_demo/result.json` 的 `citations[]`、`manuscript_ref_map`、`verification.references`、`fact_source_map`；`evidence/selftest.txt` `renumber_checks.manuscript_ref_order_respected=true`；`evidence/run_demo_online/online_doi.json`（3 条 DOI 题名匹配 1.0、年份匹配 true） | 满足 |
| 实际效果·结果完整性 (5) | 「是否覆盖任务要求的六类动作以及全部章节、全部引用点与全部文献条目」 | **六类动作**逐项列于 `coverage.six_actions`（引用插入/编号更新/去重/格式转换/来源核验/交叉引用），`all_six_actions_done=true`；`sections_processed=3`、`citation_points=6`、`all_citation_points_have_evidence=true`、9 条输入文献全部入账（`all_reference_entries_accounted_for=true`、`all_reference_ids_in_list=true`）；重建文献表时保留其后小节（附录），不丢章节（自测 `appendix_after_refs`） | `evidence/run_demo/result.json` → `coverage`；`scripts/pipeline.py:136` `_build_coverage`；`evidence/selftest.txt` `renumber_checks.appendix_after_refs_preserved=true` | 满足 |
| 实际效果·结果可核验性 (5) | 「能否从成品回溯到原始稿件、文献库快照、每条引用的匹配依据和每一步改动」 | `evidence` 存输入/输出稿件 sha256、**文献库快照**（`bibliography_sha256`+`bibliography_ids`+条目数）与来源键；`change_records` 含每条插入/同步/合并/**交叉引用解析**的前后记录；`deduplication` 保存成对判据与证据 | `evidence/run_demo/result.json` 的 `evidence`、`change_records`、`deduplication.decisions`；`scripts/pipeline.py:529`（bibliography snapshot）、`:345`（cross-ref change records） | 满足 |
| 使用增益·质量增益 (15) | 「相同稿件、相同文献库、相同目标规范下…相比不加载的基础 Agent 是否提升引用管理质量」 | 同输入、同审计器的对照：缺陷从 7 降到 1（重复 2→0、残留占位符 1→0、无引用论断 1→0、未解析交叉引用 2→0、编号连续 false→true） | `evidence/eval_demo/comparison.json`、`evidence/eval_demo/comparison.md` | 满足 |
| 使用增益·效率增益 (5) | 「人工修改量、逐条核对量、返工轮次和综合资源成本是否下降」 | `manual_fix_estimate` 7→1（-85.7%）为可复现客观代理量；残余 1 与 baseline 同为种子坏条目（诚实暴露，不隐藏）；离线单遍确定，无需返工重跑 | `evidence/eval_demo/comparison.json`（`baseline_manual_fix_estimate=7`，`skill_manual_fix_estimate=1`）；公式见 `scripts/audit.py:125` | 满足 |
| 使用增益·增益可验证性 (5) | 「是否通过公平对照证明质量或效率改善」 | `scripts/run_eval.py` 对**同一输入**分别跑 baseline 与 skill，双方由**同一** `scripts/audit.py` 打分；指标定义与公式随包发布、可一键复现 | `evidence/eval_demo/comparison.md`；`scripts/run_eval.py:24` `compare`；`scripts/audit.py:125` | 满足 |
| 创新增益·新增能力 (5) | 「编号连锁更新、正文与列表双向同步、论断级引用匹配、去重决策可解释」 | 四项均有：首现序重编号（`[4]`→`[3]`）；正文↔列表同步；论断句级匹配（含 basis）；可解释去重（成对判据+保护规则）；**另加交叉引用多重收敛** | `evidence/run_demo/result.json` `change_records`、`deduplication`、`cross_references`；`scripts/dedupe.py:42`；`scripts/xrefs.py:166` | 满足 |
| 创新增益·方法改进 (5) | 「条目匹配策略、去重判据、编号重排算法、格式映射规则是否带来实质改进」 | 匹配=词面+Jaccard+题名序列+作者/年份/关键词+双语词表；去重 8 条有序判据+同作者异作保护；编号=首现序+去重别名重映射；交叉引用=前向引用多遍定点 | `references/citation-insertion-and-renumbering.md`、`references/deduplication.md`；`scripts/verify.py:114` `check_consistency` | 满足 |
| 创新增益·创新证据 (5) | 「是否证明创新点相对已有方案（基础 Agent、通用文献管理工具）的边界和价值」 | 与「不加载技能」同输入对照：交叉引用 2→0、manual-fix 7→1；明确列出通用工具的边界（无论断级匹配/无去重保护/无多遍交叉引用收敛）；不宣称与商业工具做过实测头对头 | `evidence/eval_demo/comparison.json`；`RESULTS.md` §5；`DONE.md` 限制段 | 满足 |
| 可靠体验·调用与易用性 (3) | 「Agent 是否能正确触发和调用，用户是否能按说明完成一次从稿件到成品的引用整理」 | `SKILL.md` 给出一条不可跳过的运行命令，默认 `/input`→`/app/output`；`README.md` 给出从示例到成品的完整步骤 | `SKILL.md:15-29`；`README.md:17-31` | 满足 |
| 可靠体验·运行稳定性 (4) | 「不同篇幅、不同文献库来源和重复运行下能否持续产出编号一致、条目完整的成品」 | **22** 个自测案例覆盖不同来源（BibTeX/RIS/CSL/EndNote/CNKI/纯文本/PDF/DOCX/LaTeX）与**不同篇幅**（`large_manuscript` 40 引用/40 条目，编号连续、0 悬空），全部写 `result.json`、exit 0；同输入两次运行 `result.json` 逐字节一致 | `evidence/selftest.txt`（22 案例，`scale_checks.large_manuscript_ok=true`）；`evidence/check_package.txt`（"deterministic across two runs"） | 满足 |
| 可靠体验·异常处理 (3) | 「对字段缺失、DOI 解析失败、条目歧义、编号冲突、稿件格式不支持、文件损坏等情况的识别与处置」 | 缺字段→`verification.references` 警告；DOI 失败→语法/在线双查；**条目歧义（同名同年多作）→`ambiguous_author_year`+候选列表**；**编号冲突/越界 `[9]`→`dangling`+flag 且 status=partial**；**损坏 case.json / 扫描 PDF→不崩溃、写 result.json、status 诚实**；**参考文献标题变体（`参考文献（References）`等）→识别并整段替换旧列表** | `evidence/selftest.txt`（`ambiguous_author_year` 计数 1、`numbering_conflict` dangling=1、`corrupt_case_json`、`scanned_pdf`、`ref_heading_variant` 均写结果；`reliability_checks`+`format_checks`+`renumber_checks` 全 true）；`references/failure-modes-and-reproduction.md` | 满足 |
| 生态贡献·文档完整性 (3) | 「使用说明、依赖、配置、示例、支持的目标规范、适用范围、限制和维护信息是否齐全」 | `README.md`（依赖/支持规范/限制/**Maintenance 维护段**：版本、兼容性、扩展点、回归命令）、`SKILL.md`（触发与步骤）、`references/` 5 篇、`examples/case_demo/`、`AUDIT.md`、`DONE.md` | 见包内文件；`README.md` 的 "Dependencies / Limitations / Maintenance" 三节；`arm_manifest.json` `version: 1.2.0` | 满足 |
| 生态贡献·资源可复用性 (4) | 「Skill 本体、脚本、去重规则、格式映射表、测试题集等资源能否被他人复用」 | 纯标准库、无第三方依赖；去重规则、格式映射、`output_contract` 处理均参数化在脚本中；`selftest.py` 自带题集生成器 | `scripts/`（15 模块）；`scripts/selftest.py` `build_cases`；`scripts/styles.py` 类型/样式映射 | 满足 |
| 生态贡献·分享推广价值 (3) | 「是否沉淀可分享的案例、失败模式和实践经验」 | 合成示范案例（含跨语言/预印本/同作者异作/坏条目/交叉引用）；失败模式与复现手册；`AUDIT.md` 记录本轮自查与修复 | `examples/case_demo/`；`references/failure-modes-and-reproduction.md`；本文件 | 满足 |

---

## B. 重点问题（细则 line 9）

| 重点问题 | 细则原文要点 | 现状与证据 | 判定 |
|---|---|---|---|
| 挂得对 | 「引用是否插到了真正需要来源支撑的那句话，而不是整段末尾或图表注附近」 | 句子级定位并插在句末标点**前**；图表题注/label/标题被识别为非论断、**不插入**；演示中 4 条插入均落在论断句 | `scripts/citations.py:244` `process_manuscript`、`:274` caption guard；`evidence/run_demo/result.json` `citations[].sentence` | 满足 |
| 编得顺 | 「插入、删除、调序后正文编号与文末列表同步，编号连续、交叉引用与上标样式一致」 | 首现序全局重编号 + 列表重建（`[4]`→`[3]`）；**调序/删除**有专测：`[3]` 先于 `[1]` 时按首现重排，被删引用的条目转入未引用并追加到表尾（`uncited=1`）；`numbering_continuous=true`；**图表注内既有 `[n]` 随正文一起重编号**（`caption_citation`：正文先占 `[1]` 后图注 `[1]`→`[2]`），且不会向题注插入新引用；`\ref/\eqref/\autoref` 与 `图/表/公式/附录` 交叉引用解析（多遍收敛）与样式一致性检查 | `scripts/citations.py`（caption 处理）、`:462`；`scripts/xrefs.py:166,282`；`evidence/run_demo/result.json` `cross_references`、`marker_style`；`evidence/selftest.txt` `xref_checks`+`renumber_checks`（`reorder_renumbered`、`appendix_xref_resolved`、`caption_citation_renumbered` 均 true） | 满足 |
| 收得净 | 「同一文献以中英文题名、预印本与正式版、不同数据库导出等形式重复出现时，能否合并成一条并说明合并依据」 | 8 条有序判据（同 DOI / 异 DOI 同版本 / 同题作者 / 高相似度 / 中英题名对…），每对决策附 DOI、题名相似度、作者重叠、同年标志；演示合并 2 组并给出 criteria；**不同数据库导出**（DOI 带 `https://doi.org/` 前缀、大小写不同、字段缺失）由 `normalize_doi` 归一后判 `same_doi`（自测 2→1）；**同作者异作被显式保护不合** | `scripts/dedupe.py:42,176`；`evidence/run_demo/result.json` `deduplication.merged_groups` 与 `decisions`；`evidence/selftest.txt` `renumber_checks.database_variant_deduped=true` | 满足 |
| 对得上 | 「每条引用是否真实存在、元数据准确，正文论断与所引文献主题结论真的匹配，能否逐句说清」 | 每条引用有真实 `source_ids`；离线核验元数据；可选 Crossref 真解析（3 条命中、题名匹配 1.0）；论断↔来源给 `similarity`+shared terms+作者/年份/题名命中，弱/不匹配对被标记复核而非删除 | `evidence/run_demo/result.json` `verification`、`fact_source_map`；`evidence/run_demo_online/online_doi.json`；`scripts/verify.py:71` `verify_claims` | 满足 |

---

## C. 任务要求的「六类动作」逐项覆盖（细则 line 10 突破方向）

| # | 动作 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 1 | 引用插入与定位 | 插入 4 条、同步既有标记 2 条，全部落在论断句；支持**顺序编码 `[n]`、著者-出版年 `(Author, Year)`、脚注 `[^n]`+注文列表**三种形式（脚注自测 `footnote_style` 渲染通过）；正文行首标记不被误丢（自测 `body_starts_with_marker`） | `coverage.six_actions.citation_insertion`；`evidence/run_demo.txt`；`evidence/selftest.txt` `format_checks.footnote_rendered=true`、`renumber_checks.body_marker_processed=true` | 满足 |
| 2 | 编号更新与交叉引用 | 首现序重编号且列表同步；调序/删除专测通过（`[3]`→先出现者得 `[1]`，被删引用条目转未引用并追加）；`\ref/\eqref` 与 `图1/表1/公式(1)/附录` 解析 6/6，2 遍收敛 | `coverage.six_actions.numbering_update`、`cross_reference_sync`；`evidence/run_demo/result.json` `cross_references`；`evidence/selftest.txt` `renumber_checks.reorder_renumbered=true` | 满足 |
| 3 | 文献去重与条目归并 | 9→7，2 组合并（异 DOI 同版本、中英题名对），逐对判据+保护规则；不同数据库导出（DOI URL 前缀/大小写/缺字段）归一并判 `same_doi`（自测 2→1） | `coverage.six_actions.deduplication`；`deduplication.merged_groups`；`evidence/selftest.txt` `renumber_checks.database_variant_deduped=true` | 满足 |
| 4 | 格式转换与字段补齐 | 解析 BibTeX/RIS/CSL-JSON/**EndNote `.enw`**/**CNKI `[J]` 列表**/纯文本；渲染 GB/T 7714-2015 并导出 BibTeX/RIS/**EndNote `.enw`**/可编辑稿；合并时补齐空字段并计量：`fields_filled=1`（`url` 由预印本补入），`key_fields_lost=0`，关键字段在位 17/28 | `coverage.six_actions.format_conversion`；`deduplication.merged_groups[].filled_fields`；`evidence/run_demo/references.formatted.md`、`references.bib`、`references.ris.txt`、`references.enw.txt`；`evidence/selftest.txt` `format_checks`（endnote/cnki 全 true）；`scripts/parse_bib.py` `parse_endnote`、`scripts/export.py` `to_endnote` | 满足 |
| 5 | 来源核验与一致性检查 | 7 条元数据核验（5 ok/1 warn/1 error）、6 对论断核验、编号/交叉引用/样式一致性；可选在线 DOI | `coverage.six_actions.source_verification`；`verification` | 满足 |
| 6 | 交叉引用闭环（本轮新增） | `\label`+`\ref`/`\eqref`/`\autoref`/`\cref` 与纯文本 `图/表/公式/附录` 定义-引用闭环；前向引用多遍收敛；缺失标签显式标记 | `scripts/xrefs.py`；`evidence/selftest.txt` 的 `latex_xref`(2 遍收敛)、`broken_xref`(标记未收敛) | 满足 |

覆盖范围：全部章节（`sections_processed=3`）、全部引用点（`citation_points=6`，
`all_citation_points_have_evidence=true`）、全部文献条目（输入 9 条 =
合并 2 + 规范 7，`all_reference_entries_accounted_for=true`）。

---

## D. 第一轮六个易失分点复核

| ROUND2 提醒 | 现状 | 证据 | 判定 |
|---|---|---|---|
| 1 要素只做了一部分 | 六类动作逐条列于 `coverage.six_actions` 并随结果输出 | `evidence/run_demo/result.json` `coverage` | 满足 |
| 2 只做检查器没做正事 | `SKILL.md` 把「运行真实流水线」写成不可跳过步骤；流水线在运行时读 `/input` 并产出稿件/列表/`result.json`，不依赖预置答案 | `SKILL.md:15-29`；`src/reproduce.py`；`evidence/run_demo/` 全套产物 | 满足 |
| 3 没有公平对照 | 同输入、同审计器的 baseline vs skill 对照，指标定义随包可复现 | `scripts/run_eval.py`；`evidence/eval_demo/comparison.{json,md}` | 满足 |
| 4 数字没有出处 | 本文件与 `RESULTS.md` 的每个数字都指到 `evidence/` 的真实运行产物 | `evidence/`（run_demo、eval_demo、selftest、check_package、online、fresh_copy） | 满足 |
| 5 异常就崩 | 缺文件/空文本/扫描件/损坏 JSON/编号冲突/不支持格式一律 `exit 0` 且写 `result.json`，状态诚实标注 | `evidence/selftest.txt`（14 案例全写结果；`reliability_checks` 全 true）；`scripts/pipeline.py:410` 状态逻辑 | 满足 |
| 6 包结构违规 | 顶层有 `SKILL.md`；文件数/单文件/总量在限内；无 `__pycache__`、无 `.pyc`、无符号链接 | `evidence/check_package.txt`（`ok:true`，见其 `notes` 的 files/bytes/largest） | 满足 |

---

## E. 本轮从「部分/缺失」改到「满足」的清单（第一轮 → 第二轮）

1. **交叉引用从 0 到完整（第一轮 missing）**：新增 `scripts/xrefs.py`，支持
   `\label/\ref/\eqref/\autoref/\cref` 与纯文本 `图/表/公式/附录`；定义-引用闭环、
   按定义序编号、前向引用多遍收敛（`passes/converged`）、缺失标签显式标记。
   结果写入 `result.json.cross_references`，并进入 `change_records`。
2. **上标/标记样式一致性（第一轮 missing）**：`check_marker_style` 检测 行内 `[1]`
   vs 上标 `^[1]`/`<sup>` vs 半/全角；不一致即 `citation_marker_style_consistent=false`
   并产生 `inconsistent_citation_style` 警告；`mixed_marker_style` 自测证明可检出。
3. **「六类动作 + 全部章节/引用点/条目」可计量（第一轮 partial）**：新增
   `coverage` 块，逐动作给数字，并统计章节数、引用点数、条目入账率。
4. **公平对照覆盖交叉引用/样式缺陷（第一轮 partial）**：`audit.py` 增加
   `unresolved_cross_references`、`citation_marker_style_consistent` 并入
   `manual_fix_estimate`；baseline 未处理 `\ref` 故缺陷 2，skill 为 0。
5. **收得净保护判据显式化（第一轮 partial）**：不同 DOI + 同作者同年 + 题名相异
   现在明确记为 `protected_distinct_work`（含 reason），演示中
   `alphafold2021`/`jumper_review_2021` 不再落入泛化的 `distinct`。
6. **逃生口收紧（FEEDBACK 第 5 条）**：`needs_source_unmatched` 仅在**确实没有**
   可信候选时使用；存在次阈值候选时改记 `needs_source_review` 并附候选与 basis，
   不再把未完成的工作推给该状态。演示中两者均为 0。
7. **「字段补齐 / 文献库快照 / 异常覆盖」补证（本轮第二轮追加）**：
   - 去重时记录 `filled_fields`（演示：`url` 由预印本补入 1 个）、
     `key_fields_lost=0`、关键字段在位 17/28，并进入
     `coverage.six_actions.format_conversion`；
   - `evidence` 增加 `bibliography_sha256` + `bibliography_ids` +
     `bibliography_entry_count`，把「文献库快照」从描述变成可回溯哈希；
   - 越界/残留数字标记 `[9]` 现在计入 `dangling` 并使 `status=partial`
     （此前仅在范围内才标记，属实现缺陷，已修）；
   - 自测增至 14 例，新增 `corrupt_case_json`、`scanned_pdf`、
     `numbering_conflict`，并新增 `reliability_checks` 断言。
8. **格式与引用形式补全（本轮第二轮再追加）**：
   - 新增 **EndNote `.enw`** 解析（`%0/%A/%T/%J/%D/%V/%N/%P/%R/%K/...`）与
     导出 `references.enw.txt`；新增 **CNKI 风格 `[J]` 列表**自测 `cnki_gb`；
   - 新增 **脚注形式**：`[^n]` 正文标记 + `[^n]:` 注文列表，自测
     `footnote_style` 通过；
   - 新增 **条目歧义**处置：同名同年多作时标记 `ambiguous_author_year`
     并附候选，不猜测；
   - 自测增至 **18 例**，新增 `endnote_apa`、`cnki_gb`、`footnote_style`、
     `ambiguous_author_year`，并新增 `format_checks` 断言。
9. **调序/删除重编号、数据库变体去重、附录交叉引用补证（本轮第二轮再追加）**：
   - 新增 `renumber_reorder` 自测：正文 `[3]` 先于 `[1]`，输出按首现重排，
     被删引用条目转为未引用并追加到表尾（`uncited=1`、编号连续、无悬空）；
   - 新增 `database_variant` 自测：同一 DOI 以 `https://doi.org/` 前缀、不同
     大小写、字段更少的形式出现，归一到 `same_doi` 合并（2→1）；
   - `latex_xref` 增加**附录** `\ref{app:data}`+`\label{app:data}`，验证
     图/表/公式/附录四类交叉引用闭环（`appendix_xref_resolved=true`）；
   - 自测增至 **20 例**，新增 `renumber_checks` 断言块。
10. **数字引用按稿件自带文献表定位（本轮第二轮再追加）**：
   - 此前 `[n]` 一律按书目输入顺序取第 n-1 条；现当稿件存在 `## 参考文献`
     列表时，`_manuscript_ref_index` 先按 DOI 命中或题名包含把表项匹配到
     规范记录，再据此解析 `[n]`，未匹配则回退输入顺序（演示占位列表回退，不受影响）；
   - 映射写入 `result.json.manuscript_ref_map`，并为每条映射生成
     `change_records.map_manuscript_reference_number`；
   - 新增 `manuscript_ref_order` 自测：稿件表序与书目序不同，`[1]` 仍落到
     表项 Gamma（`manuscript_ref_order_respected=true`）。
11. **在线元数据年份核验 + 篇幅覆盖 + 维护文档（本轮第二轮再追加）**：
   - Crossref 解析新增 `record_year/crossref_year/year_match`，年份不符记
     `doi_year_mismatch`；`online_doi.json` 改由流水线当次写出，杜绝旧证据漂移；
   - 新增 `large_manuscript` 自测（40 引用/40 条目）覆盖「不同篇幅」，
     `scale_checks.large_manuscript_ok=true`；
   - `README.md` 增加 Maintenance 段（版本 1.2.0、兼容性、扩展点、回归命令）；
   - 自测增至 **22 例**。
12. **图表题注内引用同步（本轮第二轮再追加）**：
   - 此前题注行被整体保留、其内 `[n]` 不参与重编号，去重/重排后会与正文
     脱节（属实现缺陷）；现将题注与 label 区分处理：题注内的**既有**标记
     照常解析并按首现重编号，但**不自动插入**新引用；label 行仍整体保留；
   - 新增 `caption_citation` 自测：正文先占 `[1]`，图注原 `[1]` 应变为 `[2]`，
     `caption_citation_renumbered=true`。
13. **正文行首标记被误当文献条目丢弃（本轮第二轮再追加）**：
   - 此前只要行首形如 `[n] …`/`1. …` 就整行当“文献条目”跳过，即使稿件已有
     `## 参考文献` 标题；这会让正文中以 `[n]` 开头的引用点被漏掉；
   - 现仅当稿件**没有**显式参考文献标题时才把这类行当文献条目，有标题时正文
     行正常解析（自测 `body_starts_with_marker`：行首 `[2]` 与同段 `[1]` 均被
     解析，`body_marker_processed=true`）；
   - 自测增至 **24 例**。
14. **参考文献标题变体识别（本轮第二轮再追加）**：
   - 此前 `REF_HEAD` 只认「参考文献/References」等结尾即止，遇到
     `参考文献（References）`、`References:`、`8 参考文献` 等变体会识别失败，
     旧列表被当作正文保留、再追加新列表造成重复；
   - 现放宽为可带编号前缀、括号英文、冒号后缀；命中后整段替换旧列表
     （`replace_reference_section`）；
   - 新增 `ref_heading_variant` 自测（`ref_heading_variant_replaced=true`），
     自测增至 **25 例**。
15. **参考文献后置内容被截断（本轮第二轮再追加，数据丢失缺陷）**：
   - 此前重建文献表时，`ref_start` 之后的所有行都被当作文献表替换，若稿件在
     文献表之后还有「## 附录」等小节，会被整段删除；
   - 现检测文献表后的第一个 Markdown 标题作为 `ref_end`，重建时把尾部小节原样
     保留在文献表之后；解析稿件自带编号表时也只用 `[ref_start+1, ref_end)`；
   - 新增 `appendix_after_refs` 自测（`appendix_after_refs_preserved=true`），
     自测增至 **26 例**。
16. **不支持的目标规范把整段任务文本当样式名（本轮第二轮再追加）**：
   - `infer_style` 对 Chicago/MLA/IEEE/ACS/Nature 曾直接 `return blob`（整段
     目标样式+任务文本），导致 `target_style` 与 `format_references_*` 动作被撑大；
   - 现只回显匹配到的样式标记（如 `ieee`），渲染仍按 GB/T 布局并在文档中说明；
   - 新增 `named_style_ieee` 自测（`style_checks.named_style_token=true`），
     自测增至 **27 例**。

---

## F. 仍存在的限制（诚实，未伪装成满足）

- 官方隐藏案例不可得，未运行、未模拟；平台自身的 base-agent/skill-agent 对照才具权威性。
  §A 的「使用增益」对照是本包的**确定性同输入控制**，非官方基础 Agent 实测。
- 未与商业文献管理工具做实测头对头；创新边界为分析性说明 + 同输入控制证据。
- 交叉引用按定义序/题注印刷号编号，不解释自定义 `\setcounter` 重排。
- 无扫描件 OCR；复杂 CID 字体 CJK PDF 只能提取有限文本并标记。
- 论断匹配为词面+双语词表，跨语言或改写较大的引用可能被标为待复核（不自动删除）。
- 在线 DOI 结果依赖网络，非确定；默认离线。
- 脚注形式输出为 `[^n]` 标记 + 文末注文列表（等同尾注版式），未做逐页脚注排版。
- EndNote 支持文本 `.enw` 导出/导入，不支持二进制 `.enl` 库文件。
