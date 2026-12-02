# DONE — honest completion report (round 2)

## What this skill does

`latex-doctor` takes a LaTeX case (`/input/case.json`, `/input/task.md`, project
and materials) and runs a deterministic pipeline: discover the main `.tex` →
compile with the detected engine → parse all reachable errors → apply only bounded,
explainable repairs → recompile until convergence → audit references, citations,
tables, **formulas**, template fields and number provenance → deliver an editable
project, PDF (when an engine exists), diff, change ledger and `/app/output/result.json`.

Core entry: **`src/reproduce.py`**. Core logic: **`scripts/pipeline.py`** plus
`compile.py`, `repair.py`, `lint.py`, `provenance.py`, `discover.py`.

## What changed in round 2 (vs round 1)

1. **File-count limit fixed.** Round 1 had 51 files (> 50). Deleted `PLAN.md`
   (its design-plan content is now in `README.md`), merged
   `references/provenance.md` into `references/reproducibility.md`, and added this
   round's `AUDIT.md`. Final tree: **50 files**.
2. **Formula audit completed.** `scripts/lint.py:_audit_math` now covers multi-line
   alignment, numbering/`\label`/`\eqref`, repeated and unbraced sub/superscripts,
   upright SI units, theorem/proof declarations and the `amsmath` chain (previously
   only `$`/`\left`/environment balance).
3. **Safe formula repair added.** `scripts/repair.py:fix_math` performs only
   meaning-preserving fixes (`$$`→`\[\]`, `eqnarray`→`align`, `x^12`→`x^{12}`,
   `3 kg`→`3\,\mathrm{kg}`, illegal `&` in `equation`, add `amsmath`), each recorded
   in the change ledger. Meaning-changing cases stay in `manual_review`/uncertainty.
4. **Versions for reproduction.** `environment` now records template version
   (`\ProvidesClass`), package versions (via `kpsewhich`) and font resolution (via
   `fc-match`), plus `reproducibility.template_version`. Missing resolvers are `null`.
5. **Itemised completeness.** `result.json.deliverable_completeness` lists every
   required element (editable tex, PDF, change ledger, fact map, number provenance,
   template fields, refs/cites, tables, math, uncertainty, reproduction info, files).
6. **Formula example.** `examples/example_compile` now exercises `$$`, `eqnarray`,
   `x^12`, `10 kg`, a misplaced `&` in `equation`, a label-less numbered equation and
   a theorem/proof.
7. **Material-only authoring (ROUND2 point 2).** When the input has material but **no
   `.tex`**, the pipeline no longer stops at "partial / nothing produced". It builds a
   compilable draft (`_scaffold_from_materials`): every body sentence is an escaped
   copy of a material line with `% SRC: file#Lnn`, headings become sections, bullet
   runs become itemize; title/author/keywords are taken only if present in the
   material. The draft is flagged in uncertainty/manual_review/limitations for polish.
8. **Standard-class version.** When the class file is not in the project (article,
   report, ...), `lint` resolves it with `kpsewhich` and records its `\ProvidesClass`
   version (resolver absent → honest `null`).
9. **Permission handling (reliability).** `pipeline._ensure_writable_dir` falls back
   to a temp work dir when the requested one is read-only/unwritable, and `_copy_tree`
   skips unreadable files instead of aborting. Measured: `--work
   /proc/definitely_not_writable/work` → exit 0, `status=success`,
   `work_dir_fallback=true`, reason in `limitations`.
10. **Repeat-run determinism.** Two independent runs (separate work/output dirs)
    produce byte-identical `editable/` sources: 6 files, sha256 match. Recorded in
    `evidence/comparison.txt`.
11. **Table-value provenance across files ("表格数值").** `provenance.audit_table_values`
    scans every `tabular/tabularx/longtable/array` body in all `.tex` files (including
    `\input`-ed chapters), strips structural digits, and matches each numeric cell to
    the material. Unmatched values become `uncertainty` `unverified_table_value` and
    are never rewritten. Measured: examples 2/2, 6/6, 3/3 (rate 1.0); a probe table
    cell `99.9%` is caught (rate 0.5). Output `table_value_report.json`.
