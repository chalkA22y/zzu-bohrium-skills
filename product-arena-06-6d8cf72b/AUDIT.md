# AUDIT — 逐条自查表（第二轮）

本题：`product-arena-06-6d8cf72b` 文献总结与结构化笔记。
评分细则原文见 `/work/RUBRIC.md`；第一轮复核意见见 `/work/FEEDBACK.md`。
判定只用 **满足 / 部分 / 缺失**。本表所有数字都指到 `evidence/` 里真实运行的原始输出；
代码改动都在第一轮成果上完成，未推倒重来。

判定口径：`满足` = 细则要求的能力已实现且有真实运行证据；`部分/缺失` = 需要继续改。
本轮把第一轮判为"部分"的三处（六要素含前提条件、锚点位置准确抽检、用得上）都改到了满足。

## A. 实际效果（40 分）

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 / 命令输出） | 判定 |
|---|---|---|---|---|
| 任务完成度 15 | 把真实论文变成与章节对应、字段齐备、可继续使用的笔记，而非通读摘要；按题目"回答问题，也给出依据" | 确定性管线对真实 15 页 arXiv 论文输出 26 个按原文顺序的章节笔记 + 六字段卡片；当 case/task 含问题时逐题作答并附 evidence_id+锚点（示例 5 题全答），无依据则记 `question_unanswered`；`--markdown` 另出可读 `notes.md`（卡片/问答/大纲/知识点/图表/核验） | `evidence/real_paper_run.txt`（outline 26 节）；`evidence/reuse.txt`（Q&A 5 题 + notes.md 片段）；`RESULTS.md` 11b/11c；`scripts/papertool.py` answer_questions/render_markdown | 满足 |
| 结果正确性 15 | 论断、数值、变量、方法条件与原文一致；锚点指向真正对应位置 | 每条 quote 都是所引 block 的逐字子串，且 page/section/paragraph/char 偏移全部与 block 一致；真实论文 21/21、示例 18/18 | `scripts/validate.py:44-70`；`evidence/anchor_audit.txt`（example 18/18、twocol 19/19、pdf 20/20，realpaper 21/21 position_ok） | 满足 |
| 结果完整性 5 | 覆盖研究问题、数据、方法（**含让结论成立的前提条件**）、结果、结论、限制 | 六字段全覆盖，另加 `preconditions` 明确记录结论成立的适用范围 | `scripts/papertool.py:50`（字段名）、`:806-820`（preconditions 线索）、`LOC_GATE` `:861`；示例卡片 6/6+preconditions（`evidence/example_run/result.json`） | 满足 |
| 结果可核验性 5 | 每条关键笔记能按锚点回到原文；章节切分与抽取过程可独立复核 | 输出 `extraction.json`（pages/sections/blocks/char offsets），`validate.py` 可独立重开核对；`--spot-check` 供人工复核；`--expect` 对黄金输出做整份回归；图表题注也进入 evidence 一起校验 | `evidence/example_run/extraction.json`；`scripts/validate.py`；`evidence/example_run.txt`（`expect=ok`）；`evidence/real_paper_run.txt` | 满足 |

**六要素逐项数（第一轮意见第 1 条，逐项自查）**：研究问题（Abstract/Introduction 的 "we propose/we investigated"）、数据（participants/N=/dataset）、方法（we recruited/used + controls）、结果（results show/p-value/%）、结论（we conclude/these findings suggest）、限制（limitation/did not/small sample），**前提条件**由 `preconditions` 单独承载（"depends on / only if / in this setting / bundled / cannot be generalized"；中文 前提/依赖/推广）。示例笔记实测七类均有条目：`evidence/example_run/result.json`。

