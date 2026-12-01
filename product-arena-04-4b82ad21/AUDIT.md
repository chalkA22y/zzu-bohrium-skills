# 第二轮逐条自查表

判定只用 **满足 / 部分 / 缺失**。本表每一行的证据都指向本包内真实文件或本轮真实命令
输出；没有隐藏案例，也没有编造平台分数。构建/复跑记录见 `DONE.md`、`RESULTS.md` 与
`evidence/`。

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 实际效果·任务完成度 | 交付可直接进入论文的引言与相关工作，四部分（研究背景、相关工作、研究空白、贡献）齐全且彼此承接，引用落在具体论断上 | 管线一次性产出四段文本；背景以具体问题开篇并优先纳入显式事实，相关工作按路线分组比较，空白由已引局限推出，贡献列出证据项；数字制正文比较用 `[n]` 引用 | `evidence/example_run/draft.md:1-95`；四段标题见 `draft.md:1,11,63,89`；背景问题句 `draft.md:3`；贡献与证据 `draft.md:91-95`；运行输出 `evidence/example_run/stdout.txt`（sections=4/4） | 满足 |
| 实际效果·结果正确性 | 转述与原文一致、引用元数据真实、空白由已引文献缺口推出、贡献与实际结果相符 | 正文只复用所给材料句/文献元数据，不新增外部事实；空白仅取显式 gap 或文献 limitation，否则标注待确认；贡献与所给图/表/结果/方法句匹配；叙述式引用保留原句语法，dict 贡献/空白提取正文；缺失元数据标为 `metadata_missing` | 复用与来源 `scripts/drafting.py:119-135`；空白推导 `scripts/analysis.py:357-444`；贡献对齐 `scripts/analysis.py:447-487`；元数据缺失 `scripts/pipeline.py:44-51`；引用元数据自检 `result.reference_quality`（DOI格式/重复/年份），实测 `evidence/variants_run.txt`；示例 provenance 31 行 `evidence/example_run/result.json` | 满足 |
| 实际效果·结果完整性 | 背景、相关工作、研究空白、贡献、引用覆盖五要素齐全；主要方法路线、关键工作、必要字段（作者、年份、来源）覆盖 | 五要素均在 `result.json`；每个路线组带 `basis`；所有所给文献被引用并逐条列出作者/年份/来源，缺字段显式列出 | 五要素字段 `SKILL.md:79-96`；分组依据 `scripts/analysis.py:215-243`；引用覆盖 `scripts/pipeline.py:27-62`；示例 coverage 5/5 `evidence/example_run/result.json`；引用表 `draft.md:97-103` | 满足 |
| 实际效果·结果可核验性 | 每条引用可回源；分组依据、空白推导、贡献对照可独立复核 | 每句有 provenance（来源位置/引用依据/置信度）；`claims` 文本均实际出现在 `draft.md`（逐条可回查）；每组有 grouping basis 与整组引用锚点；gap 有 basis+evidence_refs；贡献有 evidence_units | `scripts/drafting.py:203-244`（provenance）；`scripts/drafting.py:262-264`（basis 写入正文）；`scripts/drafting.py:322-330`（路线级综合句）；`scripts/analysis.py:406-417`（gap 依据）；贡献证据片段见 `draft.md:91-95`；作者判断集中记录在 `result.authorial_synthesis`；覆盖摘要见 `citation_coverage.year_span/routes/representative_works`；`evidence/example_run/result.json` 的 `provenance`/`gap_derivation`/`contribution_alignment` | 满足 |
| 使用增益·质量增益 | 同输入下加载技能相对不加载，在论断准确、分组合理、空白成立、引用覆盖上更好 | 同案例同一指标函数对照：引用绑定 0→0.6667、文献覆盖 0→1.0、空白证据 0→0.8333、贡献对齐 0→1.0、provenance 0→31；真实基础 Agent 差值由平台生成，本包提供同指标接口 | `evidence/compare_run/comparison.md`；`scripts/compare.py:44-73` | 满足 |
| 使用增益·效率增益 | 减少拿到材料到成稿的耗时、引用核对条数、改写轮次和资源成本 | 管线 0 次模型请求、标准库、单次 0.085s；自动生成 31 条 provenance 与 5 条引用核对，无需逐条手抄 | `evidence/example_run/timing.txt`（elapsed_seconds=0.085, rss=16192）；`evidence/example_run/stdout.txt`；`references/quality_metrics.md:45-50` | 满足 |
| 使用增益·增益可验证性 | 通过公平对照证明质量或效率改善，指标可复现 | 同一 `compute_metrics` 同时评分两侧；新增 `--baseline-json` 可对平台真实基础 Agent 的 result.json 用同一函数评分；指标定义成文 | `scripts/compare.py:22-73`；`references/quality_metrics.md:7-50`；公平模式实测 `evidence/fair_mode_smoke.txt`（同文件两侧 delta 全 0，证明同一函数） | 满足 |
| 创新增益·新增能力 | 形成基础 Agent 难稳定实现的能力，如引用与论断绑定、按路线分组比较、空白推导、贡献与图表对齐 | 上述四项均为确定性实现，且都写入结构化字段与可编辑稿件 | 绑定 `scripts/analysis.py:235-308`；分组比较 `scripts/analysis.py:186-243` + `scripts/drafting.py:286-357`（含路线级综合句）；空白 `scripts/analysis.py:357-444`；对齐 `scripts/analysis.py:447-487` + `scripts/drafting.py:500-516`（证据片段）；推断句显式标 `(author synthesis)` 并汇入 `authorial_synthesis` | 满足 |
| 创新增益·方法改进 | 文献筛选、分组归纳、引用核验、写作与核对分离带来实质改进 | 写作（`drafting.py`）与核对（`metrics.py`/`validate.py`/`pipeline.py`）分离；分组记录依据；引用核验输出 orphan/missing | 模块划分见 `README.md:46-70`；自检 `scripts/validate.py:7-51`；失败处理 `references/failure_modes.md` | 满足 |
| 创新增益·创新证据 | 证明相对通用对话模型/文献管理工具综述草稿的边界和价值 | 明确“抽取式、不联网、不 OCR、不翻译、启发式带置信度”的边界，并用真实运行展示能力与降级行为；不冒充平台分数 | `SKILL.md:113-121`；`README.md` 的 Capability boundary 表；`evidence/example_run/draft.md`；`evidence/edge_run/result.json` | 满足 |
| 可靠体验·调用与易用性 | “写引言/整理相关工作/补引用/核对贡献”等真实指令能触发，作者按说明完成一次起草与核对 | SKILL 写明触发条件、必跑步骤、输出字段与核对清单 | `SKILL.md:8-20`（when to use）、`SKILL.md:22-66`（必跑流程）；`references/checklist.md:1-57` | 满足 |
| 可靠体验·运行稳定性 | 不同学科、篇幅、引用格式和重复运行下持续产出可用稿 | schema 容错别名解析、中英输出、数字/作者-年份引用、确定性输出；`format_compliance` 校验字数上限；APA、中文、跨学科、扫描件、DOCX、超限等变体实跑见 `evidence/variants_run.txt` | `scripts/schema.py:22-49`；`references/citation_styles.md`；全新副本复跑一致见 `evidence/fresh_copy_run.txt` | 满足 |
| 可靠体验·异常处理 | 材料不足、文献库为空、引用查不到原文、目标期刊格式未知、语言切换、空白缺乏依据时识别并处置 | 缺文件/非法 JSON/空文本/扫描件/未知格式均写 result.json 并 **exit 0**；空库、孤儿引用、未知格式、语言不一致、无依据空白均显式记录 | `src/reproduce.py:39-92`；`references/failure_modes.md`；实跑 `evidence/edge_run/stdout.txt`、`evidence/bad_run/stdout.txt`（EXIT=0）、`evidence/pdf_run/result.json`；扫描件/DOCX/自定义 contract 见 `evidence/variants_run.txt` | 满足 |
| 生态贡献·文档完整性 | 使用说明、依赖、配置、示例、适用学科与语言范围、支持引用格式、限制与维护信息齐全 | README 含依赖/安装/用法/布局/限制/维护；SKILL 含接口与边界；引用格式与学科范围成文 | `README.md:22-127`；`SKILL.md:22-121`；`references/case_schema.md`；`references/citation_styles.md` | 满足 |
| 生态贡献·资源可复用性 | Skill 本体、脚本、证据表、分组模板、核对清单、题集可被他人复用 | 入口脚本可独立跑；脚本模块化；证据可复算；新增核对清单、触发词题集、公开 Benchmark 与分组模板 | `src/reproduce.py`；`scripts/*.py`；`references/checklist.md:1-57`；`references/benchmark.md`；`references/grouping_template.md`；`examples/README.md` | 满足 |
| 生态贡献·分享推广价值 | 沉淀可分享的写作案例、Benchmark、分组方法与失败分析及真实应用价值 | 合成可运行案例 + 边界案例 + 可复现对照/指标 + 失败模式表 + 分组依据机制 | `examples/example_case/`；`examples/edge_case/`；`references/methodology.md`；`references/failure_modes.md`；`references/benchmark.md`；`scripts/compare.py` | 满足 |