12. **Formula false-positive fix.** A nested `aligned`/`array`/`matrix`/`cases`/
    `split` inside `equation`/`gather`/`multline` legally uses `&`; it is no longer
    reported as `misplaced_alignment_tab` (`NESTED_ALIGN_RX` guard). A bare `&` is
    still detected (example_compile line 28). Probe `aligned_in_equation`:
    `compile=True`, `misplaced_alignment_tab=0`.
13. **Special-character false-positive fix.** `\url`/`\path`/`\href` first arguments
    and macro parameters (`#1`..`#9`, `##`) are no longer reported as
    `unescaped_specials`; URLs are blanked before comment stripping so a `%` inside a
    URL is not treated as a comment, and `provenance` no longer counts digits inside
    `\url`. Genuine `variable_x` / `R&D` are still flagged. Probes:
    `fp_url_macro_matrix` specials=0; `url_number_provenance` numbers 1/1, URL `999`
    not counted.
14. **Wide-table column parsing.** `_audit_tables` now parses environment arguments
    with balanced braces: `tabularx`/`tabular*` use `{width}{spec}`, `tabular`/
    `longtable` use `{spec}`, and `@{\extracolsep{\fill}}` no longer inflates the
    column count. Probes: `tabularx_probe` → 3 columns, 2-cell bad row detected;
    `tabularstar_longtable_probe` → 3/2 columns, `compile=True`.
15. **Image resolution.** `lint` parses `\graphicspath{{dir/}}` and tries standard
    image extensions when none is given, so `\includegraphics{result}` resolving to
    `figs/result.pdf` is not reported missing. A genuinely absent graphic is still
    reported (`B_missing_image`, manual=1). Probe: `graphicspath_probe` →
    `compile=True`, `image_issues=0`, PDF rendered.
16. **Inline verbatim / math underscore false positives.** `util.blank_inline_verbatim`
    blanks `\verb`/`\lstinline`/`\mintinline` in `_audit_math`, `_audit_specials` and
    `provenance`; math-environment `_` subscripts and `eqnarray` `&` are no longer
    flagged. Probes: `verb_inline` specials=0, math=0, numbers 1/1;
    `underscore_in_math` leaves only the genuine text `variable_x` underscore.
17. **Structure audit scope.** `\documentclass` is only required in the main file
    (included section files are not flagged), and brace counting ignores `\{`/`\}` so
    `\left\{...\right.` is not falsely unbalanced. A main file genuinely missing
    `\documentclass` is still reported. Probes: included_subfile structure=0,
    left_brace_right_dot structure=0, missing_documentclass_main still flagged.

## Commands actually run (not claims)

From `/work/out` (engine `tectonic 0.15.0` in `/opt/tectonic`):

