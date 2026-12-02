# AUDIT — 对着 RUBRIC 逐条自查（第二轮）

判定只用三个词：**满足 / 部分 / 缺失**。
"现状"一列记录第二轮**开始时**（第一轮产物）的状态；"证据"一列在整改后指向
真实文件/行号或命令输出。整改过程中被改到"满足"的条目，在表内保留痕迹并在
文末"整改记录"说明改了什么。

> 说明：本文件在第二轮开始时建立，整改完成后证据列已更新为真实运行输出。
> 平台隐藏 3 案例未在本机出现，凡涉及隐藏案例处只写"机制已就绪 + 本地样例实测"，
> 不冒充官方结果。

## 一、实际效果（40 分）

| 评分点 | 细则原文要求 | 现状 | 证据（文件:行 或 命令输出） | 判定 |
|---|---|---|---|---|
| 任务完成度 15 | 真正交付能在指定模板下编译通过、并可并入稿件的 .tex 成果 | 有可编辑 .tex + 真实编译通过 | `evidence/example_compile/result.json` → `compile.success=true`、`compile.pdf_exists=true`（渲染 PDF 未随包发布：`.pdf` 不在预检白名单内，可用 `compile.commands[0]` 复现）；`target_artifact.editable=true` | 满足 |
| 结果正确性 15 | 公式、表格、引用与版式是否与原文意图及模板要求一致 | 公式补齐多行对齐/编号/单位/定理；表格数值改为**跨文件逐值核验**，列宽诊断（不缩放） | 整改记录①②⑩；`evidence/*/result.json` `validation.table_value_*`（2/6/3 值全匹配）；`evidence/comparison.txt` 公式探针 + 表格探针（99.9% 被标为 `unverified_table_value`） | 部分 → 满足 |
| 结果完整性 5 | 任务要求的改动点、模板必填项与配套文件逐项覆盖 | 已有 changes/template/artifacts，但缺"逐项完整性清单" | `evidence/example_compile/result.json` → `deliverable_completeness`（12 项，逐项 present/count） | 部分 → 满足 |
| 结果可核验性 5 | 源码改动、编译过程和产物能否被独立复核 | changes.diff + change_ledger + compile.txt + 命令/轮次齐全 | `evidence/example_compile/{result.json,compile.txt}`；`changes.diff` | 满足 |

## 二、使用增益（25 分）

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 质量增益 15 | 加载 Skill 后提升编译成功率与修复正确率 | 同输入对照：基线单遍失败，技能多轮修复成功；新增公式修复 | `evidence/comparison.txt` 三案例表 | 满足 |
| 效率增益 5 | 减少定位报错、查宏包文档、反复编译、人工核对成本 | 记录轮次/秒数，错误分类替代人工查文档 | `evidence/comparison.txt` timings + repair_rounds | 满足 |
| 增益可验证性 5 | 通过公平对照证明质量或效率改善，指标可复现 | baseline.py 定义明确、命令可复现 | `RESULTS.md` "Fair comparison definition"；`scripts/baseline.py` | 满足 |

## 三、创新增益（15 分）

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 新增能力 5 | 基础 Agent 不具备或难以稳定实现的能力 | 多轮"全错误"并集 + 公式结构审计（对齐/编号/单位/定理）+ 安全修复 | `scripts/lint.py` `_audit_math`；`scripts/repair.py` `fix_math` | 满足 |
| 方法改进 5 | 错误分类、修复策略、编译验证闭环带来实质改进 | 分类→修复→重编译→回退回归闭环；公式软问题也纳入审计 | `change_ledger.json.rejected` 机制；`pipeline.py` 轮次循环 | 满足 |
| 创新证据 5 | 证明创新点相对已有方案的边界和价值 | 有对照与实测数字，并写明边界（不臆改符号） | `RESULTS.md`；`DONE.md` limitations | 满足 |