## B. 使用增益（25 分）

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 质量增益 15 | 相同论文、相同解析与条件下，加载后笔记的结构性与可靠性优于基础 Agent | 同一示例、同一 `extraction.json` 下：distinct_field_ratio 0.167→1.0、section_alignment 0→1.0、anchor_verified_rate 0→1.0、traceable_claims 0→1.0 | `evidence/comparison.json`、`evidence/comparison_pdf.json` | 满足 |
| 效率增益 5 | 减少整理耗时、人工补写、返工与重试 | 单命令确定性管线：示例 0.094 s、15 页真实论文 0.613 s，**0 次模型请求** | `RESULTS.md:141`（`time.time()` 实测）；`evidence/example_run.txt` 退出码 0 | 满足 |
| 增益可验证性 5 | 用同论文集合、同解析方式、同预算的公平对照证明改善 | 指标公式在 `references/evaluation.md` 明确；`baseline.py` 与 skill 用同一输入、同一 extracted text；在示例、2 页 PDF、**15 页真实论文**三种输入上复跑同一对照 | `scripts/baseline.py`、`scripts/score_notes.py`、`evidence/comparison.json`（含 `real_paper` 键）、`evidence/comparison_pdf.json` | 满足 |

对照说明（不夸大）：`baseline.py` 是**确定性代理基线**，不是平台官方白板 Agent；平台会自行跑官方对照。本包只把结构性增量在离线可复现地量化，`GITHUB_URL.txt=N/A` 未编造链接。

## C. 创新增益（15 分）

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 新增能力 5 | 形成基线不具备的章节对齐、字段化、锚点回链、可检索笔记能力 | 章节对齐 outline、七字段卡片、逐字锚点、`query.py --result` 可检索笔记 | `scripts/query.py:33-68`、`evidence/reuse.txt` | 满足 |
| 方法改进 5 | 章节切分、字段抽取、知识点归并、锚点校验有实质改进 | 双栏按 bbox 重排；`pdftotext` 去 `-layout`；负向线索排除枚举误命中；`LOC_GATE` 按章节约束字段（空则回退保完整）；**跨字段去重 + 题注隔离**；中英文句子切分；锚点位置校验 | `scripts/papertool.py`（extract_field/used_keys/_sentence_records）、`scripts/validate.py` | 满足 |
| 创新证据 5 | 证明相对已有摘要方案的边界与价值 | 与通用摘要代理的同一输入对照显示：代理 six fields 文本完全相同、0 锚点；本技能字段互异、20 锚点全可回链 | `evidence/comparison.json`、`evidence/reuse.txt` | 满足 |