```bash
PATH=/opt/tectonic:$PATH python3 src/reproduce.py \
  --case examples/example_compile/input --output /tmp/r2/example_compile/out \
  --work /tmp/r2/example_compile/work
# exit 0; status=success; compile_success=True; 12 changes; math issues 6->2; PDF produced

PATH=/opt/tectonic:$PATH python3 src/reproduce.py --case examples/example_template/input ...
# exit 0; status=success; 6 sourced template fields added; 6->0 missing fields

PATH=/opt/tectonic:$PATH python3 src/reproduce.py --case examples/example_provenance/input ...
# exit 0; status=success; 6/7 numbers matched; 91.2% flagged unverified

PATH=/opt/tectonic:$PATH python3 scripts/baseline.py --case examples/example_compile/input ...
# exit 0; baseline success=False, error_count=1 (first: Misplaced alignment tab), no PDF

# formula probes (see evidence/comparison.txt):
#   align+eqref without amsmath -> skill compile OK, adds amsmath, math 3->1
#   double subscript -> flags double_script + manual_review, does NOT rewrite meaning
#   aligned inside equation -> compile OK, misplaced_alignment_tab=0 (valid & not flagged)
#   URL+macro+matrix probe -> compile OK, unescaped_specials=0;
#   URL digits not counted as claims (numbers 1/1)
#   tabularx/tabular*/longtable probes -> columns parsed 3/3/2, bad row detected
#   \graphicspath{{figs/}} + \includegraphics{result} -> compile OK, image_issues=0
#   inline \verb|$x$| / \verb|999%| -> specials=0, math=0, numbers 1/1;
#   equation subscripts / eqnarray & not flagged (only genuine text `_` remains)
#   structure probes: included subfile structure=0, \{...\right. structure=0,
#   main missing \documentclass still flagged

# material-only writing probe (no .tex input):
#   input note.md only -> status=success, compile=True, pdf=True,
#   drafted_from_material.sources=8, number_match_rate=1.0,
#   uncertainty=[auto_draft_from_material], manual_review=[auto_draft]

# abnormal inputs (no engine, empty dir, malformed case.json, PDF-only):
# all exit 0 and write an honest result.json (status partial/success)

# permission + determinism probes (see evidence/comparison.txt):
#   --work /proc/definitely_not_writable/work -> exit 0, status=success,
#     work_dir_fallback=true, limitation recorded
#   two independent runs -> editable/ 6 files sha256 identical=True

# table-value provenance probe:
#   table cell "99.9%" absent from note -> values=2, matched=1, rate=0.5,
#   reported in uncertainty as unverified_table_value (not rewritten)

# final fresh-copy verification:
cp -a /work/out /tmp/fresh_r2 && (remove __pycache__) && cd /tmp/fresh_r2
PATH=/opt/tectonic:$PATH python3 src/reproduce.py \
  --case examples/example_compile/input --output /tmp/fresh_r2_run/out --work /tmp/fresh_r2_run/work
# exit 0; status=success; compile_success=True; changes=12; refs/cites=0; math issues=2
# a second consecutive run sharing the same --work dir also reached success, changes=12
```

Real measured outputs are in `evidence/` and summarised in `RESULTS.md`; the
comparison table is `evidence/comparison.txt`. The rendered example PDF was
`evidence/example_compile/compiled_main.pdf`; it is **not shipped** in the submission
package (`.pdf` is outside the pre-check whitelist) and is regenerable from the
recorded command in `evidence/example_compile/result.json` → `compile.commands[0]`.

## Results (from the runs above)

- `example_compile`: baseline stops at the first math error and produces no PDF; the
  skill takes 3 repair rounds + final compile, applies 12 traceable changes (5 of them
  formula fixes), reaches 0 errors and produces a PDF; formula issues 6 → 2.
- `example_template`: both compile, but the skill adds 6 source-annotated required
  fields (missing 6 → 0) and reports the duplicate label / 99.15 pt overfull table
  without scaling.
- `example_provenance`: skill audits 7 numeric claims, matches 6, and flags `91.2%`
  as `unverified_number` rather than rewriting it.
- Formula probes: missing-`amsmath` case fixed (compile OK, math 3→1); double
  subscript deliberately reported, not rewritten.
- Abnormal inputs: no-engine → `partial`; empty input → `partial`; malformed
  `case.json` → recovers and compiles; PDF-only → `partial` + `pdf_not_extracted`.
- Material-only writing: input with `note.md` and no `.tex` → `success`, compiles,
  PDF rendered, 8 source-annotated lines, number match rate 1.0, flagged for polish.
- Permission: requested work dir not writable → falls back to a temp dir and still
  produces `success` + PDF, with the reason recorded in `limitations`.
- Determinism: two independent runs produce byte-identical `editable/` sources
  (6 files, sha256 match).