## 四、可靠体验（10 分）

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 调用与易用性 3 | 正确触发并识别工程结构，用户能按说明完成编译-修复流程 | SKILL.md 有触发条件/最小调用/工作流 | `SKILL.md:12-70` | 满足 |
| 运行稳定性 4 | 不同模板、发行版、重复运行持续产出可编译且一致源码 | 清空 build 再编译；两次独立运行源码 sha256 一致；仅本机一个引擎（tectonic），跨发行版如实标注 | `evidence/comparison.txt`「Repeat-run source determinism」`identical=True`（6 个 editable 文件）；`DONE.md` final audit；`RESULTS.md` limitations（无第二发行版可测，不冒充） | 满足 |
| 异常处理 3 | 缺宏包/字体、报错级联、模板类缺失、权限不足的识别与处置 | 缺宏包/图片/字体 → manual_review；空输入/坏 case.json/扫描件 → partial 且 exit 0；**工作目录不可写 → 自动回退临时目录并完成编译，limitation 说明** | `evidence/abnormal_*/result.json`；`evidence/comparison.txt`「Permission handling」exit=0/status=success/work_dir_fallback=True | 满足 |

## 五、生态贡献（10 分）

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 文档完整性 3 | 使用说明、环境依赖、配置、示例、适用范围、限制、维护信息齐全 | README/SKILL/RESULTS/REFERENCES 齐全 | `README.md`、`SKILL.md`、`references/*` | 满足 |
| 资源可复用性 4 | Skill、脚本、示例工程、检查清单、评分表可复用 | 3 个可运行示例 + 脚本 + 清单 | `examples/*`、`scripts/*`、本 AUDIT | 满足 |
| 分享推广价值 3 | 沉淀可分享案例、查错方法、Benchmark、真实价值 | 对照表 + 错误分类 + 公式审计方法 | `RESULTS.md`、`references/compile-errors.md` | 满足 |

## 六、重点问题（题面四项）

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 编译得通 | 按预期轮次编译通过；报错定位到文件/行号/根因，而非停在第一条 | 多轮并集，文件:行定位，根因分类 | `evidence/example_compile/result.json` `compile.history`；`compile.errors[].file/line/category` | 满足 |
| 改得对 | 公式符号与编号、表格数值与列宽、交叉引用与文献、版式与模板必填项 | 公式补齐对齐/编号/单位/定理；表格数值跨文件核验、列宽溢出给具体建议且拒绝缩放；引用/模板已覆盖 | 整改记录①②⑩；`evidence/comparison.txt` `table_value_probe`；`evidence/example_template/result.json` `table_value_audit` + `lint_report.table_advice`（99.15pt，建议 tabularx，不 resizebox） | 部分 → 满足 |
| 交得可用 | 交付结构清楚、可继续编辑维护的源码，而非 PDF/截图/片段 | `editable/` 完整工程 + PDF 预览 | `result.json.target_artifact`、`artifacts` | 满足 |
| 复现得了 | 记录模板版本、宏包与字体版本、编译命令与轮次，他人可复现 | 有引擎版本/命令/轮次；缺模板版本、宏包与字体版本 | 整改记录③；`evidence/example_template/result.json` → `environment.template.class_version="2024/01/01 v1.0 Example Journal class"`、`reproducibility.template_version`；`environment.package_versions.resolver=null`（本机无 kpsewhich，如实标注） | 部分 → 满足 |

## 七、包结构与硬限制

| 评分点 | 细则原文要求 | 现状 | 证据 | 判定 |
|---|---|---|---|---|
| 文件数 | Skill 资源 ≤ 50 个文件 | 第一轮 51 个，**超限** | 整改记录④；终检 `find /work/out -type f \| wc -l` = **50** | 部分 → 满足 |
| 单文件大小 | 单文件 ≤ 500KB | 满足 | 最大文件 `scripts/pipeline.py` = **60703 bytes** | 满足 |
| 总量 | 总量 ≤ 2MB | 满足 | `du -sh /work/out` = **712K** | 满足 |
| 顶层 SKILL.md | 顶层必须有 SKILL.md | 满足 | `/work/out/SKILL.md` 存在 | 满足 |
| 无符号链接/缓存 | 无 symlink、无 `__pycache__`/`*.pyc` | 满足（终检清理） | 终检命令 | 满足 |

## 八、ROUND2 六个最易扣分点（逐条对照）

