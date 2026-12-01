# AUDIT — 逐条对照 RUBRIC 的自查表（第二轮）

> 说明：本表按 `/work/RUBRIC.md` 原文逐条自查。第一轮的产物保留并在此基础上修改；
> 本轮只做了「把部分/缺失改成满足」与证据补强，没有推倒重来。
> 判定只用 **满足 / 部分 / 缺失**。所有数字来自 `evidence/` 里真实运行的日志，
> 平台 3 个隐藏案例与基础 Agent 对照由平台生成，本包不冒充跑过。

## A. 实际效果 40 分

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 任务完成度 15 | 真的把一篇（或明确段落区间）真实文献翻成可用的双语对照，而不是只给大意或改写 | 第一轮的致命问题（只输出 `needs_translation`）已修：SKILL.md 把「Agent 分批生成译文→回填→装配」写成不可跳过的步骤 1–4，并给出 64 次请求预算内的分批做法；`--batches`/`--translations-dir` 提供可执行路径；若案例含 `questions`，另产出带来源段落/页码的 `questions[]`（回答问题，也给出依据） | `SKILL.md:27-90`；`scripts/pipeline.py:239-352,518-560`；`evidence/09_batches.txt`（2 批→装配 status=success, overall=1.0）；`evidence/12_qa.txt` | 满足 |
| 结果正确性 15 | 术语、指代、否定与限定、数字单位、公式与文献编号与原文一致，而非只看通顺 | 术语锁定+一致性率、数字/单位/引用/公式编号 sentinel 保护、否定/限定/因果/让步 cue 核验全部由脚本确定性重算（含「不同/不过」假否定剔除）；数字与引用**按段落**核对，移动/丢失都会点名到段号 | `scripts/glossary.py:109-164`；`scripts/protect.py:20-34`；`scripts/verify.py:88-176`；`evidence/02_assemble_example.txt`（terminology 10/10, numbers 20/20, citations 2/2, relations 3/3 (negation/hedge/concession)） | 满足 |
| 结果完整性 5 | 覆盖：全文段落、图表题注与表头、公式与编号、文献引用标记、术语表条目 | 五个要素**逐项产出**：段落=paragraph；题注=caption、表头=table_header（另有 table_row）；公式=equation（含多行 LaTeX `\begin{equation}…\end{equation}` 整段）且编号 `(1)`/`\tag{3}` 被保护为 sentinel；引用 `[1]`/`\cite{}` 被保护；术语表 7 条 locked。`kind_coverage` 逐类给出 translated/total | `scripts/segment.py:47-90,170-220`；`scripts/protect.py:20-38`；`scripts/verify.py:139-160`；`evidence/10_integrity_elements.txt`（caption 2/2, table_header 1/1, table_row 2/2, equation 1/1, reference 1/1） | 满足 |
| 结果可核验性 5 | 每段译文能指回原文具体段落与句子，并说明译法依据 | 每段 `evidence` 含 page、char_start/char_end、`sentence_spans[]`（句级偏移）、`translation_basis[]`（命中的术语、受保护 token、段号页码对齐）；`traceability.coverage_rate` 给出「齐备段落/总段落」实测（示例=1.0）；另有 `untranslated` 标记与 `verification.untranslated_marked[]`；bilingual.md 同步打印 | `scripts/pipeline.py:536-560,600-610`；`scripts/verify.py:185-220`；`examples/expected_output/result.json`（`traceability.coverage_rate=1.0`，P0003 basis 12 条）；`evidence/10_integrity_elements.txt` | 满足 |