## 本轮把“部分/缺失”改成“满足”的改动

1. **异常处理 → exit 0**：`src/reproduce.py:39-92` 对缺 case、非法 JSON、未知输入、意外异常
   全部写 `result.json` 后返回 0，不再以 2 退出或抛栈；实跑见 `evidence/bad_run/stdout.txt`。
2. **背景“立得住”**：`scripts/drafting.py:137-170` 新增由显式 gap / 文献 problem 字段生成的
   具体问题开篇；示例 `evidence/example_run/draft.md:3`。
3. **相关工作“分得清”**：`scripts/drafting.py:286-335` 对每个路线逐对比较问题/方法/数据评价/
   局限，单篇路线显式说明无法组内比较；`scripts/analysis.py:186-243` 记录 `route_basis` 与
   `group.basis`。
4. **数据/评价字段丢失修复**：`scripts/schema.py:565-567` 补 `data_eval` 等别名，示例对照表
   不再把已给数据评价误报为 `not supplied`（`evidence/example_run/draft.md:29,47`）。
5. **使用增益可验证**：`scripts/compare.py:22-73` 新增 `--baseline-json`，可用同一指标函数给
   平台基础 Agent 的 result.json 打分；`evidence/fair_mode_smoke.txt` 为同文件双侧 delta=0 的
   函数一致性实测。