- Table values: examples check 2/2, 6/6, 3/3 cells (rate 1.0); the `99.9%` probe cell
  is flagged `unverified_table_value` instead of being silently kept.
- Formula guard: `aligned` inside `equation` compiles with `misplaced_alignment_tab=0`
  (valid `&` not flagged), while a bare `&` is still detected.
- Special chars: URL/macro/matrix probe compiles with `unescaped_specials=0`; digits
  inside `\url` are not counted as claims, while genuine `_`/`&` are still detected.
- Wide tables: `tabularx`/`tabular*`/`longtable` column specs are parsed correctly
  (3/3/2 columns), so column mismatches in wide-table environments are detected.
- Images: `\graphicspath{{figs/}}` + `\includegraphics{result}` compiles with
  `image_issues=0`; a genuinely missing graphic is still reported.
- Inline verbatim / math: `\verb|$x$|`/`\verb|999%|` gives specials=0, math=0,
  numbers 1/1; equation subscripts and `eqnarray` `&` are not flagged.
- Structure: included subfiles and `\left\{...\right.` are not flagged; a main file
  genuinely missing `\documentclass` still is.

## What was NOT done / limits

- The platform's 3 hidden cases and its official base-Agent runs were not accessible
  here. All examples in this package are **synthetic examples I authored**, clearly
  labelled as such; they are not official case results.
- The fair comparison uses a deterministic single-pass baseline (`scripts/baseline.py`),
  not the platform's base Agent. It is reproducible but is a lower bound, not the
  official gain measurement.
- `kpsewhich` is absent in this authoring image, so **package versions are reported as
  unresolved** (resolver `null`), not guessed. `fc-match` is available; the examples
  request no `fontspec` fonts, so no font match is recorded.
- The authoring container has no TeX distribution; `tectonic 0.15.0` (static binary,
  recorded in every result) provides real compilation evidence. The pipeline
  auto-detects `latexmk/tectonic/xelatex/lualatex/pdflatex` on the evaluation image.
- No OCR. Scanned PDFs are flagged, not guessed. Proprietary `.cls/.sty` or missing
  fonts cannot be recreated and are reported as manual items.
- Meaning-changing math (double subscript, bad math delimiter, renumbering) is
  reported, never auto-edited. Complex macro errors and scientific rewriting remain
  for a human/agent decision.
- The material-only draft is a **verbatim, escaped, source-annotated scaffold** — it
  compiles and is fully traceable, but it does not paraphrase, translate or improve
  the prose. Polishing/translation is left to the author/agent, within the 64-request
  budget; the pipeline re-compiles and re-audits whatever the agent writes in
  `/app/work/draft/`.
- No public GitHub repository was created; `GITHUB_URL.txt` is honestly `N/A`.

## Package self-check (measured just before hand-off)

```
total files       = 50      (<= 50 limit)
package size      = 712K    (< 2 MB)
largest file      = scripts/pipeline.py, 60703 bytes (< 500 KB)
symlinks          = 0
__pycache__/*.pyc = none
required files    = SKILL.md, README.md, RESULTS.md, AUDIT.md, arm_manifest.json,
                    src/reproduce.py, GITHUB_URL.txt, DONE.md,
                    scripts/, references/, examples/, evidence/ — all present
```

Final fresh-copy runs (`/tmp/final_fresh9`, copied from `/work/out` after this round):
- `example_compile`: exit 0, `status=success`, `compile_success=True`, 12 changes,
  0 unresolved refs/cites, math issues 2, table values 2/2.
- `example_template`: exit 0, `status=success`, table values 6/6 (rate 1.0).
- material-only (`note.md`, no `.tex`): exit 0, `status=success`, `compile=True`,
  `pdf_rendered=True`, `drafted_from_material=True`.
- table-value probe (`99.9%` absent): exit 0, `status=success`, table values 1/2,
  flagged `unverified_table_value`.