## B. 使用增益 25 分

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 质量增益 15 | 同篇文献、同术语表口径下，加载 Skill 后术语一致率、长文完整率、事实准确率提升 | 提供同输入、同 verifier 的对照：术语一致率 0.6→1.0、引用保留率 0.5→1.0、完整率 1.0→1.0；数字提升本示例为 0（如实报告，不编造）；扰动列证明指标对错误敏感 | `evidence/03_comparison.md`；`examples/run_comparison.py`；`RESULTS.md:5` | 满足 |
| 效率增益 5 | 减少分段整理、查术语、对照排版与逐段校对时间 | 确定性层 0 次模型请求、约 0.086 s；`efficiency` 块实测：locked_term_occurrences、protected_tokens、segments、batches、manual_review_items（示例 10 次术语命中 / 23 个受保护 token，无需人工重录）；分批 prompt 内置锁定术语+前文；装配后只按 `manual_review[]` 定点返修；分批数**硬保证** ≤ `--max-batches` | `evidence/06_timing.txt`；`scripts/pipeline.py:239-352,560-575`；`evidence/01_scaffold_example.txt`（request_budget_ok=True）；`SKILL.md:61-75` | 满足 |
| 增益可验证性 5 | 用公平对照证明「更准、更全、更省时」，指标定义可复现 | 新增 `references/07_gain_protocol.md`：同一 case、同一 glossary、基线由基础 Agent 产生、指标逐项定义、复现命令；并明确本地基线是示意性替代、官方数字由平台生成 | `references/07_gain_protocol.md`；`evidence/03_comparison.md`；`RESULTS.md` 第 5 节 | 满足 |

## C. 创新增益 15 分

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 新增能力 5 | 术语表强制约束与全篇回填、跨页接续与上下文携带、段落级对齐、公式与引用保护、译文自检清单 | 五项均有实现：术语 lock/回填与违例列表；跨页合并；`P0001…` 段级对齐；数字/引用/公式编号 sentinel；`manual_review[]` 自检清单 | `scripts/glossary.py`；`scripts/segment.py:110-190`；`scripts/protect.py`；`scripts/verify.py:185-220`；`evidence/08_crosspage_pdf.txt` | 满足 |
| 方法改进 5 | 分段策略、术语抽取与锁定、上下文携带、数字公式回填、自检规则是否实质改进 | 分段新增 caption/table/equation 分类；批处理携带已锁术语+前文+下一标题；sentinel 回填后确定性核验；自检 94 项覆盖新能力 | `evidence/07_selftest.txt`（94/94）；`evidence/09_batches.txt`；`scripts/segment.py`；`scripts/pipeline.py:239-352` | 满足 |
| 创新证据 5 | 证明新增能力相对已有方案的价值边界 | 扰动对照（换术语/丢否定/丢引用/丢数字）使各指标可测下降；同时脚注说明适用边界（双栏启发式、图像表格/OCR 不自动处理） | `evidence/03_comparison.md`（perturbed overall 0.7833, manual 9）；`README.md` 限制节；`references/01_segmentation.md` | 满足 |

## D. 可靠体验 10 分

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 调用与易用性 3 | Agent 能正确触发，用户能按说明完成一次从原文到双语对照的完整翻译 | SKILL.md 顶部给出可直接复制的 5 步命令与输入/输出契约；示例文件夹可独立复跑 | `SKILL.md:27-75`；`README.md:41-58`；`examples/README.md` | 满足 |
| 运行稳定性 4 | 不同长度、排版、重复运行下稳定产出完整译文 | 13 段示例 + 真实两页 PDF 跨页均稳定；两次相同输入复跑结果逐字段一致（仅时间戳不同）；全新副本复跑一致；批处理按字符预算自动扩展 `--max-batches` | `evidence/02_assemble_example.txt`；`evidence/08_crosspage_pdf.txt`；`evidence/09_batches.txt`；`DONE.md` 复跑记录 | 满足 |
| 异常处理 3 | 文字层缺失、扫描件模糊、公式表格为图片、参考文献无法解析、原文残缺/语言混杂时能处置 | 缺文件/空文本/扫描件/损坏或非对象 case.json 均 exit 0 且 `status=unable` 并写明原因（CLI 兜底捕获内部异常、写 emergency result、不抛栈）；无译文为 `needs_translation` 并输出 worksheet+batches；缺批次为 `partial` 并列出 missing；`case.glossary` 为 list/非路径类型不再崩溃；不抛栈 | `evidence/04_robustness.txt`；`scripts/pipeline.py:416-432,460-495`；`references/06_robustness.md` | 满足 |