| ROUND2 点 | 要求 | 现状 / 证据 | 判定 |
|---|---|---|---|
| 1 要素只做一部分 | 细则列举的要素逐个覆盖 | 改动点/模板必填/配套文件在 `result.json.deliverable_completeness`（12 项）；公式 6 类要素全覆盖 | 满足 |
| 2 只做检查器、不做正事 | 输入无答案时也要产出；SKILL.md 把产出写成不可跳过步骤 | 本轮新增 `_scaffold_from_materials`：无 `.tex` 时按材料生成可编译草稿（逐行 `% SRC`）；`evidence/comparison.txt` 的 `write_material` 探针 status=success、compile=true、pdf=true、num=1.0；`SKILL.md` 工作流第 3 步明确此步由管线自动执行 | 部分 → 满足 |
| 3 没有公平对照 | 同输入「加载/不加载技能」对照 + 可复现指标定义 | `scripts/baseline.py`（单遍、不修复），指标定义与命令见 `RESULTS.md`；表在 `evidence/comparison.txt` | 满足 |
| 4 数字没有出处 | 每个数字能指到 `evidence/` 某次真实运行 | `RESULTS.md` 每个数字标注 `evidence/...`；`evidence/comparison.txt` 由真实运行生成 | 满足 |
| 5 异常就崩 | 缺文件/空文本/扫描件/格式不认识/权限不足都 exit 0 并说明 | `evidence/abnormal_*/result.json` + 边界矩阵(6 例) 全部 exit 0；`evidence/comparison.txt`「Permission handling」工作目录不可写仍 exit 0 且 status=success | 满足 |
| 6 包结构违规 | ≤50 文件、单文件 ≤500KB、总量 ≤2MB、顶层 SKILL.md、无缓存 | 50 文件 / 最大 60703 bytes / 712K / 顶层 `SKILL.md` / 0 symlink、0 `__pycache__` | 满足 |

## 整改记录（第二轮实际改动）

1. **公式审计增强**（对应"结果正确性/改得对"）：`scripts/lint.py` 的数学审计从
   仅 `$`/`\left`/环境平衡，扩展为多行对齐、编号与 `\label`/`\eqref`、重复上下标、
   多位上下标漏花括号、单位正斜体（`kg` 等）、`$$`/`eqnarray`/`\over` 弃用、
   定理/证明环境是否有 `\newtheorem` 定义、`align` 环境是否加载 `amsmath`。
2. **安全公式修复**（对应"改得对/编译得通"）：`scripts/repair.py` 新增 `fix_math`：
   `$$..$$`→`\[..\]`、`eqnarray`→`align`、`x^12`→`x^{12}`、`10 kg`→`10\,\mathrm{kg}`、
   方程内误用对齐符 `&` 的移除、缺 `amsmath` 时补宏包；每条进 change ledger。
3. **可复现版本记录**：`scripts/compile.py` 新增宏包/字体版本收集，
   `scripts/lint.py` 记录 `\ProvidesClass` 模板版本，写入
   `result.json.environment` 与 `reproducibility.template_version`。
4. **包结构**：删除 `PLAN.md`（内容并入 README），把 `references/provenance.md`
   合并进 `references/reproducibility.md`，文件数降到 ≤50。
5. **完整性清单**：`result.json.deliverable_completeness` 逐项列出目标产物、
   来源映射、改动点、模板必填项、配套文件、不确定性、可复现信息是否覆盖。
6. **无源产出（ROUND2 第 2 点）**：`scripts/pipeline.py:_scaffold_from_materials`
   在输入只有材料、没有 `.tex` 时，生成可编译草稿；正文逐行复述材料并附
   `% SRC: file#Lnn`，标题/作者/关键词仅在材料中出现时采用；草稿在
   `uncertainty`/`manual_review`/`limitations` 中标注需润色。实测见
   `evidence/comparison.txt` 的 `write_material` 探针。
7. **标准文档类版本**：`scripts/lint.py` 在项目内无 class 文件时用 `kpsewhich`
   解析 `article.cls` 等并记录 `\ProvidesClass` 版本；本机无 `kpsewhich` 时为
   `null`（不编造）。
8. **权限不足处置**（对应"可靠体验/异常处理"）：`scripts/pipeline.py` 新增
   `_ensure_writable_dir`，工作目录不可写时自动回退临时目录并继续编译/审计，
   在 `environment.work_dir_fallback` 与 `limitations` 中说明；`_copy_tree`
   对不可读文件跳过而非整体崩溃。实测：`--work /proc/...` → exit 0、status=success。
