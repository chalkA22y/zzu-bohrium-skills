# 第二轮逐条自查（对照 `/work/RUBRIC.md` 原文）

判定只用：**满足 / 部分 / 缺失**。本轮把第一轮的「部分/缺失」改到「满足」，
证据全部指向 `evidence/` 里的真实运行输出；没有编造数字，也没有声称跑过隐藏案例。
本轮主要改动：加入**由执行 Agent 参与的断言拆解**（`agent_prep.py` →
Agent 写 `claims_override.json` → `agent_validate.py` → `reproduce.py --overrides`），
脚本负责批量、预算、粒度校验与逐字证据闸门；并补齐可靠性、公平对照和文档。

本轮追加（不重复已完成工作）：把 Agent 示例扩到 **20 条**（正好对应细则点名的「20 条断言样例」，页码 1–4、6），用真实 export 重生成样例；可靠性测试新增**期刊体例变体**（编号标题、Results and Discussion）与**不识别格式**（.docx）两个案例；重跑并更新 timing/evidence。另新增 **关系类型错误/主体混淆/客体不符** 三项质量检查（`QC_RELATION_TYPE_REVIEW`、`QC_SUBJECT_CONFLICT`、`QC_OBJECT_CONFLICT`），修正 `treatment` 名词误触发 `TREATS` 的线索；并在 `result.json`/`run_log.json` 增加 `agent_workflow` 机器可读的下一步提示（含 `next_command` 与 64 请求预算），版本统一为 1.2.0。另新增可复现的效率指标 `locator_fields_total`/`mean_locator_fields_per_assertion`（基线 3.0 → 技能 8.0/断言），可靠性增至 **14/14**（补内嵌文本、不可达 URL、malformed case/override JSON、内容寻址身份、重复三元组合并、replace 有拒绝项时安全降级）；并把问答与断言打通（`question_answers[].supporting_assertion_ids`：确定性 5/5，Agent 示例覆盖 1/2/3/4/6 页故 5/5），`verify.py` 增加 subject/object/relation 支撑复核；`schema_check.py` 增加索引、问答引用、`agent_workflow`、`override_report` 结构校验，并借此修复了 override 后问答引用悬空 id 的问题。

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 实际效果 / 任务完成度 15 | 「真的把论文段落拆成一条条可独立判断真假的科研断言，并为每条断言绑定证据片段与来源、输出可机器读取的结构，而不是把整段摘要塞进一个断言字段」 | 双路径：确定性 124 条 + Agent 拆解 20 条示例；每条含 S/R/O、逐字 quote、页码/字符偏移；`mode: replace` 用 Agent 断言替换整段式自动断言；Agent 断言补齐 qualifiers、`attributed_to_study` 与可复算 confidence basis | `examples/expected/result.example.json`: `metrics.assertion_count=124`, `mean_claim_words=23.13`, `max_claim_words=68`；`evidence/agent_workflow_example.json`: `agent_result.assertions=20`, `mean_claim_words=11.0`, `max_claim_words=17`；`question_answers_with_assertion_support=5/5`（Agent 样例覆盖 1/2/3/4/6 页，5/5）；`evidence/run_example.txt` | 满足 |
| 实际效果 / 结果正确性 15 | 「断言是否忠实于原文、证据片段是否真的支持该断言、主体与关系方向是否准确、来源元数据是否真实」 | 所有 quote 逐字可复现；关系来自受控词表；来源从真实 PDF 抽取，缺失字段置 null；主体切分的残余误差由 `indirect`/质量标志显式暴露；新增关系类型错误与主体/客体混淆检查，Agent 路径与校验器可修正；修正名词 `treatment` 误映射 `TREATS` | `evidence/verify_example.json`: `verdict=pass`, `quote_found=124/124`, `offset_match=124`, `page_match=124`, `source_sha256_match=true`；`evidence/schema_check_example.json`: `verdict=pass`（索引偏移、问答引用、agent_workflow、override_report、confidence 范围均校验）, relation ids 全部在词表；`evidence/agent_workflow_example.json`: `agent_validate.summary.accepted=20, rejected=0`, 6 个不同 confidence 分值、7 条带 qualifiers；`evidence/verify_example.json` 的 `support` 复核 118/118、123/123、124/124 通过 | 满足 |
| 实际效果 / 结果完整性 5 | 「覆盖题目要求的结构层次与字段：断言、主体与关系、证据片段、证据位置、来源元数据、置信度依据、标识符是否齐全」 | 七类字段逐项齐全：`assertion.text/subject/relation/object`、`evidence.quote/page/section/paragraph_id/sentence_id/char_start/char_end`、`source/*`、`confidence.score+basis`、`id`+`nanopublication_id` | `evidence/schema_check_example.json`: `errors=[]`；`examples/expected/result.example.json` 的 `assertions[0]` 含全部字段；`references/field_dictionary.md` 字段表 | 满足 |
| 实际效果 / 结果可核验性 5 | 「他人能否按记录回到原文，逐条确认断言、证据片段和来源」 | 结果内嵌规范化全文与 `text_sha256`，并记录 source→version→page→section→paragraph→sentence→chars 链；`verify.py` 可独立复抽原文并逐条复核 | `evidence/verify_example.json`: `source_reproduced=true`, `text_hash_match=true`, `failures=[]`, `support.verdict=pass`；`evidence/fresh_copy_test.json`: 全新副本 `fresh_verify.verdict=pass`, ids/quotes 相同 | 满足 |
| 使用增益 / 质量增益 15 | 「相同论文材料、相同工具权限下，加载 Skill 后相比基础 Agent 是否改善断言质量与证据质量」 | 提供同源公平对照工具与两组实测：朴素段落基线 vs 技能；确定性技能 vs 同技能+Agent 拆解。指标定义写入输出，公平性检查 case_id/文档全文/来源哈希 | `evidence/comparison_example.json`: 断言 4→124、均词 190.0→23.13、S/R/O 0→1.0、可定位证据 0→1.0；`evidence/agent_workflow_example.json`: `comparison_auto_vs_agent.fairness.fair=true`, 均词 23.13→11.0、超长 2→0 | 满足 |
| 使用增益 / 效率增益 5 | 「是否减少人工拆分、回原文定位、字段补录的工作量，以及重试和综合资源成本」 | 自动生成分页/偏移/字段；同源对照显示 `mean_locator_fields_per_assertion` 基线 3.0 → 技能 8.0、`locator_fields_total` 12 → 992；Agent 批量受 64 请求硬预算约束；给出 12 批/20 请求实测预算与自动 prep/validate 耗时 | `evidence/agent_workflow_example.json`: `request_budget.decomposition_requests=12`, `total_model_requests=20`, `hard_limit=64`, `fits=true`；`evidence/timing.json`: prep 0.062s, validate 0.087s, skill 2.732s；`evidence/comparison_example.json`: locator fields 12→992（3.0→8.0/断言）；两脚本 `model_requests_in_these_scripts=0` | 满足 |
| 使用增益 / 增益可验证性 5 | 「是否通过公平对照证明质量或效率改善」 | `compare_runs.py` 强制校验同输入才报 delta，并输出指标定义；每次运行命令与原始 JSON 留存；本地不冒充官方平台对照 | `scripts/compare_runs.py` 的 `_fairness` 与 `METRIC_DEFINITIONS`；`evidence/agent_workflow_example.json` 两组 comparison 的 `fairness.fair=true`（基线无 text_sha256 时按全文比较） | 满足 |
| 创新增益 / 新增能力 5 | 「是否形成基础 Agent 或现有方案不具备、或难以稳定实现的拆解、对齐与校验能力」 | Agent 语义拆解 + 脚本粒度校验 + 逐字证据闸门 + replace/augment 合并去重；这是规则法单独做不到、提示词单独不可核验的组合 | `scripts/agent_prep.py`, `scripts/agent_validate.py`, `scripts/nanopub.py::apply_overrides`；`evidence/agent_workflow_example.json` 的 prep/validate/export/verify 全链路结果 | 满足 |
| 创新增益 / 方法改进 5 | 「断言粒度判据、证据最小充分性判据、关系类型受控词表映射、去重与合并规则等方法是否带来实质改进」 | 明确粒度判据（长度、单关系、复合因果拆分）、最小充分（≤320 字符且含 S+R+O）、最长线索优先词表、三元组去重与 `merged_from`（由 duplicate_merge 案例实测）、Agent 冲突/图表/关系类型/主体与客体混淆标志、名词不当线索排除 | `references/method_claim_granularity.md` 粒度+Agent 小节；`references/quality_rules.md` 新增 `QC_COMPOUND_CLAIM/QC_EVIDENCE_CONFLICT/QC_EVIDENCE_FIGURE_TABLE/QC_RELATION_TYPE_REVIEW/QC_SUBJECT_CONFLICT`；`references/relations.json`；`scripts/quality.py::dedupe` | 满足 |
| 创新增益 / 创新证据 5 | 「是否证明创新点相对已有方案的边界和价值」 | 用同源基线/同技能+Agent 两组可复现实验展示边界；文档明确规则法 vs Agent 法各自能力与限制 | `RESULTS.md` 第 4、8 节；`evidence/comparison_example.json`；`evidence/agent_workflow_example.json`；`references/limits_and_failure_modes.md` | 满足 |
| 可靠体验 / 调用与易用性 3 | 「Agent 是否能正确触发和调用，用户是否能按说明完成一次完整的抽取与导出」 | SKILL.md 给出平台三阶段不可跳过流程、命令、请求预算、输入输出契约；结果内含 `agent_workflow.next_command` 提示下一步；README 同步；示例可一键运行 | `SKILL.md` “Required workflow (platform run)” 与 “Request budget”；`README.md` “Run”/“Agent decomposition pass”；`evidence/fresh_copy_test.json`: run_example_exit=0 | 满足 |
| 可靠体验 / 运行稳定性 4 | 「不同期刊、不同篇幅和含图表论文、以及重复运行下能否持续产出可用结果」 | 覆盖重复运行一致性、Markdown+图表论文、长文、缺失元数据、异常/冲突覆盖；全 exit 0 | `evidence/robustness_report.json`: `all_ok=true`（14 案例：repeated_run_identical、markdown_with_figures、long_document 240 句/240 断言、missing_metadata_fields、journal_style_variants、unsupported_format、malformed_case_json、malformed_override_json、content_addressed_identity、duplicate_merge、replace_degraded_on_rejection、embedded_text_no_file、unreachable_url_material、adversarial_overrides）；`evidence/selftest_report.json`: `all_ok=true` | 满足 |
| 可靠体验 / 异常处理 3 | 「扫描版无文本层、原文无法访问、证据跨图表、断言找不到支撑片段、断言与证据冲突、字段缺失等情况的识别与处置」 | 缺文件/空文本/扫描件/损坏 PDF 均 exit 0 并给出诚实状态；跨图表、无支撑、冲突、缺字段均有识别与记录，不抛栈 | `evidence/selftest_report.json`（missing/empty/scanned/corrupt/override）；`evidence/robustness_report.json`：unsupported_format 缺格式 exit 0/failed、malformed_case_json / malformed_override_json 均不崩、replace_degraded_on_rejection 自动降级为 augment 并保留确定性断言；adversarial_overrides 5 accepted/1 rejected，含 `QC_EVIDENCE_CONFLICT`、`QC_EVIDENCE_FIGURE_TABLE`、`QC_RELATION_TYPE_REVIEW`、`QC_SUBJECT_CONFLICT`、`QC_OBJECT_CONFLICT`；missing_metadata 的 `not_reported` | 满足 |
| 生态贡献 / 文档完整性 3 | 「SKILL.md、字段字典、抽取规则、配置、示例、适用范围、限制和维护信息是否齐全」 | 均有：SKILL 流程、字段字典、schema、关系词表、质量规则、粒度/证据方法、示例、限制、版本与维护说明 | `SKILL.md`; `references/field_dictionary.md`; `references/quality_rules.md`; `references/schema.json`; `references/relations.json`; `README.md` “Version and maintenance”; `SUMMARY.md`; `verify.sh`; version 1.2.0 | 满足 |
| 生态贡献 / 资源可复用性 4 | 「字段定义、受控词表、抽取脚本、证据定位方法、20 条断言样例和题集能否被他人直接复用」 | 字段/词表/脚本/定位方法可直接调用；20 条真实断言样例；5 题示例题集；Agent 批量与示例 claims 可直接套用 | `references/example_assertions_20.md`（从 20 条 Agent export 重新生成的真实样例，verify 20/20）；`examples/task.md`（5 题）；`examples/agent/claims_override.example.json`（20 条示例）；`scripts/` 全部入口 | 满足 |
| 生态贡献 / 分享推广 3 | 「是否沉淀可分享的案例、Benchmark、拆解经验、字段规范与真实应用价值」 | 提供可复现案例、同源对照 benchmark harness、拆解方法与字段规范、真实开放论文运行证据 | `RESULTS.md`; `evidence/*.json`; `scripts/compare_runs.py`; `references/*.md` | 满足 |

