# DONE

## 这个技能做什么

把一篇科研论文（PDF/文本）处理成**段落级 en→zh 双语对照结果**：抽取文本层 →
赋予稳定段号 `P0001…`（并把题注/表头/表行/公式单列）→ 抽取/锁定术语表 →
把数字·单位·引用·公式编号用 sentinel 保护 → Agent **分批生成译文** → 确定性核验
（完整率/逐类覆盖/术语一致率/数字·引用保留率/否定与限定保留率）→ 写出
`/app/output/result.json`。译文由 Agent 模型生成，其余全部由脚本强制与核验。

## 第二轮改了什么（对着 RUBRIC/FEEDBACK 逐条改到「满足」）

1. **翻译成为不可跳过的步骤**（修第一轮最危险的扣分点）：
   * 新增 `--batches DIR`：按字符预算（默认 3000）分批输出
     `batch_NN.md` + `batch_NN.todo.json` + `batches_index.json`；`--max-batches`
     会自动放宽字符预算，保证请求数不超过 64（`model_requests_reserved`）。
   * 新增 `--translations-dir DIR`：合并各批 `batch_NN.translations.json` 后装配核验。
   * `SKILL.md` 顶部写明 5 步强制流程与请求预算分配。
2. **补全「结果完整性」五要素**：分段器新增 `caption / table_header / table_row /
   equation`；公式编号 `(n)` 与 LaTeX 公式环境纳入 sentinel 保护；
   `verification.completeness.kind_coverage` 逐类证明「已产出」而非「已提及」。
3. **可核验性**：每段新增 `sentence_spans[]`（句级字符偏移）与
   `translation_basis[]`（命中术语 / 受保护 token / 段号页码对齐）；
   `bilingual.md` 同步显示。
4. **使用增益写成公平对照协议**：新增 `references/07_gain_protocol.md`
   （同输入、同 glossary、基线由基础 Agent 产生、指标定义、复现命令），
   并声明本地基线是示意性替代、官方数字由平台生成。
5. 示例 PDF 扩为 **13 段**（含 2 题注、1 表头、2 表行、1 公式编号）；自测扩到 **94 项**。
6. **请求预算硬保证**：修正贪心分批在「大量超长段」时可能超过 `--max-batches` 的缺陷，
   现在会逐步放宽 `effective_chars_per_batch` 直到批数 ≤ 上限，并在
   `batches_index.json` 记录 `request_budget_ok`（自测含 200×3000 字符压力用例）。
7. **LaTeX 源增强**：多行 `\begin{equation}…\end{equation}` 作为单个 equation 段，
   `\cite{}`、`\ref{}`、`\tag{}`、`\label{}` 纳入 sentinel 保护（译文仍保留编号与引用）。
8. **回填容错 + 未译显式标注**：`--translations-dir` 现在接受
   `batch_NN.translations.json` / `batch_NN.json` / 单个 `translations.json`，
   忽略未填写的 `.todo.json` 模板，并把 JSON `null` 归一为空串（避免 "None" 被当成译文）；
   每段新增 `untranslated` 布尔与 `verification.untranslated_marked[]`，
   `[UNTRANSLATED]`/`[未译]`/残留 sentinel 一律进 `manual_review`。
9. **修复 `case.glossary` 为列表时的崩溃**：原实现对 list 调用 `os.path.exists` 抛
   `TypeError`；现接受路径字符串 / 内联 dict / 内联 `[{source,target}]` 列表，
   非路径类型不再进文件系统检查（新增自测：inline list 术语可锁定）。
10. **新增两个可测块**：`traceability.coverage_rate`（示例 13/13=1.0，可核验性的
    量化指标）与 `efficiency`（0 模型请求、10 次术语命中、23 个受保护 token、
    13 段、manual_review 数），补上「效率增益/可核验」的实测数字。
11. **可选问答（回答问题，也给出依据）**：`case.questions/qas` 存在时，脚手架输出
    `questions_worksheet.md`（按词面重叠确定性检索候选段落+页码），装配时读取
    `answers.json`/`--answers`，在 `result.questions[]` 给出 `answer` 与
    `evidence{paragraphs,pages,matches}`；未答/无匹配写入 `uncertainty`。
12. **长文稳定性实测**：新增 40 页 / 200+ 段的长文压力用例，验证段号唯一且连续、
    页号保留、完整率 1.0、批数 ≤ 48（`evidence/11_longdoc.txt`）。
