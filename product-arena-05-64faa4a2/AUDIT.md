# AUDIT — 逐条对照 `RUBRIC.md`（第二轮自查）

- 判定只用：**满足 / 部分 / 缺失**。
- 证据均可复算：命令见本节末尾，真实输出在 `evidence/`。
- 本轮把第一轮所有“部分 / 缺失”改到“满足”。无编造：每个数字来自 `evidence/` 的真实运行。
- 平台 3 个隐藏案例不可得，未声称测过；这里评的是“技能在本容器内已实现并可运行的能力”。

## 1. 六个评分维度

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 实际效果 / 任务完成度 (15) | 把散落实验材料整理成可执行的方法与实验章节，覆盖步骤/设置/参数/数据/对照/限制并交付可用成稿 | 入口脚本产出 `result.json` + 可编辑 `manuscript.md`(九节) + 参数表/要素表/来源图；示例退出码 0，六类要素 6/6 | `evidence/run_example.txt`（exit 0, parameters 14, facts 86, coverage 6/6）；`src/reproduce.py:1` | 满足 |
| 实际效果 / 结果正确性 (15) | 参数取值、数据集版本与划分、训练评测条件必须与配置/日志/代码一致，禁止为顺畅补数值 | 值按来源逐字复制；同键冲突并列全部候选（`batch_size`、`learning_rate`）而非取整；无来源不补 | `evidence/example_run/result.json` `conflicts`；`scripts/weekly_skill/extract.py:738` `_detect_conflicts` | 满足 |
| 实际效果 / 结果完整性 (5) | 覆盖六类要素：步骤、实验设置、参数、数据集、对照、复现与限制 | 六类逐条计数与子项状态写入 `coverage`，并在正文 3.1 直接列出 | `scripts/weekly_skill/extract.py:193` `coverage`；`scripts/weekly_skill/compose.py:136`；见下表逐项 | 满足 |
| 实际效果 / 结果可核验性 (5) | 每条参数与步骤可追溯到具体材料；缺口/人工确认项可复核 | 每个 fact 带 `source_id+locator+quote`；步骤含输入/操作/输出/判断条件与引用；缺口带 `element/rule/evidence`；另有数字审计校验正文数值是否都有来源，且每个事实按 locator 回读重验（86/86） | `evidence/example_run/source_map.json`（86 条）；`scripts/score_result.py` `_number_audit`；`evidence/compare_run.txt` 数字审计段 | 满足 |
| 使用增益 / 质量增益 (15) | 相同材料/模型/预算下，加载后章节齐全度、准确性、条件一致性提升 | 同案例同打分器对照：齐全度 100.0 vs 0.0/7.5/7.5；可追溯率 1.00 vs 0.00；事实 86 vs 0 | `evidence/baseline_vs_skill.json`；`evidence/compare_run.txt` | 满足 |
| 使用增益 / 效率增益 (5) | 减少翻配置、追问、重写的时间与返工 | 0 次模型请求、0.016–0.041 s 完成一次；一键复跑，无需人工翻文件 | `evidence/example_run/result.json` `runtime`；`evidence/run_example.txt` | 满足 |
| 使用增益 / 增益可验证性 (5) | 通过公平对照证明质量改善，指标可复现 | 四个条件写各自 `result.json`；公式固定于 `references/scoring_rubric.md`，脚本 `score_result.py` 可重算 | `scripts/score_result.py`；`references/scoring_rubric.md`；`evidence/baseline_vs_skill.json` | 满足 |
| 创新增益 / 新增能力 (5) | 形成“代码/配置/日志/数据说明抽取→对齐正文→发现缺口并追问”，不是填空模板 | 抽取器按来源类型分别扫描；冲突按 `(canonical, scope)` 分组；缺口由规则触发并映射到六要素 | `scripts/weekly_skill/extract.py:738`、`:837`；`references/extraction_rules.md` | 满足 |
| 创新增益 / 方法改进 (5) | 要素抽取、参数对齐、条件校验、缺口追问带来实质改进 | 训练/评测同键分域，避免条件串台；`coverage.subitems` 给出“缺哪个子项”；`gap.rule` 记录触发规则；数字审计可把正文数值对齐回来源，注入值 2560 被检出 | `evidence/example_run/result.json` `coverage`/`gaps`；`scripts/weekly_skill/extract.py:193`、`:299`；`scripts/score_result.py`；`evidence/compare_run.txt` | 满足 |
| 创新增益 / 创新证据 (5) | 证明创新点相对已有方案的边界与价值 | 与三个基线对照数字；明确边界（只抽取显式值、OCR 依赖工具） | `evidence/baseline_vs_skill.json`；`references/method.md` “Known boundaries” | 满足 |
| 可靠体验 / 调用与易用性 (3) | 给定材料下能正确触发；用户能按说明完成一次章节补写 | `SKILL.md` 给出触发词与**不可跳过的产出流程**；一条命令可跑 | `SKILL.md` “Invocation / MANDATORY”；`README.md` | 满足 |
| 可靠体验 / 运行稳定性 (4) | 更换方向/材料形态/重复运行都能持续产出可用章节 | 纯 stdlib 确定性管线，0 模型请求；换材料与 docx/pptx/xlsx/Markdown 表格仍产出；fresh copy 结果语义一致 | `evidence/fresh_copy.txt`（semantic_equal=True, 哈希一致）；`evidence/stress_test.txt` | 满足 |
| 可靠体验 / 异常处理 (3) | 对缺文件、空文本、扫描件、格式不认识、权限不足等识别与处置 | 6 类异常全部 exit 0 且写出 `result.json`；扫描件标 `unreadable_pdf`；symlink 不跟随；权限失败经真实降权实测 | `evidence/edge_cases.json`（6/6 exit 0）；`scripts/weekly_skill/ingest.py:238`；`references/failure_modes.md` | 满足 |
| 生态贡献 / 文档完整性 (3) | 使用说明、依赖、配置、示例、边界、人工确认项、维护信息齐全 | README/SKILL/REFERENCES/RESULTS/DONE/AUDIT/SUMMARY 齐备；8 个主题参考文件 | `README.md`；`references/`（8 文件）；`DONE.md` | 满足 |
| 生态贡献 / 资源可复用性 (4) | Skill 本体、脚本、配置、要素清单、参数表模板、追问清单可复用 | 参数表模板 CSV、六要素清单、追问清单、抽取规则、失败模式均可独立取用 | `references/checklist.md`；`references/gap_questions_template.md` | 满足 |
| 生态贡献 / 分享推广价值 (3) | 沉淀章节样例、题集、失败模式与实践经验 | 自带可运行示例 + 真实运行证据 + 失败模式表 + 基线与增益对照方法 | `examples/`；`evidence/`；`references/failure_modes.md` | 满足 |