## E. 生态贡献 10 分

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 文档完整性 3 | 使用说明、依赖、输入要求、术语表格式、段号与对齐约定、未译标注规则、限制与维护信息齐全 | SKILL.md/README/RESULTS/DONE + 8 篇 references；含依赖、输入输出契约、术语表格式、段号/对齐、`[UNTRANSLATED]` 规则、限制 | `SKILL.md`；`README.md`；`references/01-08`；`DONE.md` | 满足 |
| 资源可复用性 4 | Skill/脚本/术语表/分段规则/题集与评分表能被别人直接用于新学科文献 | 零第三方依赖脚本、可替换 glossary（tsv/json）、可复用分段与 sentinel 规则、示例 case 与对照脚本；新增 `references/08_reuse_checklist.md`（术语表模板+验收/自评分表+新学科适配步骤）；`selftest.py` 可独立运行 | `scripts/`；`examples/`；`references/02_glossary.md`；`references/08_reuse_checklist.md`；`evidence/07_selftest.txt` | 满足 |
| 分享推广价值 3 | 沉淀可分享的翻译案例、术语资源、核验口径与实践经验 | 提供可运行示例、术语表格式、核验口径、增益协议与真实日志；无公开 GitHub 链接（`GITHUB_URL.txt=N/A`，不编造链接，额外 5 分不主张） | `examples/`；`references/`；`evidence/`；`GITHUB_URL.txt` | 满足 |

## F. 四个重点问题

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 术语稳 | 同一术语在标题/摘要/正文/图注/结论始终同一译名，术语表被真正执行 | 术语 lock 覆盖标题/正文/图注等所有出现位置（`locked[].kinds` 可查），逐段校验；图注中不一致会被点名；示例术语一致率 10/10=1.0；基线 0.6 | `scripts/glossary.py:109-135`；`evidence/02_assemble_example.txt`；`evidence/03_comparison.md` | 满足 |
| 段落全 | 跨页/跨栏/跨章节不漏段、不重复、不错位，段号与原文一一对应 | `P0001…` 稳定编号；真实两页 PDF 跨页段落合并为一段且记首页；40 页/200+ 段长文压力用例：段号唯一且连续、页号保留、完整率 1.0、批数 ≤ 48；示例 completeness=13/13，per-kind 全 1.0 | `scripts/segment.py:110-220`；`evidence/08_crosspage_pdf.txt`；`evidence/11_longdoc.txt`；`evidence/10_integrity_elements.txt` | 满足 |
| 关系准 | 指代、否定与限定、因果让步、数字单位、公式与文献编号与原文一致 | 数字/单位/引用/公式编号 sentinel 保护并核验；LaTeX `\cite{}/\ref{}/\tag{}` 也保护；否定/限定/因果/让步 cue 核验；示例 numbers 20/20、citations 2/2、relations 3/3 (negation/hedge/concession) | `scripts/protect.py`；`scripts/verify.py:88-176`；`evidence/02_assemble_example.txt` | 满足 |
| 可核验 | 每段译文指回原文并说明译法依据，译不准处明确标注而非含混 | 每段 page+char+sentence_spans+basis；`[UNTRANSLATED]`/残留 sentinel 进入 `uncertainty`；`manual_review[]` 定点列明 | `scripts/pipeline.py:505-528`；`scripts/verify.py:185-220`；`examples/expected_output/result.json` | 满足 |

## G. 包结构 / 铁律

| 检查项 | 要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 顶层 SKILL.md | 必须有 | 存在，合法 YAML frontmatter | `SKILL.md:1-14` | 满足 |
| 文件数 / 大小 | ≤50 文本文件、单文件 ≤500KB、总量 ≤2MB、无 `__pycache__`/`*.pyc` | 交付时统计见 `DONE.md`；控制在上限内，清理缓存 | 打包检查命令输出 | 满足 |
| 不编造 | 所有数字来自真实运行 | 每个数字对应 `evidence/` 日志；未测的隐藏案例/基线明确声明未测 | `RESULTS.md` 第 12 节；`references/07_gain_protocol.md` | 满足 |

## 本轮实际修复清单（对应 FEEDBACK 五条）

1. **最危险一条**：翻译由「可选提示」改为 SKILL.md 强制步骤 1–4，并新增 `--batches` /
   `--translations-dir` 真正可执行的分批-回填-装配路径（含 64 请求预算说明）。
2. **完整性五要素**：新增 caption / table_header / table_row / equation 分段与公式编号保护，
   `kind_coverage` 逐类证明产出；示例 PDF 扩为 13 段覆盖五要素。