13. **关系核验补全（因果/让步 + 假否定剔除）**：`verify.py` 在否定/限定之外新增
    causal 与 concessive cue 核验；并剔除「不同/不断/不仅/不过」等含“不”但非否定的词，
    修正基线「不过」被误判为保留否定的问题。基线 relations 0.6667、技能 1.0（+0.3333）。
14. **数字/引用改为按段落核对 + 幂等自测**：原实现按全文多重集比对，数字被挪到
    别的段落仍算保留；现按段汇总，`numbers/citations.per_paragraph_missing` 点名段号，
    `manual_review` 带 id（新增 `citation_missing`）。新增「数字跨段移动」与
    「两次相同输入复跑结果一致」自测；基线 manual_review 14、扰动 9。
15. **「格式不认识」不崩溃**：坏 JSON / 根不是对象的 `case.json` 现在返回
    `status=unable` + 原因并仍写 `result.json`、exit 0；`src/reproduce.py` 对任何
    未预期异常写 emergency result 并 exit 0（不抛栈）。新增自测含 CLI 端到端检查。
16. **术语跨位置可核验**：`glossary.locked[].kinds` 记录术语出现的段落类型
    （title/heading/paragraph/caption/table/equation），图注等非正文位置的术语
    也被一致性检查覆盖；新增「图注中术语不一致被点名」自测。
17. **可复用题集与评分表**：新增 `references/08_reuse_checklist.md`（术语表模板、
    12 行验收/自评分表、新学科适配与扩展步骤），别人无需联系作者即可在新学科复用。
18. **language_pair 修复**：`source_language`+`target_language`（或 `language`
    字典）现在合成 `en->zh`，不再误返回单语言；新增 4 项自测。
19. **问答答案格式 + 越界段号**：`answers.json` 现接受 `{Qid:答}`、
    `{"answers":[{id,answer}]}`、顶层列表三种（原列表分支读不到 `answer` 字段）；
    翻译含源文不存在的段号会以 `stray_id` 进 `manual_review`。新增 2 项自测。

## 我实际跑通的命令与结果（真实执行，日志在 evidence/）

```bash
# 0) 脚手架 + 分批（默认预算 1 批，预留 63 次请求）
python3 src/reproduce.py --case examples/case.json --out /tmp/.../scaffold.json \
        --batches /tmp/.../batches
#  -> status=needs_translation, segments=13, kinds={title1,heading3,paragraph2,
#     caption2,table_header1,table_row2,equation1,reference1}, locked=7
#     (evidence/01_scaffold_example.txt)

# 1) 装配 + 核验
python3 src/reproduce.py --case examples/case.json --out examples/expected_output/result.json \
        --translations examples/translations.json
#  -> status=success; completeness 13/13=1.0; terminology 10/10=1.0;
#     numbers 20/20=1.0; citations 2/2=1.0; relations 2/2=1.0; tokens 23/23=1.0;
#     overall=1.0; manual_review=0  (evidence/02_assemble_example.txt)

# 2) 强制分批→回填→装配（小预算展示多批）
python3 src/reproduce.py --case examples/case.json --out /tmp/.../s.json \
        --batches /tmp/.../b2 --batch-chars 350 --max-batches 8   # 13 段 -> 2 批
# 写入 batch_NN.translations.json 后：
python3 src/reproduce.py --case examples/case.json --out /tmp/.../final.json \
        --translations-dir /tmp/.../b2
#  -> status=success, overall=1.0, missing=[]  (evidence/09_batches.txt)

# 3) 同案例对照
python3 examples/run_comparison.py
#  -> terminology 0.6->1.0; citations 0.5->1.0; completeness 1.0->1.0;
#     overall 0.8333->1.0; perturbed overall 0.7833 (evidence/03_comparison.md)

# 4) 异常输入（缺文件/空文本/扫描件/无译文）
#  -> 全部 exit 0；unable/unable/unable/needs_translation 并写明原因
#     (evidence/04_robustness.txt)

# 5) 自测套件
python3 scripts/selftest.py
#  -> 94/94 checks passed, exit 0  (evidence/07_selftest.txt)

# 6) 真实两页 PDF 跨页接续
python3 src/reproduce.py --case examples/multipage_case.json --out /tmp/.../mp.json
#  -> 2 页；跨页段落合并为一段、记在第 1 页  (evidence/08_crosspage_pdf.txt)

# 7) 全新副本复跑
cp -r /work/out /tmp/opencode/fresh2 && python3 /tmp/opencode/fresh2/src/reproduce.py \
      --case /tmp/opencode/fresh2/examples/case.json \
      --out /tmp/opencode/fresh2_out/result.json \
      --translations /tmp/opencode/fresh2/examples/translations.json
#  -> exit 0，输出与包内 examples/expected_output/result.json 逐字段一致（仅时间戳不同）
```