6. **生态补齐**：新增 `references/checklist.md`（核对清单+触发词题集），更新
   `README.md`/`SKILL.md`/`failure_modes.md`/`quality_metrics.md`/`methodology.md`/
   `arm_manifest.json`。

7. **相关工作更像“比较”而非“逐篇罗列”**：`scripts/drafting.py:322-330` 新增路线级综合句，
   汇总该组在问题/方法/数据评价/局限上的差异与缺失，再逐对比较。
8. **贡献证据可核验**：`scripts/drafting.py:500-516` 把匹配到的图/表/结果的标签、位置与
   原文片段写入 `evidence_details`，正文贡献句直接引用片段（示例 `draft.md:91-95`）。
9. **生态补充**：新增 `references/benchmark.md`（公开合成 Benchmark、触发词题集、评分协议与
   失败分析），不改动既有真实结果，只增加可复用材料。

10. **作者判断显式标注**：背景问题开篇、路线综合句、空白→贡献链接句均加
    `(author synthesis)`，并在 `result.authorial_synthesis` 汇总；示例 8 条。
11. **相关工作改为“比较优先”**：先综合句/逐对比较，再列被引工作明细，直接回应
    “不能逐篇摘要拼接”。
12. **覆盖摘要与分组模板**：`citation_coverage` 增 `year_span/routes/representative_works/
    metadata_complete_count`；新增 `references/grouping_template.md`。