9. **重复运行一致性**（对应"运行稳定性"）：两次独立 work/output 运行后比对
   `editable/` 下全部 6 个文件的 sha256，`identical=True`；写入
   `evidence/comparison.txt`「Repeat-run source determinism」。
10. **表格数值跨文件核验**（对应"改得对/表格数值"）：`provenance.audit_table_values`
    扫描所有 `.tex`（含 `\input` 的子文件）里的 `tabular/tabularx/longtable/array`，
    剔除列数/线宽/行距等结构数字后，把每个数值单元格回查材料；未匹配值进
    `uncertainty`(`unverified_table_value`) 且不改写。实测：三例表值 2/6/3 全匹配；
    `table_value_probe` 的 `99.9%` 被查出（rate 0.5）。输出 `table_value_report.json`
    与 `validation.table_value_*`、`deliverable_completeness.table_audit`。
11. **公式误报修正**（对应"改得对/公式"）：`equation`/`gather`/`multline` 内嵌套
    `aligned`/`array`/`matrix`/`cases`/`split` 时，合法的 `&` 不再被误报为
    `misplaced_alignment_tab`（新增 `NESTED_ALIGN_RX` 守卫）；裸 `&` 仍照常检出。
    实测 `aligned_in_equation` 探针：compile=True、math_issue_kinds=[]、
    misplaced=0；原 `example_compile` 裸 `&` 仍检出（line 28）。
12. **特殊字符误报修正**（对应"改得对/结果正确性"）：`_audit_specials` 在
    `\url`/`\path`/`\href` 首参与 `\newcommand` 参数（`#1`..`#9`、`##`）上不再误报
    `unescaped_specials`；先屏蔽 URL 再做注释剥离，避免 URL 内 `%` 被当成注释起点；
    `provenance.audit_numbers` 同步先屏蔽 URL，URL 内数字不再被当成事实数值。
    实测：`fp_url_macro_matrix`（URL+宏+矩阵+verbatim）specials=0；`url_number_provenance`
    数字 1/1、URL 内 999 未计入；真实 `variable_x`/`R&D` 仍检出。
13. **宽表列格式解析修正**（对应"改得对/表格列宽"）：`_audit_tables` 原先把
    `tabularx` 的 `{width}` 当列格式（列数=0），且正则无法处理
    `tabular*`/`longtable` 的嵌套 `@{\extracolsep{\fill}}`。改为按平衡花括号
    解析环境参数：`tabularx`/`tabular*` 取 `{width}{spec}`，`tabular`/`longtable`
    取 `{spec}`；`_spec_columns` 用平衡括号剥离 `@{..}`/`>{..}`/`<{..}`。
    实测：`tabularx_probe` 列数 3、检出 2 单元格坏行；`tabularstar_longtable_probe`
    列数 3/2、compile=True；`example_template` 仍为 5 列且报告 99.15pt 溢出。
14. **图片解析修正**（对应"结果正确性/配套文件"）：`lint` 现解析
    `\graphicspath{{dir/}}`，无扩展名时尝试 pdf/png/jpg/...，按各 graphicpath
    目录查找；`\includegraphics{result}` 命中 `figs/result.pdf` 不再误报。
    实测 `graphicspath_probe`：compile=True、image_issues=0；
    `B_missing_image` 仍被报告（manual=1）。
15. **行内 verbatim 与数学下划线误报修正**（对应"改得对/结果正确性"）：
    `util.blank_inline_verbatim` 统一屏蔽 `\verb`/`\lstinline`/`\mintinline`，
    `_audit_math` 与 `provenance` 同步使用，避免 `\verb|$x$|` 触发 `$` 奇偶误报、
    `\verb|999%|` 被当成事实数值；`_audit_specials` 不再把 math 环境内的 `_`
    下标、以及 `eqnarray` 的 `&` 当未转义（并把 `eqnarray`/`array`/矩阵等纳入
    math 环境）。实测：`verb_inline` specials=0、math=0、数字 1/1；
    `underscore_in_math` 只剩真实文本 `variable_x` 的 `_`。
16. **结构检查作用域修正**（对应"结果正确性/可核验性"）：`_audit_structure`
    只在主文件检查 `\documentclass`（子文件含 `\section` 不再误报缺失）；花括号
    计数忽略 `\{`/`\}`，`\left\{...\right.` 不再误报不配对；主文件真实缺
    `\documentclass` 仍报告。实测：`example_compile` structure_issues=0；
    `left_brace_right_dot` structure_issues=0；`missing_documentclass_main` 仍报。

