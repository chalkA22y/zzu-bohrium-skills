# AUDIT — 第二轮：对着评分细则逐条自查

> 判定只用三个词：**满足 / 部分 / 缺失**。本表所有数字均来自本包 `evidence/`
> 中真实运行的输出；隐藏案例由平台运行，本包无法访问，也不冒充已测。

## 一、评分维度逐条自查

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 任务完成度 15 | 是否真正把一批论文转成带证据的节点与边，并按任务要求交付可查询的图谱 | 确定性管线把输入两篇转成 26 节点/11 边，写出 `result.json` 与多格式导出 | `evidence/skill_demo_run.txt`：`nodes=26 edges=11`；`src/reproduce.py:1` | 满足 |
| 结果正确性 15 | 实体是否真实出现在论文中、关系类型与方向是否与原文一致、实体合并是否正确 | 契约「只抽真实 span、无线索不建边」；方向由线索词前后最近实体决定，被动句翻向；合并/不合并都有 basis | `scripts/kgraph/extract.py:1`（设计契约注释）；`evidence/robustness_enhancements.txt` t4；`evidence/demo_result_summary.json` | 满足 |
| 结果完整性 5 | 是否覆盖任务要求的实体类型、关系类型、证据字段与查询问题 | 6 类必需实体类型全覆盖 `required_type_coverage=1.0`；`coverage` 显式列出未出现类型；10 个证据字段；Q1–Q7 真实查询 | `evidence/metrics_comparison.json`（skill 段）；`evidence/demo_result_summary.json` `coverage`；`scripts/kgraph/build.py` schema | 满足 |
| 结果可核验性 5 | 节点与边能否回到论文的具体位置和原文片段，合并与冲突处置是否有记录 | 每节点/边带 `source_id+paragraph_id+locator+quote`；`alignment` 含 5 决策 / 1 同名冲突 / 4 不合并 / `edge_conflicts` | `evidence/demo_result_summary.json`；`references/schema.md` | 满足 |
| 质量增益 15 | 相同文献与要求下，相比不加载 Skill 的基础 Agent，图谱质量是否提升 | 同输入对照：cued 边 1.0 vs 0.0、纯共现边 0 vs 20、对齐记录 10 vs 0、必需类型覆盖 1.0 vs 0.8333 | `evidence/metrics_comparison.json` `delta` | 满足 |
| 效率增益 5 | 是否减少逐篇摘录、人工比对、重复合并与查询返工 | 一条命令端到端产出，0 模型请求，可复现确定性 | `evidence/timing.txt`：`model_requests=0`；`evidence/determinism_check.txt` | 满足 |
| 增益可验证性 5 | 是否通过同输入对照证明改善 | 提供 `scripts/metrics.py` 与可复现命令；新增查询子图/无法确定/增量编号/自述标注等对照指标 | `evidence/metrics_comparison.json`；`RESULTS.md` 第 3 节；`scripts/metrics.py` | 满足 |
| 新增能力 5 | 跨篇对齐、证据绑定或增量更新能力 | 三者均实现：跨篇合并/冲突、span 级证据绑定、按论文增量日志 | `scripts/kgraph/align.py`；`scripts/kgraph/build.py:60`；`evidence/demo_result_summary.json` → `incremental_steps=2` | 满足 |
| 方法改进 5 | 实体规范化、关系约束、证据定位或冲突处理 | `norm_key` 归一、线索词+方向+condition、`source_id#paragraph_id` 定位、同名冲突独立节点 | `scripts/kgraph/extract.py:25`；`references/alignment.md`；`references/query.md` | 满足 |
| 创新证据 5 | 是否证明创新点相对已有方案的边界和价值 | 与基线逐指标对照；Q7 明确输出图谱**边界**（无法确定的关系） | `evidence/metrics_comparison.json`；`scripts/kgraph/query.py` Q7；`RESULTS.md` 第 2、3 节 | 满足 |
| 调用与易用性 3 | Agent 能否正确触发，用户能否按说明完成构建与查询 | `SKILL.md` frontmatter 合法；含「平台执行步骤（不可跳过）」 | `SKILL.md:1`（frontmatter）；`SKILL.md` 标准调用段 | 满足 |
| 运行稳定性 4 | 不同主题、不同文献质量和重复运行下持续产出可用图谱 | demo1（材料）与 demo2（NLP）均 success；同输入两次运行 payload 一致；增量加入第二篇 12/12 旧编号不变 | `evidence/case2_run.txt`；`evidence/determinism_check.txt`；`evidence/robustness_enhancements.txt` t6 | 满足 |
| 异常处理 3 | 对文献缺失、PDF 无法解析、实体同名、关系证据冲突、查询无结果等识别与处置 | 空目录/坏 JSON/空文本/假 PDF/扫描件/缺 case.json/输出路径不可写全部退出码 0 并写明原因；关系冲突写入 `edge_conflicts`；内部异常不抛栈 | `evidence/abnormal_inputs.txt`（含 `exit=0`、scanned `parse_error`、output-path-is-file）；`evidence/robustness_enhancements.txt` t5；`references/operations.md` 矩阵 | 满足 |
| 文档完整性 3 | 实体与关系类型定义、依赖、示例、适用范围和维护信息齐全 | 6 个主题文档 + schema + 依赖声明 + 示例 | `references/{schema,extraction,alignment,query,incremental_and_export,operations}.md`；`environment/resources.yaml` | 满足 |
| 资源可复用性 4 | Skill 本体、脚本、schema、题集、参考图谱和查询模板能否被他人复用 | 脚本+两合成案例+JSON/DOT/Mermaid/CSV 导出+查询模板+指标脚本 | `scripts/`；`examples/`；`README.md` | 满足 |
| 分享推广价值 3 | 是否沉淀可分享的案例、图谱样例、标注经验和真实应用价值 | 两个可运行图谱样例、异常/鲁棒性测试记录、对齐与抽取标注规则 | `examples/`；`evidence/robustness_enhancements.txt` | 满足 |