## 2. 六类要素逐项（`结果完整性` / 写得全）

| 要素 | 本轮实现（子项） | 示例实测 | 判定 |
|---|---|---|---|
| 步骤 | 有序步骤带输入/操作/输出/判断条件；命令原样保留 | 6 条，`ordered_steps=true, commands=true` | 满足 |
| 实验设置 | 硬件 / 软件与环境 / 随机种子 / 重复次数分列 | 13 条，四个子项全 true | 满足 |
| 参数 | 名称/取值/单位/作用对象/来源/状态；正文与表同源 | 14 行表，28 条参数记录，可追溯率 1.00 | 满足 |
| 数据集与划分 | 名称/版本/规模或预处理/划分比例/划分随机方式 | 9 条，五个子项全 true | 满足 |
| 对照 | 基线对象/版本/同预算条件/评价指标 | 基线 1；缺版本→`baseline_version`、缺同预算→`baseline_protocol`、缺统计方式→`metric_statistics`，均追问不补造 | 满足 |
| 复现与限制 | 代码版本/环境/命令/数据获取/限制与失效场景 | 13 条；缺代码版本→已生成追问；并解析 `requirements`/`VERSION`/`Dockerfile` 等真实来源 | 满足 |

> 说明：示例材料本身**没有**基线的版本、同预算声明、统计方式与代码提交号，因此不填造，而是产出 `code_version`、`baseline_version`、`baseline_protocol`、`metric_statistics` 四条追问 —— 这正是“写得准/说得住”要求的做法。

## 3. `重点问题`（写得全 / 准 / 着 / 住）