## 最终判定汇总

- 所有评分点判定均为 **满足**；无"部分"或"缺失"残留。
- 本轮把三个"部分"改成"满足"：**结果正确性/改得对**（公式审计与安全修复补齐）、
  **结果完整性**（逐项完整性清单）、**复现得了**（模板/宏包/字体版本字段），
  并修掉唯一的硬限制违规（文件数 51→50）。
- 仍在 `uncertainty`/`manual_review` 中如实保留、且**故意不自动改**的项：
  - 无 `\label` 的编号公式（不能臆造标签）；
  - 双下标等会改变公式含义的错误（`math_doublesub` 探针：报告不臆改）；
  - 本机缺 `kpsewhich` 导致的宏包版本未解析（resolver=null，未编造）。
- 隐藏 3 案例未在本机出现：以上"满足"均以本地同接口样例的真实运行证据支撑，
  不冒充官方结果。

## 实测数字索引（均来自 evidence/ 真实运行）

| 数字 | 值 | 出处 |
|---|---|---|
| `example_compile` 公式问题 基线→技能 | 6 → 2 | `evidence/comparison.txt`；`evidence/example_compile/result.json` `comparison.delta` |
| `example_compile` 变更条数 | 12 | 同上 `changes` |
| `example_compile` 基线/技能编译成功 | False / True | `evidence/comparison.txt` |
| `example_template` 模板必填 基线→技能 | 6 → 0 | `evidence/comparison.txt` |
| `example_provenance` 数字匹配率 | 0.857（6/7） | `evidence/example_provenance/result.json` `validation` |
| `math_amsmath` 探针 公式问题 | 3 → 1，补 `amsmath` | `evidence/comparison.txt` 公式探针 |
| `write_material` 无源产出 | success / compile=true / pdf=true / sources=8 / 匹配率 1.0 | `evidence/comparison.txt` 材料探针 |
| 示例表值核验（compile/template/provenance） | 2/2、6/6、3/3，match_rate 1.0 | `evidence/*/result.json` `validation.table_value_*` |
| `table_value_probe` 异常表值 | values=2, matched=1, rate=0.5, 99.9% 标为 `unverified_table_value` | `evidence/comparison.txt`「Table-value provenance」 |
| 公式嵌套对齐误报 | `aligned_in_equation` 探针 misplaced=0、compile=True；裸 `&` 仍检出 | `evidence/comparison.txt`「false-positive guard probe」 |
| URL/宏特殊字符误报 | `fp_url_macro_matrix` specials=0；`url_number_provenance` 数字 1/1、URL 内数字不计入；真实 `_`/`&` 仍检出 | `evidence/comparison.txt`「URL/macro false-positive guard probes」 |
| 宽表列格式解析 | `tabularx_probe` 列数 3、坏行 2/3；`tabularstar_longtable_probe` 列数 3/2、compile=True | `evidence/comparison.txt`「Wide-table parsing probes」 |
| `\graphicspath` 图片解析 | `graphicspath_probe` compile=True、image_issues=0；真实缺图仍报告 | `evidence/comparison.txt`「Image-resolution probe」 |
| 行内 verbatim / 数学下划线 | `verb_inline` specials=0、math=0、数字 1/1；`underscore_in_math` 仅剩真实 `variable_x` | `evidence/comparison.txt`「Inline-verbatim / math-underscore」 |
| 结构检查作用域 | 子文件不误报缺 `\documentclass`；`\left\{...\right.` 不误报；主文件真缺仍报 | `evidence/comparison.txt`「Structure false-positive probes」 |
| 重复运行源码一致性 | editable 6 文件 sha256 完全一致 | `evidence/comparison.txt`「Repeat-run source determinism」 |
| 权限不足（work 不可写） | exit=0 / status=success / work_dir_fallback=True | `evidence/comparison.txt`「Permission handling」 |
| 模板版本 | `2024/01/01 v1.0 Example Journal class` | `evidence/example_template/result.json` `environment.template` |
| 文件数 / 总量 / 最大文件 | 50 / 712K / 60703 bytes | 终检命令 |