## 打包统计（本轮交付时实测）

* 文件总数 **46**（文本文件 **44**，另有 2 个示例 PDF），≤50。
* 单文件最大 `scripts/pipeline.py` 约 24.8KB，≤500KB；总量约 324KB，≤2MB。
* 顶层有 `SKILL.md`；无 `__pycache__`、无 `*.pyc`；无符号链接。

## 没做到 / 诚实声明

* **没有跑过平台 3 个固定隐藏案例**（我拿不到），因此没有对它们的任何分数。
  官方「基础 Agent vs Skill Agent」增益由平台生成；本包只提供技能本体、
  同一套核验器与可复现协议（`references/07_gain_protocol.md`）。
* `RESULTS.md` 里的基线是**示例上的示意性自由翻译**（无术语锁定、无 sentinel），
  用于演示并校准核验器，不是某个模型在正式案例上的实测，也不是基准分数。
* 数字保留率在本地示例上 baseline 与 skill 同为 1.0（基线恰好保留了数字），
  如实报告而非隐藏；扰动列证明数字检测器有效。
* 双栏/图像表格/公式为图片仍有限：内置解析器启发式，图像表格与扫描件按设计
  降级为 `unable` 并提示 OCR/人工接管。
* 无公开仓库，`GITHUB_URL.txt` 写 `N/A`（不编链接，额外 5 分不主张）。

## ENTRY-FIX

**原来怎么定位**：`src/reproduce.py` 用
`HERE = dirname(__file__)`、`ROOT = dirname(HERE)`，然后只把
`ROOT/scripts` 放进 `sys.path`。在开发目录可用，但平台打包后技能内容位于
`outputs/scripts/`、入口被复制到包顶层 `src/reproduce.py`，此时
`ROOT/scripts` 不存在，`import pipeline` 抛 `ModuleNotFoundError`、退出码 1。

**先复现的现象**（修复前，按 `/tmp/bsim` 布局）：
`python3 src/reproduce.py --help` → `ModuleNotFoundError: No module named 'pipeline'`，`exit=1`。

**改成了什么候选表**：入口改为按顺序探测含 `pipeline.py` 的目录并加入
`sys.path`：`$SKILL_SCRIPTS`（最高优先）→ `ROOT/scripts` →
`ROOT/outputs/scripts` → `ROOT/results/scripts` → `HERE/scripts` →
`cwd/scripts` → `cwd/outputs/scripts`，再向上最多 4 层各加
`scripts` / `outputs/scripts` / `results/scripts`。全部候选去重；找不到时把
**搜过的所有路径**打印到 stderr 再 `exit 2`，不静默失败。其余逻辑未改。

**三种布局的实际 exit code**（均在最终代码上实测）：

| 布局 | 命令 | 实际 exit |
|-|-|-|
| 开发目录 `/work/out` | `python3 src/reproduce.py --case examples/case.json --out … --translations examples/translations.json` | **0**（status=success） |
| 全新副本 `/tmp/opencode/f14` | 同上 | **0**（status=success） |
| 提交包布局 `/tmp/bsim` | `python3 src/reproduce.py --help` | **0**（无 ModuleNotFoundError） |
| 提交包布局 `/tmp/bsim` | `python3 src/reproduce.py --case /tmp/bsim/outputs/examples/case.json --out … --translations …` | **0**（status=success） |

回归检查：`python3 scripts/selftest.py` → **94/94 passed**；未新增文件（仍 49 个）；未提交。

## PHASE3