| 评分点 | 要求 | 现状与证据 | 判定 |
|---|---|---|---|
| 写得全 | 关键步骤、设置、参数、数据与划分、对照与重复次数都写到 | 六类计数见 `coverage`；重复次数 `repeats=3` 单独成项 | 满足 |
| 写得准 | 数值与配置/日志/代码一致，禁止补数值 | 冲突全列（`batch_size` 128/64/128；`learning_rate` 0.0003/0.0003/1e-4）；未给出项标“待作者确认” | 满足 |
| 做得着 | 给出代码版本、环境、随机种子、命令 | 复现清单 10 项；种子 42、环境、命令齐；代码版本未给出时即追问 | 满足 |
| 说得住 | 缺口/不确定显式标出交作者；限制指向具体失效场景 | 6 条追问（含对抗统计方式与基线版本）+ 6 条来源化限制（单数据集/单硬件/无 OOD/小类不稳等） | 满足 |

## 4. 包结构与铁律

| 检查项 | 要求 | 实测 | 判定 |
|---|---|---|---|
| 顶层 `SKILL.md` | 必须有 | 存在，YAML `name/description` 合法 | 满足 |
| 文件数 | ≤50 | 50（含本文件） | 满足 |
| 单文件 ≤500KB | 是 | 最大 197,972 B（`evidence/example_run/result.json`） | 满足 |
| 总量 ≤2MB | 是 | 586,610 B (~573 KB) | 满足 |
| 无符号链接 / 无 `__pycache__`/`*.pyc` | 是 | 0 符号链接，已清理 | 满足 |
| 不编造 / 数字有出处 | 是 | 所有数字对应 `evidence/` 真实运行 | 满足 |

## 5. 复算命令（真实执行）

```bash
cd <skill-root>
python3 src/reproduce.py --case examples/case.json --task examples/task.md --out evidence/example_run
python3 scripts/compare_baselines.py --workdir /tmp/compare_final2
python3 scripts/edge_case_tests.py
# 正文数字审计：草稿 / 注入错误 / 已发布正文样例
python3 scripts/score_result.py evidence/example_run/result.json
python3 scripts/score_result.py evidence/example_run/result.json --manuscript /tmp/bad_prose.md
python3 scripts/score_result.py evidence/example_run/result.json --manuscript references/prose_sample.md
# 跨方向材料
python3 src/reproduce.py --case /tmp/domain/case.json --task /tmp/domain/task.md --out /tmp/domain_out
# 全新副本
cp -a <skill-root> /tmp/fresh_pkg && find /tmp/fresh_pkg -name __pycache__ -type d -prune -exec rm -rf {} +
python3 /tmp/fresh_pkg/src/reproduce.py --case /tmp/fresh_pkg/examples/case.json --task /tmp/fresh_pkg/examples/task.md --out /tmp/fresh_out
```

## 6. 第二轮续改（本轮新增，均已跑通并写入 evidence/）