- `aligned` inside `equation`: exit 0, `status=success`, `math_issue_kinds=[]`
  (valid `&` not falsely flagged).
- wide tables: `tabularx` probe exit 0, 3 columns with a 2-cell bad row detected;
  `tabular*`/`longtable` probe exit 0, columns 3/2, `compile=True`.
- `\graphicspath{{figs/}}` + `\includegraphics{result}`: exit 0, `status=success`,
  `image_issues=0`.
- inline `\verb|$x$|` / `\verb|999%|`: exit 0, `status=success`, specials=0,
  math=0, numbers 1/1.
- `\left\{...\right.` probe: exit 0, `status=success`, structure_issues=0;
  included subfile not flagged, main missing `\documentclass` still is.
- unwritable work dir (`--work /proc/no_such/work`): exit 0, `status=success`,
  `work_dir_fallback=true`.
A second run in the same work dir also succeeded with 12 changes (clean build
directory each time, so a stale PDF cannot be mistaken for a new success).

## ENTRY-FIX

**Symptom (reproduced first).** `src/reproduce.py` used
`SKILL_ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(SKILL_ROOT))`
and then `from scripts import pipeline`. In the submission bundle the entry is copied
to the package top (`/tmp/bsim/src/reproduce.py`) while the code lives in
`outputs/scripts/`, so `SKILL_ROOT` (`/tmp/bsim`) has no `scripts/`. Before the fix:

```
cd /tmp/bsim && python3 src/reproduce.py --help
# ModuleNotFoundError: No module named 'scripts'   exit=1
```

**Fix (in-place, `src/reproduce.py` only).** Because the entry uses the package import
`from scripts import pipeline`, it now searches candidate **parent** dirs (the dir that
*contains* `scripts/`) instead of assuming `ROOT/scripts`:

- `SKILL_SCRIPTS` (explicit override; its parent used when it points at `scripts/`);
- `ROOT`, `ROOT/outputs`, `ROOT/results` (dev / ARM bundle / platform mirror);
- `HERE`, `HERE/outputs`, `HERE/results`;
- `CWD`, `CWD/outputs`, `CWD/results`;
- a bounded walk up from `HERE` (≤4 levels) adding `<anc>`, `<anc>/outputs`,
  `<anc>/results`.

The first candidate where `scripts/pipeline.py` (the first imported module) exists is
inserted into `sys.path`, and `SKILL_ROOT` is set to that parent so `examples/` and
`evidence/` defaults resolve in the bundle too. If nothing is found, it prints every
searched `.../scripts` path and exits `2` (no silent failure, no traceback).

**Measured exit codes (three layouts).**

| layout | command | exit |
|---|---|---|
| dev `/work/out` | `python3 src/reproduce.py --help` | 0 |
| dev `/work/out` | run `example_compile` (`--case ... --output /tmp/entry_run/out --work ...`) | 0 (`status=success`) |
| fresh copy `/tmp/entry_fresh` | `--help` / run `example_compile` | 0 / 0 (`status=success`) |
| submission bundle `/tmp/bsim` (`outputs/`+`results/`, entry at top `src/`) | `python3 src/reproduce.py --help` | **0** (no `ModuleNotFoundError`) |
| submission bundle `/tmp/bsim` | run using `outputs/examples/example_compile/input` | 0 (`status=success`) |
| orphan dir (no `scripts/` anywhere) | `python3 src/reproduce.py --help` | 2, prints all searched paths |

The `/tmp/bsim` build followed the required steps exactly:
`mkdir -p /tmp/bsim/{src,outputs,results}`; `cp -r /work/out/. /tmp/bsim/{outputs,results}/`;
`cp /tmp/bsim/outputs/src/reproduce.py /tmp/bsim/src/reproduce.py`; then
`cd /tmp/bsim && python3 src/reproduce.py --help`. No files were added to the package
(remains 50/50); only `src/reproduce.py` and this `DONE.md` section changed. Existing
dev and fresh-copy usage still exits 0 (no regression).