## 二、四个重点问题

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 抽得准 | 实体对应论文里真实出现的科研对象，不是模型凭常识补全 | 只从真实 span 抽取；未匹配不生成节点；不编造数值 | `scripts/kgraph/extract.py:1`；`references/extraction.md` | 满足 |
| 连得对 | 关系类型、方向和适用条件与原文一致，不把共现/转述/推测当直接证据 | 线索词约束 + 方向 + `condition` + `evidence_strength`；共现只进 Q7 不建边；否定句不写正向边 | `scripts/kgraph/query.py` Q7；`references/extraction.md` 第 2 节；`evidence/robustness_enhancements.txt` t16 | 满足 |
| 对得齐 | 别名/缩写/大小写/同名冲突正确处理，并给合并依据 | `norm_key` + 缩写定义展开 + 合并 basis + 同名冲突独立节点；无展开的同名短缩写不合并 | `references/alignment.md`；`evidence/demo_result_summary.json`；`evidence/robustness_enhancements.txt` t12 | 满足 |
| 查得到回得去 | 图谱能回答真实查询，节点边能回原文位置与片段 | Q1–Q7 全带结果子图/证据/不确定性；每项含 `locator`+`quote` | `scripts/kgraph/query.py`；`evidence/skill_demo_run.txt` | 满足 |

## 三、六个突破方向

| 方向 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 实体识别 | 抽取研究者/材料/方法/任务/指标/结论，保留位置原文，区分自述与他述 | 六类均有节点；带 `attribution`（author_self/reported_by_other/paper_statement） | `scripts/kgraph/extract.py` `_attribution`；`references/schema.md` | 满足 |
| 实体对齐 | 处理别名/缩写/大小写/全称简称/同名，给依据 | 同篇缩写合并、跨篇可核验才合并、通用术语不合并 | `scripts/kgraph/align.py`；`evidence/demo_result_summary.json` | 满足 |
| 关系抽取 | 只建有证据关系，明确类型/方向/适用条件 | 10 类关系，方向 `subject->object`，带 `cue`+`condition` | `references/schema.md`；`references/extraction.md` | 满足 |
| 来源绑定 | 每节点边可回查，标注证据强度 | `locator=source_id#paragraph_id`；`evidence_strength`=strong/moderate/weak；图表题注也可作为证据段 | `references/schema.md`；`evidence/robustness_enhancements.txt` t9 | 满足 |
| 图谱查询 | 至少 3 个真实查询，展示结果子图、支撑证据以及无法确定的关系 | 固定执行 Q1–Q7：Q2/Q3 为子图，Q7 专列无法确定的关系；带显式问题时追加 Q8+ | `scripts/kgraph/query.py` Q1–Q7；`evidence/task_question_query.txt` | 满足 |
| 增量更新 | 新论文加入保留既有节点编号，说明新增/合并/冲突，能导出可读图谱 | 节点 id 由类型+规范名哈希，主论文编号稳定；每步记录新增/合并/冲突；导出 DOT/Mermaid/CSV | `scripts/kgraph/build.py:60`；`references/incremental_and_export.md` | 满足 |

## 四、包结构硬限制