本轮对照 `/work/ref/buct/01-literature-translation` 逐项自查（详见 `/work/GAP.md`），并在 3 篇真实 arXiv 论文上实跑（详见 `/work/REAL-RUN.md`，PDF 只在 `/work/papers/`）。**改了什么**：① 入口新增 `--self-test`（打印 `SELF-TEST OK 94/94`）、`--version`、`--in` 别名、`--json`、`--strict`；② 新增根目录 `verify.sh`（一键自检+示例装配+help/version）与 `SUMMARY.md`（一页速览）；③ 结果新增 `missing_fields`、`source.pdf_engine`，并在重活前先写 `status=partial` 占位（超时/中断也有结果）；④ 真实 PDF 暴露并修掉两个 bug：内置引擎按 `/Type /Page`+`/Contents` 重建页树（BERT 44→16 页、Attention 43→15、RoBERTa 14→13），TJ 数组负数 kerning 补空格并按 y 坐标换行（词不再粘连、styled run 不再拆词）。**验证命令**：`bash verify.sh`（最后一行 `verify: PASS`）、`python3 src/reproduce.py --self-test`（`SELF-TEST OK 94/94`）、开发树 `/work/out`、`outputs+results` 包布局、`/tmp/bsim` 三种布局实跑均 **exit 0**；真实三篇 scaffold 均 exit 0（439/362/570 ms），BERT 10 段手工翻译装配 exit 0（status=partial，tokens 5/5=1.0）。**包规格**：49 文件（47 文本+2 示例 PDF）、最大文件 <500 KB、总计 <1 MB、顶层 `SKILL.md`、无 `__pycache__`/`*.pyc`、入口不写死本机路径。**还没做**：平台 3 个隐藏案例拿不到，未测其分数；未提供 PyMuPDF 原生对照（沙箱无该库，不编数字）；122 篇级真实语料未跑（只跑 3 篇）；双栏 bbox 重排、标题跨行合并、编号公式全量识别仍未做（原因见 GAP/REAL-RUN）；未提交。

## PHASE4

本轮直接对着评分表改包：① 把状态拆成 `parse.status`（ok/partial/failed，输入能否读）与 `case_status`（complete/incomplete/blocked/failed，合同答没答完），骨架一律 `incomplete`；答不出的必填项写 `missing_information{field,type,detail}` 并记 `blocked`，只有全部必填字段通过证据校验才 `complete`，顶层 `status=success` 仅在 `complete` 时出现。② 每条答案带 `{page, quote}`，`answer_evidence` 回原文逐字核对 quote、核对答案数字能在 quote 中找到、表格行核对 `table/row/column/value`（示例实测 13/13 quote、20/20 数字、3/3 表格）；新增带页码的 `document_structure`、逐条 pass/fail 的 `verification.checks`（8 条）、以及合同字段在结果根的镜像。③ `SKILL.md` 改为 `## Workflow`（编号 1–8）→ `## Validation`（7 条）→ `## Failure modes`（症状→动作）+ `## Budget`（900 秒/64 请求），并在第 1 步明写“逐条读 output contract，抠出确切文件名/列名/JSON key”。④ 新增 `output_contract_resolution`，语义只来自精确输出键或合同 description，未覆盖字段不猜、记 `missing_information`/`blocked`。**验证命令**：`bash verify.sh`（`SELF-TEST OK 94/94`，`verify: PASS`）、`python3 src/reproduce.py --self-test`；三种布局（开发树、`outputs+results`、`/tmp/bsim`）均 exit 0；全新副本 `/tmp/phase4_fresh` 跑示例 exit 0。**包规格**：49 文件（47 文本+2 示例 PDF）、总计 424 KB、最大文件 <500 KB、顶层 `SKILL.md`、无缓存、无硬编码本机路径。**还没做**：平台隐藏案例分数拿不到；真实 PDF 的双栏 bbox 重排/标题跨行合并/编号公式全量识别仍有限（见 GAP/REAL-RUN）；`GITHUB_URL.txt` 仍为 N/A，未编造、未提交。

全新副本 `/tmp/phase4_fresh` 运行示例（exit 0）的真实末尾 15 行：

```console
parse.status = ok | case_status = complete | status = success
contract fields = 8 | unresolved = []
answer_evidence checked/verified = 13 / 13
numbers_checked/verified = 20 / 20
table_checked/verified = 3 / 3
document_structure sections = 3 | captions = 2 | equations = 1 | refs = 1
CHECK pass required_fields_nonempty - 0 missing required field(s)
CHECK pass contract_coverage - unresolved: none
CHECK pass quote_verbatim - 13/13 answers have a verbatim source quote
CHECK pass number_grounding - 20/20 answer numbers found in the quote
CHECK pass table_consistency - 3/3 table rows have table/row/column/value
CHECK pass page_range - all page numbers within 1..1
CHECK pass missing_information_declared - declared 0 missing item(s)
CHECK pass translation_completeness - completeness_rate=1.0
missing_information = []
```