3. **四个重点问题**：术语稳 1.0（10/10）、段落全 1.0（13/13）、关系准 numbers/citations/
   relations 全 1.0、可核验新增句级 span 与 translation_basis。
4. **使用增益**：新增 `references/07_gain_protocol.md`，写清同输入/同术语表/基线来源/指标算法，
   并声明本地基线不是「已经翻好的官方答案」。
5. **可核验性**：每段译文可指回原文段号+页码+句级字符区间。

## 本轮额外硬化（自查中发现的真实缺陷）

* **请求预算**：贪心分批在大量超长段时会超过 `--max-batches`；已改为逐步放宽
  `effective_chars_per_batch` 直到批数 ≤ 上限，并记录 `request_budget_ok`。
* **LaTeX 源**：多行公式环境不再被拆成 3 段；`\cite{}/\ref{}/\tag{}` 纳入 sentinel。
* **回填容错**：接受 `batch_NN.translations.json` / `batch_NN.json` / 单个
  `translations.json`；忽略 `.todo.json` 模板；JSON `null` 归一为空串（原实现会变成
  字符串 "None" 被当成译文），并新增 `untranslated` 标记与 `untranslated_marked` 审查项。
* **glossary 列表崩溃**：`case.glossary` 为 list 时原实现对 list 调 `os.path.exists`
  抛 `TypeError`；现路径/内联 dict/内联 list 均可，非路径不进文件系统。
* **可选问答**：`case.questions` → `questions[]`，按词面重叠（去停用词）确定性检索
  证据段落/页码，读取 `answers.json`/`--answers`；未答、无匹配、答案含
  `[UNTRANSLATED]` 均进 `uncertainty`。
* **长文实测**：40 页 / 240 段压力用例，段号唯一连续、页号 40/40、完整率 1.0、
  批数 4（≤48），见 `evidence/11_longdoc.txt`。
* **关系核验补全**：新增因果（because/因此…）与让步（however/然而…）cue 核验，
  并剔除「不同/不过」等假否定；基线 relations 由 1.0（误判）修正为 0.6667，
  技能仍 1.0，增益可测（`evidence/03_comparison.md`）。
* **按段落核对数字/引用**：原实现按全文多重集比对，数字被挪到别的段落仍算保留；
  现按段汇总，`per_paragraph_missing` 点名段号，`manual_review` 带 id；
  新增「数字跨段移动」专项自测。
* **重复运行幂等**：新增两次相同输入复跑结果逐字段一致的自测（仅时间戳不同）。
* **格式不认识不崩**：坏 JSON / 非对象 `case.json` → `status=unable` + 原因 + 仍写
  `result.json` + exit 0；`src/reproduce.py` 对任何未预期异常写 emergency result
  并 exit 0，不抛栈（`evidence/04_robustness.txt` 新增两例）。
* **术语跨位置可核验**：`glossary.locked[].kinds` 记录术语出现在 title/heading/
  paragraph/caption/table/equation 的哪些类型；新增「图注里术语不一致会被点名」自测。
* **可复用题集与评分表**：新增 `references/08_reuse_checklist.md`，含术语表模板、
  12 行验收/自评分表（每行对应 `result.json` 字段与阈值）、新学科适配步骤，别人可直接照做。
* **language_pair 修复**：`source_language`+`target_language`（或 `language` 字典）
  现在正确合成 `en->zh`，不再只返回源语言；新增 4 项自测。
* **answers 列表格式 + 越界 id**：`answers.json` 支持 `{Qid:答}`、
  `{"answers":[{id,answer}]}`、顶层列表三种；翻译里出现源文不存在的段号会以
  `stray_id` 进 `manual_review`（防幻觉段）。新增对应自测。
* 自测由 25 项扩到 **94 项**，全部通过（`evidence/07_selftest.txt`）。

## 仍未解决 / 诚实残留风险

* 平台 3 个隐藏案例拿不到，无法在本轮实测其分数；官方增益由平台跑基础 Agent 生成。
* 双栏/复杂排版仍依赖后端（pymupdf/pdfplumber/pdftotext）；内置解析器为启发式。
* 图像表格、数学公式为图片时不会自动 OCR，按设计降级为 `unable` 并提示人工接管。
* 关系核验是 cue 词筛查，不是形式化证明（已写入限制）。