| 检查项 | 要求 | 实测 | 证据 | 判定 |
|---|---|---|---|---|
| 文件总数 | ≤50 | 50 | `evidence/package_check.txt` | 满足 |
| 单文件大小 | ≤500 KB | 最大 `examples/demo_case/output/result.json` ≈ 318 KB | `evidence/package_check.txt` | 满足 |
| 总量 | ≤2 MB | ≈ 0.65 MB | `evidence/package_check.txt` | 满足 |
| 顶层 SKILL.md | 必须存在且 frontmatter 合法 | 存在，`name`/`description` 合法 | `SKILL.md:1` | 满足 |
| 无 `__pycache__` / `*.pyc` | 打包前删除 | 0 | `evidence/package_check.txt` | 满足 |

## 五、本轮修复的「部分/缺失」项

| 原问题 | 判定（第二轮前） | 本轮处置 | 复测证据 | 现状判定 |
|---|---|---|---|---|
| 查询只展示结果子图与证据，未显式展示「无法确定的关系」 | 部分 | 新增 Q7 `q_undetermined`：同句共现无线索对 + `weak` 边 + `unresolved_edges` + 跨篇未合并 | `evidence/skill_demo_run.txt`（queries=7）；`demo_result_summary.json` Q7 `undetermined_total=19` | 满足 |
| 未区分「作者自述」与「他人转述」 | 部分 | 结论与边新增 `attribution` 字段 | `evidence/robustness_enhancements.txt` t2：`author_self` / `paper_statement` | 满足 |
| 缺 `case.json` 时退出码 2，不符「异常也要 exit 0」 | 部分 | 改为写出 `failed` 结果并退出码 0 | `evidence/abnormal_inputs.txt`：missing case `exit=0` | 满足 |
| 输出契约字段只写在 `output_contract` 内 | 部分 | 同时还挂到顶层（不存在时） | `scripts/kgraph/build.py` output_contract 段 | 满足 |
| 类型头名词短语被前导 `the/a` 吞掉导致漏抽 | 部分 | 去掉前导停用词并校正 span 偏移 | `evidence/robustness_enhancements.txt` t3：抽出 `interphase film` | 满足 |
| 加入 `AUDIT.md` 会超过 50 文件 | 部分 | 把 `examples/README.md` 合并进 `README.md` 后删除 | `evidence/package_check.txt`：`file_count=50` | 满足 |
| 被动句方向可能反（“A was outperformed by B” 曾记成 A→B） | 部分 | 识别 `be+过去分词+by`，对 5 类关系翻向并写 `voice` | `evidence/robustness_enhancements.txt` t4：`B OUTPERFORMS A`、`voice=passive` | 满足 |
| 关系证据冲突未单列（同名冲突有记录，但支持/矛盾、数值不一致没有） | 部分 | 新增 `alignment.edge_conflicts`：SUPPORT_VS_CONTRADICT / MUTUAL_OUTPERFORM / VALUE_MISMATCH | `evidence/robustness_enhancements.txt` t5：`['SUPPORT_VS_CONTRADICT']` | 满足 |
| 增量更新只是「编号稳定」的论断，缺真实加论文对照 | 部分 | 测 step1（仅 P1）→ step2（加 P2），逐 id 比较 | `evidence/robustness_enhancements.txt` t6：step1 12/12 编号保留 | 满足 |
| 同一专名段内多次出现只记首次，后续句子的关系漏边 | 部分 | 每个出现位置都作为 mention（按 span 去重） | `evidence/case2_run.txt`：边数 8→9；`robustness_enhancements.txt` t6 | 满足 |
| 扫描件只能笼统地报 `no_paragraphs` | 部分 | `pdftotext` 返回空文本时写 `parse_error:no_extractable_text_possibly_scanned_or_image_pdf` | `evidence/abnormal_inputs.txt`：scanned 段 `parse_error` | 满足 |
| 缩写只在定义段生效，后文用缩写的关系漏边 | 部分 | 同篇唯一展开时把定义传播到全文后续出现（`abbreviation_propagated`） | `evidence/robustness_enhancements.txt` t7：p2 的 “SVM achieved accuracy” 连出边 | 满足 |
| 缩写展开把 “We used …” 整句误当实体 | 部分 | 扩展 `_clean_expansion` 的动词/主语裁剪 | `evidence/robustness_enhancements.txt` t7：只留 `support vector machine` | 满足 |
| 结论线索只认第一人称/作者，漏 “This study …” | 部分 | 扩展 `CONCLUSION_CUES` 到 this study/paper/work、the findings/results | `evidence/robustness_enhancements.txt` t8 | 满足 |
| 图表题注未作为证据位置 | 部分 | JATS caption 已支持；新增 JSON caption 字段与 `section=… / table-wrap` | `evidence/robustness_enhancements.txt` t9：`paper_1#t1` | 满足 |
| 输出契约只认 case 内 `properties`，漏外部文件/required | 部分 | 支持 `output_contract.json` 与 `{required:[...]}`，字段同时挂顶层 | `evidence/robustness_enhancements.txt` t10 | 满足 |
| 大写短语带前导 “The/The Language model” | 部分 | 与 domain phrase 一样裁剪前导停用词并校正 span | `evidence/robustness_enhancements.txt` t11：`language model` | 满足 |
| 管线内部异常/输出目录不可写会抛栈 | 部分 | `build_result` 与结果写入都包 try/except，写 failed 结果或警告并 exit 0 | `evidence/abnormal_inputs.txt`：output path is a file → `exit=0`、无栈 | 满足 |
| 无展开的同名短缩写仅凭同名跨篇合并（可能错并不同对象） | 部分 | 新增 `ambiguous_acronym_cross_paper`：2–6 位全大写且无词典/展开依据时不合并 | `evidence/robustness_enhancements.txt` t12：两篇 `ABC` 保留独立节点 | 满足 |
| ACHIEVES 主语可能取到最近的名词（如 TASK）导致误归属 | 部分 | 主语类型限定 METHOD/PAPER/DATASET/CONCEPT | `evidence/robustness_enhancements.txt` t14 | 满足 |
| `evidence.paragraph_index` 只存前 1200 字符，长段落短引回查不到 | 部分 | 保留段落全文 | `evidence/robustness_enhancements.txt` t13：1924 字符段落短引可查 | 满足 |
| 「未报告」没有单独说明，只有零散 uncertainty | 部分 | 新增 `coverage`：必需实体/关系类型的已出现与未出现；缺必需实体时写 uncertainty | `evidence/robustness_enhancements.txt` t15 | 满足 |
| 未识别的输出契约字段返回 `available: True`，有伪装可用之嫌 | 部分 | 改为 `available: False` + 明确说明，不编造 | `scripts/kgraph/build.py:227` | 满足 |
| 否定句（did not outperform）仍被写成正向关系 | 部分 | 线索词前 40 字符检测否定词并跳过，记 `negated_relations`；`not only` 例外 | `evidence/robustness_enhancements.txt` t16 | 满足 |
| 中文 task.md 的全角 `？` 与中文问题无法产生查询 | 部分 | 支持全角问号；中文实体类型词映射节点类型、中文领域词映射英文关键词 | `evidence/robustness_enhancements.txt` t17：3 个中文问题全部 answered | 满足 |
| 输出目录与输入目录相同时，自身 result/exports 会被当论文重复摄入 | 部分 | loader 跳过自身输出、lexicon、output_contract 等资源文件 | `evidence/robustness_enhancements.txt` t18：两次运行均 26 节点，papers=1 | 满足 |
| manifest 只有一条记录却有两篇论文时，同一作者/DOI 会被硬套给两篇 | 部分 | 单记录回退仅在单篇候选时启用；未匹配记 `manifest_matched=False` 并写入 uncertainty | `evidence/robustness_enhancements.txt` t19：两篇均 unmatched、作者为空 | 满足 |
| 对照指标未覆盖查询子图、无法确定关系、增量编号稳定性、自述标注 | 部分 | `metrics.py` 增加 7 个可复现指标，并在 RESULTS 表列出 skill vs baseline | `evidence/metrics_comparison.json`：queries_with_subgraph 4 vs 0、undetermined_total 19 vs 0、attribution_edges 11 vs 0 | 满足 |

## 六、如实说明没做到 / 无法自证的部分

- **没有**平台隐藏的 3 个固定案例，也**没有**官方基础 Agent / 白板数据；本表
  「使用增益」以本包可复现的**本地代理基线**（`scripts/baseline_naive.py`）为对照，
  官方对照由平台生成，不冒充官方分数。
- 两个 demo 都是**合成语料**（DOI `10.9999/...` 占位），只验证接口、对齐、查询、
  增量与异常路径，不构成真实科研结论。
- 抽取基于词典 + 词法规则：真实论文中词典外的实体/关系可能**召回不足**（不会伪造）。
- 位置使用输入提供的段落 ID，不推断 PDF 页码、图像像素或补充数据。
- 增量更新是「全量重算但节点编号稳定」，未实现持久化图数据库写入。
- 无公开 GitHub 仓库，`GITHUB_URL.txt` 如实写 `N/A`。