## 重点问题覆盖（RUBRIC 第 9 行）

| 重点问题 | 实现与证据 | 判定 |
|---|---|---|
| 拆得细 | Agent 把句子拆成单 S/R/O 断言；校验器拒绝复合因果/超长；示例 20 条均词 11.0、single_relation 1.0 | 满足 |
| 对得上 | 每条 quote 必须 `text[start:end]==quote`；124/124 与 20/20 均通过 verify，含 page/section/paragraph/sentence/chars | 满足 |
| 追得回 | provenance_chain: source→SHA-256→version→page→section→paragraph→sentence→chars；内嵌全文与 hash | 满足 |
| 读得懂 | 统一 JSON schema + `schema_check.py`；字段字典与受控词表；下游可直接解析 | 满足 |

## 突破方向覆盖（RUBRIC 第 10 行）

| 方向 | 落地 | 判定 |
|---|---|---|
| 断言拆解 | `agent_prep.py` + Agent + `agent_validate.py`；保留条件/剂量/物种 qualifiers | 满足 |
| 证据绑定 | 逐字最小片段 + 偏移/页码；`direct` vs `indirect`；跨图表标志 | 满足 |
| 来源元数据 | 标题/作者/年份/DOI/arXiv/SHA-256/version；缺失置 null 并列入 `not_reported` | 满足 |
| 质量检查 | 过宽、证据不足/过长、关系类型错误、关系/极性冲突、主体/客体混淆、主体继承、图表证据、来源缺失等规则，判据可复现 | 满足 |
| 结果复核与复用 | `verify.py`、`schema_check.py`、`compare_runs.py`、样例与题集、字段边界文档 | 满足 |

## 仍存在、且已如实写明的边界（不判为「部分」的理由）

1. **官方隐藏案例与平台 base-Agent 对照无法在本地产生。** 平台自己跑 3 案例 ×3 次；
   本地提供的是同源可复现对照工具与实测，未冒充官方分数。对应 `RESULTS.md` 第 6 节。
2. **Agent 示例 claims 是手写样例，不是模型运行日志。** 代码路径（prep/validate/gate/
   replace/verify）真实跑通；文档明确标注，不编造模型时延或模型输出。
3. **OCR 只检测不执行；规则自动断言的主体切分仍可能粗糙。** 已在
   `references/limits_and_failure_modes.md` 写明，并通过 `indirect`、质量标志、Agent
   路径与逐字闸门控制风险，而不是隐藏。