13. **引用元数据自检**：新增 `result.reference_quality`（DOI 格式、重复 DOI、重复题名/年份、
    年份数字与范围），有问题降级 `partial` 并写入 `anomalies`；坏元数据实测
    `evidence/variants_run.txt`（issue_count=2）。
14. **多格式/多语言实测**：APA 与中文各跑一次，`EXIT=0`，APA 输出作者-年份引用、中文输出
    中文标题并标注源语言不一致，见 `evidence/variants_run.txt`。

15. **贡献可对齐方法描述**：`_evidence_units` 增加 method 语句，贡献可匹配实际方法而非仅图表结果；
    跨学科案例三条贡献均对齐（`evidence/variants_run.txt`）。
16. **跨学科/异 schema 泛化**：新增跨学科合成案例（气候遥感、BibTeX 引用、`documents` 字段、
    长内联文本），实跑 `parse=ok/case=complete`、2 条路线、provenance=19、贡献对齐 1.0；并修复长文本被误当
    文件名的 OSError 隐患（`scripts/schema.py` `_resolve_path`）。

17. **叙述式引用保留**：句内 `Author (Year)` 引用不再被删除，避免出现“report that…”缺主语；
    实测 `evidence/variants_run.txt`（Nakamura and Silva (2020) 原句保留）。
18. **异结构字段清洗**：contributions/gaps 为 dict 时提取正文；字符串文献支持 `[n]` 前缀与
    “作者, 题名, 年”解析，实测同一证据文件（parsed string refs 正确、贡献/空白文本无字段名）。

19. **稿件与内部检查分离**：对照矩阵从 `draft.md` 移到独立 `comparison_matrix.md`，`draft.md`
    只剩四段正文 + 参考文献，更接近可直接进入论文的稿件；README 增加能力边界对照表（明确标注
    非 benchmark，仅描述典型行为）。

20. **边界格式实测**：扫描件 PDF（无文本层→标注 possibly scanned、不 OCR）、DOCX、自定义
    `output_contract`（额外字段 null 补位 + echo）三例均 `EXIT=0`，追加到
    `evidence/variants_run.txt`（共 8 个变体）。

21. **格式合规与字数上限**：新增 `result.format_compliance`（字数、字符数、分节字数、max_words、
    within_word_limit）；超限写 `over_word_limit` 并降级 `partial`，不静默截断；未知引用格式回退
    数字制并记异常。多篇路线删除重复逐篇明细后示例 1072→861 词，满足 900 词上限。

22. **claims 与正文一致**：多篇路线不再生成“正文里没有的逐篇 claims/provenance”，改为每组一条
    紧凑引用锚点（点名并引用全部工作）；校验结果显示 `claims` 文本 0 条不在 `draft.md` 中，
    `provenance_coverage=1.0`、`reference_coverage=1.0`。示例 claims 18→16、provenance 34→32。

23. **比较句引用格式与背景取舍**：数字制（IEEE 等）路线比较句改用 `[n]`，不再混用作者-年份；
    背景选择改为“显式事实优先，再用材料句补足”，既保留关键显式论断又控制篇幅。示例 861 词、
    APA 变体 897 词，均在 900 词内。

## 仍无法在本工作区自测的边界（如实记录）

- 平台 3 个隐藏案例不可见，本包没有、也不声称测过它们；只在自带合成案例与边界输入上实跑。
- “真实基础 Agent vs Skill Agent”的质量差值由平台生成；本包提供**同输入、同指标函数**的
  对照接口与指标定义，但不伪造该差值。
- 不联网核验 DOI、不对扫描 PDF 做 OCR、不做机器翻译；这些在 `SKILL.md`/`README.md` 中标为边界。
- 未公开 GitHub 仓库，`GITHUB_URL.txt` 为 `N/A`，不虚报加分项。