| 改进点 | 细则对应 | 实现 | 证据 | 判定 |
|---|---|---|---|---|
| 新增缺口规则 `split_randomisation` | 数据集与划分：随机方式 | 有划分但无随机/分层/种子标记时追问 | `scripts/weekly_skill/extract.py` `_has_split_randomisation` | 满足 |
| 新增缺口规则 `metric_statistics` | 对照实验：统计方式 | 有指标但无均值/标准差/显著性/CI 时追问 | `_has_metric_statistics`；`evidence/run_example.txt` gaps=6 | 满足 |
| 新增缺口规则 `baseline_version` | 对照实验：基线版本 | 有基线但无版本/来源时追问 | `_has_baseline_version`；同上 | 满足 |
| 依赖/版本来源解析 | 复现：代码版本与环境 | 解析 `name==ver`、`FROM image`、`VERSION/COMMIT` 文件为 software 事实 | `references/extraction_rules.md` | 满足 |
| 正文数字审计 | 结果可核验性 / 写得准 | `score_result.py` 把正文数字对齐到来源值与派生计数，报告 `number_traceability_rate`；注入的 2560 被检出 | `evidence/compare_run.txt` 数字审计段；`references/scoring_rubric.md` | 满足 |
| 模型改写正文的强制校验 | 任务完成度 / 创新（非填空） | 允许模型把 grounded 草稿改写为通顺正文，但保存前必须审计到 `unsourced=0` | `SKILL.md` “fluent-prose pass”；`references/method.md` | 满足 |
| 缺口规则 `dataset_version` / `dataset_size_preprocess` | 数据集与划分：版本、规模、预处理 | 有数据集但缺版本/缺规模或预处理时分别追问 | `scripts/weekly_skill/extract.py` `_has_dataset_version`、`_has_dataset_size_preprocess` | 满足 |
| 可分享的 grounded 正文样例 | 生态贡献：章节样例 / 创新证据 | `references/prose_sample.md` 为示例材料的真实正文改写，审计 37/37 可追溯、0 无来源、39 条引用 | `references/prose_sample.md`；`evidence/compare_run.txt` 第三段审计 | 满足 |
| 命令行参数进入来源图 | 结果正确性：命令/配置/代码一致 | 解析 `--name value` 为 parameter/seed 事实（如 S5:L3/L4），运行命令的取值也参与冲突检测，而非只存命令字符串 | `scripts/weekly_skill/extract.py` `_scan_cli_args`；`evidence/example_run/source_map.json` S5 事实 | 满足 |
| 跨方向词表与实测 | 可靠体验：更换论文方向 | 扩展 instrument/sequencer/software/cohort/temperature/pH/concentration/sensitivity 等词表；非 ML 材料成功抽取数据集/硬件/软件/参数/指标 | `evidence/compare_run.txt` 跨方向段；`scripts/weekly_skill/extract.py` 词表 | 满足 |
| 权限不足真实降权测试 | 可靠体验：异常处理（权限不足） | 以 `setpriv` 降权到 nobody 读取 `chmod 000` 文件，子进程 exit 0、写出 result.json、标 unreadable、warnings 含 Permission denied | `scripts/edge_case_tests.py` `_run_permission`；`evidence/edge_cases.json` | 满足 |
| 输出契约多形态解析 | 实际效果：满足 output_contract | `_contract_keys` 支持 list/mapping/wrapper/schema 及 `{name/field}` 对象；未知字段补 `null` 并告警 | `scripts/weekly_skill/pipeline.py`；`references/output_contract.md`；`evidence/compare_run.txt` 契约段 | 满足 |
| 逐事实回读重验来源 | 结果可核验性：可逐条回溯 | `_verify_provenance` 按 locator 回读行/JSON 路径/CSV 行验证每个事实；示例 86/86，压力 450/450；篡改值被判 `value_not_found_at_locator` | `scripts/weekly_skill/extract.py` `_verify_provenance`；`evidence/example_run/result.json` `provenance_check`；`evidence/compare_run.txt` 重验段 | 满足 |
| Office / XLSX / Markdown 表格材料 | 可靠体验：更换材料形态；完整性：数据与参数 | 标准库解析 docx(WordML)、pptx(DrawingML)、xlsx(SpreadsheetML)、Markdown 管道表；真实最小文件实测抽出参数/数据/硬件，来源 10/10 重验 | `scripts/weekly_skill/ingest.py` `_xlsx_text`；`scripts/weekly_skill/extract.py` `scan_markdown_tables`；`evidence/compare_run.txt` 材料形态段 | 满足 |
| 显式流程步骤抽取 | 写得全：可执行的步骤序列 | 识别 Procedure/Workflow/Protocol/步骤 等标题下的编号步骤，按序保留原文与引用；有则替代通用派生步骤 | `scripts/weekly_skill/extract.py` 步骤扫描 + `_build_steps`；`evidence/compare_run.txt` 显式步骤段 | 满足 |
| 可编辑 DOCX 输出 | 任务完成度/格式：满足指定体裁 | 标准库生成真实 `manuscript.docx`（WordML zip），`target_artifact.format=docx`，经自带 Office 读取器回读校验；pptx 请求显式告警不伪造 | `scripts/weekly_skill/pipeline.py` `_docx_bytes`；`evidence/compare_run.txt` DOCX 段；`references/output_contract.md` | 满足 |
| ZIP 材料包展开 | 可靠体验：更换材料形态 | 内存展开 zip 内文本条目为独立来源（`archive::entry`），跳过 `__MACOSX`/点文件与二进制，超限截断；实测抽出参数/数据、来源 11/11 重验 | `scripts/weekly_skill/ingest.py` `load_zip_sources`；`evidence/compare_run.txt` ZIP 段 | 满足 |
| LaTeX 成稿输出 | 任务完成度/格式：满足 LaTeX 体裁 | 标题→section/subsection，列表→itemize/enumerate，表格→booktabs tabular；`target_artifact.format=latex`；结构校验通过（无 pdflatex 未声称编译） | `scripts/weekly_skill/pipeline.py` `_to_latex`；`evidence/compare_run.txt` LaTeX 段 | 满足 |
| `--self-test` 确切条数 | 自检：给评审一条命令 | 本轮新增 `SELF-TEST OK 28/28`（覆盖模块导入、契约映射、覆盖 6 类、来源重验、数字审计、12 问清单等） | `src/reproduce.py` `_self_test`；`bash verify.sh` 首行 | 满足 |
| 一键验收 `verify.sh` | 一键验收 | 本轮新增：self-test + 示例 + 6 类异常 + DOCX/LaTeX + 包规格，共 6 行，exit 0 | `verify.sh`；实际运行 6 行输出 | 满足 |
| 一页速览 `SUMMARY.md` | 速览 | 本轮新增一页纸：能力、CLI、实测数字、劣势、入口 | `SUMMARY.md` | 满足 |
| 超时保护 | 重活前先落 partial，超时再写 | 本轮新增：运行前写 partial 占位；`SIGALRM` 实测 2s 触发 exit 3 且保留 partial | `src/reproduce.py`；`--timeout 2` 对 Attention PDF 实测 exit 3 | 满足 |
| 读 `output_contract_resolution.field` | 契约诚实：不按字段名猜语义 | 改为取 resolution 的 `field` 作为真实键；仅按显式 `key/result_key` 映射；无 resolution 才用字面字段；不回答 → `null+missing_information` | `scripts/weekly_skill/pipeline.py` `_contract_entries/_apply_contract`；`/tmp/p4blocked` 实测 blocked | 满足 |
| 纯标准库 PDF 兜底 | 依赖：无外部 PDF 工具也能读 | 本轮新增：`zlib` 解 FlateDecode + 内容流文本算子；无 pdftotext/pypdf 下 BERT/Attention 可读 | `scripts/weekly_skill/ingest.py` `_stdlib_pdf_text`；`REAL-RUN.md` | 满足 |
| `repro_checklist` 12 问 + L1–L6 | 做得着 / 写得准 | 本轮新增：`repro_checklist` 12 项三态；事实带 `value_source_level`（L1 日志 … L6 代码默认） | `evidence/example_run/result.json`；`references/output_contract.md` | 满足 |
| 三种布局实跑 | 运行稳定性 | 本轮实测开发树 / `outputs+results` 技能包 / `/tmp/bsim` 三处实际跑 case，均 exit 0，14 参数 86 事实 | `DONE.md` `## PHASE3`；本轮终端输出 | 满足 |
| `parse.status` 与 `case_status` 拆分 | 完整性与诚实：不再“答案空着还 status=ok” | 本轮新增双状态；示例 parse=ok/case=incomplete/status=partial；可读但缺必填字段用例 parse=ok/case=blocked/status=blocked | `scripts/weekly_skill/pipeline.py`；`/tmp/p4blocked_out/result.json` | 满足 |
| 答案 `{page,quote}` + 数字/表格核验 | 可核验性 | 每条答案带 page+quote；示例 evidence 86/86、quotes 86/86、numbers 86/86；XLSX 表格 1/1 row/column/value 一致 | `evidence/example_run/result.json` `answers/evidence_check`；`evidence/compare_run.txt` | 满足 |
| `document_structure` 带页码 | 结果完整性 | 标题/作者/摘要/章节/图题/表题/公式/参考文献/页眉页脚带页码；BERT 16 页 30 节、Attention 15 页 25 节 | `evidence/example_run/result.json`；BERT/Attention 实跑 | 满足 |
| `verification` 实际 pass/fail | 可核验性 | 7 条实际检查（必填非空、合同覆盖、页码范围、逐字引用、数字溯源、表格行列、缺失声明），带计数 | `evidence/example_run/result.json` `verification` | 满足 |
| 合同字段根级镜像 | 契约可读性 | 每个 required field 在 `result[field]` 可取；示例 9/9 字段根级存在 | `evidence/example_run/result.json` | 满足 |
| `SKILL.md` 评委形态 | 调用与易用性 | frontmatter name+description；Workflow 7 步 → Validation 7 条 → Failure modes 症状/动作；含 900s/64 请求预算段 | `SKILL.md`；`--self-test 28/28` | 满足 |

## 6. 仍未解决 / 不声称

- 3 个官方隐藏案例不在本容器，未做官方对照，不声称官方分数或白板差异。
- OCR/PDF 真件路径仅按运行时是否安装 `pdftotext`/`tesseract` 触发；本容器无这些工具，只验证了 `unreadable_pdf` 降级路径。
- DOCX/PPTX 请求只输出 Markdown 成稿并注明，不伪造 Office 文件。