## D. 可靠体验（10 分）

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 调用与易用性 3 | Agent 能正确触发，用户能按说明完成一次"给论文、出笔记" | `SKILL.md` 给出标准路径 `/skills/weekly-skill/src/reproduce.py`（默认 `/input`→`/app/output`）与验证命令；平台路径无参数运行实测通过 | `SKILL.md:19-51`、`evidence/platform_sim.txt`（无参数、外部 cwd、`/app/output/result.json`，退出码 0，重跑结果完全一致） | 满足 |
| 运行稳定性 4 | 不同论文类型、篇幅、重复运行下持续产出可用笔记 | md / PDF / DOCX / HTML / TXT 全部实测成功；2 页 PDF、15 页双栏 PDF、61 kB 长文、中文论文均退出码 0；重复运行 `result.json` 逐字节一致 | `evidence/platform_sim.txt`（deterministic_rerun_equal=True）、`evidence/robustness_extra.txt`（HTML 18/18、TXT 20/20）、`evidence/degrade_*.log` | 满足 |
| 异常处理 3 | 缺文件、空文本、扫描件、格式不认识、加密/受限、双栏错序、超长文、非中文，以及图表公式缺失都要有识别与处置，exit 0 | 空目录→unable/runtime；空白与损坏 PDF→unable/low_text（提示 OCR）；AES-256 加密→unable/**encrypted**；**不支持格式→unable/success+unsupported_format**；**仅有 task.md 时明确指出无材料而非把任务当论文**；**坏 case.json 仍能出笔记并记录解析错误**；双栏→正确列序；超长→分块；中文（UTF-8 与 GB18030 非 UTF-8）/HTML/TXT→成功；**图表缺题注→missing_figures_tables**；**公式引用→formula_not_parsed** | `evidence/degrade_*.log`、`evidence/robustness_extra.txt`、`evidence/real_paper_run.txt` | 满足 |

## E. 生态贡献（10 分）

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 文档完整性 3 | 使用说明、字段字典、锚点格式、依赖、示例、适用范围与维护信息齐全 | `README.md`（快速开始/依赖/适用范围/**Maintenance**）、`SKILL.md`、`references/output_schema.md`（字段字典+不确定性种类）、`method.md`、`robustness.md`、`evaluation.md`；`arm_manifest.json` 也有 `maintenance` 块 | `README.md` Maintenance 节、`arm_manifest.json`、`references/output_schema.md` | 满足 |
| 资源可复用性 4 | Skill 本体、脚本、字段模板、题集、解析配置与示例笔记可被他人复用 | 6 个可复用脚本、`arm_manifest.json` 机器可读清单、示例案例、`--compare` 多论文对照 | `README.md:52-71`、`arm_manifest.json`、`evidence/reuse.txt` | 满足 |
| 分享推广价值 3 | 沉淀可分享的论文案例、笔记模板、Benchmark 与真实使用经验 | 合成示例 + 真实 arXiv 案例日志 + 代理基线 Benchmark + **黄金输出回归**（`--expect`）+ 异常处置经验，全部有原始输出 | `evidence/real_paper_run.txt`、`evidence/comparison.json`、`evidence/example_run.txt`（expect=ok）、`RESULTS.md` | 满足 |

## F. 重点问题（四项）与突破方向

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 对得上 | 笔记骨架与论文自身章节和论证顺序一致，不套通用模板 | outline 直接来自检测到的原文标题，顺序一致，并用 `number`/`level`/`parent_id` 保留章节承接（3→3.2→3.2.1） | 真实论文 outline 层级：S06/S07 level2 parent S05、S08–S10 level3 parent S07（`evidence/real_paper_run.txt`）；示例 9 节顺序（`evidence/example_run/result.json`） | 满足 |
| 留得住 | 研究问题、数据、方法条件、主要发现、局限及其前提都被记录 | 六字段 + `preconditions` | `evidence/example_run/result.json`、`evidence/real_paper_run.txt`（fields 计数） | 满足 |
| 找得回 | 每条关键笔记指向具体章节/段落/页码/图表 | 锚点含 section/section_id/page/paragraph/block_id/quote/char_start/char_end，并做位置校验 | `evidence/anchor_audit.txt`；`SKILL.md:106-112` | 满足 |
| 用得上 | 笔记可检索、可比较、可继续加工 | `query.py --result` 检索卡片/知识点/大纲；`score_notes.py --compare` 并排比较多篇 | `evidence/reuse.txt` | 满足 |
| 章节总结 / 论文卡片 / 知识点提取 / 来源保留 / 结果复核与复用 | 五个突破方向 | 章节总结=带层级的 outline；论文卡片=六字段+preconditions；知识点=abbreviations+terms（正文、去重后真实论文 8 条）；来源保留=锚点（含图表题注）；复核复用=`validate`（机器判定）+`compare`/`query`，并在 `verification` 中**明确哪些字段机器可判定、哪些必须人工确认** | `evidence/real_paper_run.txt`（8 知识点、5 图表题注、verification 4+3 条）、`evidence/reuse.txt`；`references/output_schema.md` | 满足 |

## G. 锚点准确性抽检（第一轮意见第 2 条）

`命中数≠准确`。除逐字校验外，本轮增加**位置一致性校验**（page/section/section_id/paragraph 必须等于所引 block；`global_text[char_start:char_end]` 必须等于 quote），并抽样人工回读。示例 6 条抽检（`evidence/anchor_audit.txt`）：

| 锚点 | 字段 | 标注位置 | quote（回读确认） | 判定 |
|---|---|---|---|---|
| E001 | research_question | p1 §Abstract ¶1 | "We investigated whether a structured note-taking intervention..." 确在 Abstract | 正确 |
| E004 | data | p1 §2 Materials and Methods ¶1 | "Participants were randomly assigned to the intervention (n = 60)..." 确在 Methods | 正确 |
| E007 | methods | p1 §2 Materials and Methods ¶1 | "We recruited 120 graduate students from a single university..." 确在 Methods | 正确 |
| E010 | findings | p1 §3 Results ¶1 | 结果句确在 Results block | 正确 |
| E013 | conclusions | p1 §Abstract ¶1 | "These findings suggest that structured templates..." 确在 Abstract 结论句 | 正确 |
| E016 | limitations | p1 §5 Limitations ¶1 | "This study has several limitations." 确在 Limitations | 正确 |

真实 15 页论文 6 条抽检（`evidence/anchor_audit.txt`）：

| 锚点 | 字段 | 标注位置 | quote（回读确认） | 判定 |
|---|---|---|---|---|
| E001 | research_question | p1 §Abstract ¶1 | "We propose a new simple network architecture, the Transformer..." 确在 Abstract | 正确 |
| E004 | data | p7 §5.1 ¶1 | "For English-French, we used ... WMT 2014 English-French dataset consisting of 36M sentences..." 确为数据集句 | 正确 |
| E007 | methods | p9 §6.3 ¶1 | "We performed only a small number of experiments to select the dropout..." 确在方法细节处 | 正确 |
| E010 | findings | p1 §Abstract ¶1 | "Experiments on two machine translation tasks show these models..." 确在 Abstract | 正确 |
| E013 | limitations | p7 §4 ¶3 | "We plan to investigate this approach further in future work." 确在未来工作句 | 正确 |
| E016 | preconditions | p9 §6.3 ¶1 | "This task presents specific challenges: the output is subject to strong structural constraints..." 确为适用条件 | 正确 |

另外 5 条图表题注锚点（E019–E023，Figure 1、Table 1–4）经 `validate.py` 逐字+位置校验通过。

真实论文抽检发现并修复了多处**语义错位**：(1) 第一轮把 §3.5 的 "we hypothesized it would allow..." 当作研究问题，加入 `LOC_GATE` 后改由 Abstract/Introduction 的 "We propose ... the Transformer" 提供；(2) limitations 曾把 "generalizes well" 的正面结论当成局限，加入负向线索后改为真正的 future-work 句；(3) data 曾把 "N = 6 identical layers"（层数）当作样本、methods 曾把 "achieves 28.4 BLEU"（结果）当作方法，加入负向线索后改为 WMT 数据集句与方法句。字段相关性仍可能在边界样例上出错，因此 `verification` 明确把"相关性"标为人工确认项。

## H. 包结构约束（第二轮第 6 条）

| 约束 | 要求 | 实测 | 判定 |
|---|---|---|---|
| 文件数 | ≤ 50 | 50（含本 `AUDIT.md`） | 满足 |
| 单文件 | ≤ 500 KB | 最大 `scripts/papertool.py` ≈ 79 KB | 满足 |
| 总量 | ≤ 2 MB | ≈ 555 KB | 满足 |
| 顶层 `SKILL.md` | 必须有 | 存在 | 满足 |
| 缓存残留 | 无 `__pycache__` / `*.pyc` | 已清理 | 满足 |

## 遗留限制（如实记录，非评分点缺项）

1. 拿不到平台 3 个隐藏案例与官方白板 Agent 分数；本包只提供同输入、同解析的离线代理对照（`comparison.json`）。
2. 未内置 OCR：扫描件返回 `unable` 并提示先 OCR，不臆造正文。
3. 字段抽取是线索词+位置先验的**高召回骨架**，非专家级阅读；每条结论都带锚点供人工复核。
4. 图表/公式内容未结构化解析，仅其周边文本可用。
5. 未提供公开仓库，`GITHUB_URL.txt` 为 `N/A`，未编造链接。