## PHASE3

**本轮改了什么。** (1) 入口新增 `--self-test`（离线，打印 `SELF-TEST OK 19/19`）、
`--version`、`--in/--out` 别名、`--json`（机器可读副本）、`--strict`（非 success 返回 1），
并在重活前先写一份 `status=partial` 的 `result.json` 以保超时也有产物。(2) 新增根目录
`verify.sh`（一键：self-test + 三个示例 + `--help`，无本机绝对路径）与一页 `SUMMARY.md`。
(3) 用两篇真实 arXiv 论文的官方 LaTeX 源码实跑，暴露并修了真 bug：`px` 非法长度单位→`bp`；
有 `.bbl` 无 `.bib` 时改用 `\input{X.bbl}` 且把 `.bbl` 的 `\bibitem` 计为已解析；内联
`thebibliography` 的 `\bibitem` 计为引用；抽取 refs/cites/labels 前先剥 `%` 注释；
tectonic 的 `error: <stem>:<line>` 归属到真实源文件。(4) 为守住 50 文件上限，把
`references/templates.md` 合入 `references/references-citations.md`、删除冗余的
`evidence/example_compile/pipeline.log`，腾出名额给 `verify.sh`/`SUMMARY.md`。

**验证命令与实测结果（刚跑）。**
```bash
cd /work/out
python3 src/reproduce.py --self-test      # SELF-TEST OK 19/19 (rc=0)
bash verify.sh                            # verify: PASS (rc=0)
# 三种布局实跑 example_compile，均 rc=0 status=success changes=12：
#   开发树      python3 src/reproduce.py --case examples/example_compile/input ...
#   outputs+results  python3 outputs/src/reproduce.py --case outputs/examples/example_compile/input ...
#   /tmp/bsim   python3 src/reproduce.py --case outputs/examples/example_compile/input ...
find . -type f | wc -l                    # 50
du -sh .                                  # 712K
# 最大文件 scripts/pipeline.py = 60703 bytes (<500KB)；顶层 SKILL.md 存在；0 symlink/缓存
```
真实论文（详见 `/work/REAL-RUN.md`，PDF 只在 `/work/papers/`）：BERT 1810.04805 由
基线 1 error（`bert.tex:44`）修到 **success**，PDF 532,273 B、日志 18 页、2 changes、
0 unresolved；Attention 1706.03762 **success**，PDF 1,294,327 B、日志 15 页、0 changes、
0 unresolved；仅 PDF 无 `.tex` 的用例如实 `partial` + `pdf_not_extracted`。

**还没做 / 做不到。** 没有独立 benchmark `manifest.json` + 缺陷注入器、没有 unittest
套件、没有 `verify.ps1`（未在 Windows 实测）；真实语料是 2 篇 LaTeX 源码 + 1 个 PDF-only
失败例，不是上百篇；本机只有 `tectonic`、没有 PDF 文字抽取工具，故跨发行版一致性与
PDF-only 解析不作保证；未采用 0/1/2/3 的完整退出码语义（保留「写出结果即 0」以避免
平台把可用 partial 判失败）。这些均已在 `/work/GAP.md` 写明理由。

## PHASE4

**改了什么。** (1) 把状态拆开：`parse.status`（`ok/partial/failed`，输入能不能读）与
`case_status`（`complete/incomplete/blocked/failed`，合同必填项是否答完）互不替代；
骨架一律 `incomplete`，答不出写 `missing_information`（`object_not_present` /
`not_reported_in_source` / `parse_failed`）并记 `blocked`，只有全部必填项通过证据校验
才 `complete`；顶层 `status` 由 `case_status` 派生。(2) 可核验：`answers` 带
`{table,row,column,value,quote,page,file}`，逐字回查 quote、答案数字须在 quote 内、
表格按 table/row/column/value 重新解析比对；新增带页码的 `document_structure`
（页码取自编译产物 `.aux` 的 `\newlabel`，无标签则 null）、实际逐条 pass/fail 的
`verification`（8 类检查），合同字段在结果根上镜像。(3) `SKILL.md` 重排为
`## Workflow` → `## Validation`（7 条）→ `## Failure modes`（症状→动作）→ `## Budget`
（900 s / 64 请求），并在开头要求按 `output_contract_resolution` 的 `field` 读真实键名。
(4) 删除了按字段名子串猜语义的 `_apply_contract`；只接受显式 `output_contract_resolution`、
精确已知标识或路径别名，其余 `blocked` 不猜。为守 50 文件上限，`SUMMARY.md`/`verify.sh`
之外删掉重复的 `evidence/example_compile/pipeline.log`。

**验证命令与实测。**
```bash
cd /work/out && python3 src/reproduce.py --self-test      # SELF-TEST OK 19/19
bash verify.sh                                            # verify: PASS
# 三种布局（开发树 / outputs+results / /tmp/bsim）self-test 均 19/19；
# 各自实跑 example_compile 均 rc=0, status=success, parse=ok, case_status=complete
# 契约探针（必填 reviewer_decision 无生产者）: parse=ok + case_status=blocked + missing_information
# 仅 PDF 用例: parse=partial + case_status=incomplete（不是 complete）
find . -type f | wc -l      # 50
du -sh .                    # 712K   largest scripts/pipeline.py = 60703 bytes
# 顶层 SKILL.md 存在；0 symlink；0 __pycache__；代码中无写死本机路径
```
真实论文（`/work/REAL-RUN.md`）：BERT `case_status=complete`、verification 784/784、
29 sections/7 tables/1 equation，PDF 532,273 B（18 页）；Attention
`case_status=complete`、verification 631/631、27 sections/11 equations/7 tables，PDF
1,294,327 B（15 页）。

**全新临时副本的验证**：`rm -rf /tmp/p4_fresh && cp -a /work/out /tmp/p4_fresh`，在
副本内运行 `PATH=/opt/tectonic:$PATH python3 src/reproduce.py --case
examples/example_compile/input --output /tmp/p4_fresh_run2/out --work
/tmp/p4_fresh_run2/work`，退出码 **0**。真实末尾 15 行输出：
```text
[discover] case_id=example-compile-repair
[discover] files=6 tex=2 main=main.tex
[engine] chosen=tectonic available=['tectonic'] versions={'tectonic': 'tectonic 0.15.0Tectonic 0.15.0'}
[baseline] success=False errors=2 pdf=False
[compile] initial success=False errors=2 warnings=1 undefined_refs=2 undefined_cites=0
   ERROR [missing_dollar] main.tex:15 Missing $ inserted.
   ERROR [missing_dollar] main.tex:15 Missing $ inserted
[repair] round 1: errors 2 -> 2 success=False pdf=False undefined_refs=3
[repair] round 2: errors 2 -> 1 success=False pdf=False undefined_refs=3
[repair] round 3: errors 1 -> 0 success=True pdf=True undefined_refs=0
[compile] final success=True errors=0 pdf=True rounds=1
[lint] labels=5 refs_unresolved=0 cites_unresolved=0 table_mismatch=1 math_issues=2
[provenance] numbers=3 matched=3 unmatched=0 rate=1.0
[done] status=success result=/tmp/p4_fresh_run2/out/result.json seconds=4.52
[reproduce] OK -> /tmp/p4_fresh_run2/out/result.json (status=success)
```

**还剩什么没做。** 页码只对有 `\label` 的章节/图表/公式可得，其余为 `null`（不编）；
本机只有 `tectonic`、无 PDF 文字抽取工具，PDF-only 用例如实 `partial`；合同字段若语义
不在已知集合内会 `blocked` 而不猜（有意）。完整的逐条差距与验证见 `/work/GAP2.md`。
