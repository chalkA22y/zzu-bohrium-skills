**Public repository:** <https://github.com/chalkA22y/zzu-bohrium-skills/tree/main/product-arena-10-760d1a0b>

# lit-kg-evidence — 有证据的文献知识图谱技能

输入两篇（或多篇）真实论文材料，输出一张**每个节点/每条边都能回到原文段落和短引**
的知识图谱，并提供跨篇别名对齐记录、真实查询、增量更新日志和可读图谱导出。
全程确定性、只用 Python 标准库、零模型请求。

## 快速开始

```bash
# 1) 平台约定（默认读 /input/case.json，写 /app/output/result.json）
python src/reproduce.py

# 2) 本地跑自带的合成演示案例
python src/reproduce.py \
  --case examples/demo_case/input/case.json \
  --out  examples/demo_case/output

# 3) 只需 result.json，不要其它导出（--in 与 --case 等价）
python src/reproduce.py --in examples/demo_case/input/case.json --out /tmp/out --no-exports

# 4) 自检 / 版本 / 机器副本 / 严格模式 / 预算
python src/reproduce.py --self-test            # SELF-TEST OK 16/16
python src/reproduce.py --version              # lit-kg-evidence 1.1.0
python src/reproduce.py --in case.json --out out --json out/machine.json --strict
python src/reproduce.py --in case.json --out out --budget 840
bash verify.sh                                 # 自检 + demo + 包规格
```

查看结果：

```bash
python -c "import json;r=json.load(open('examples/demo_case/output/result.json'));print(r['status'], r['reading_result']['graph_stats'])"
python src/reproduce.py --self-test      # SELF-TEST OK 16/16
```

## 自带示例（全部是合成语料）

两个示例的文本均为**测试接口而编写的合成语料**，DOI（`10.9999/...`）、作者和
数值均为占位，**不是真实论文或科研结论**，也不代表平台隐藏案例。

- `examples/demo_case/`：跨篇对齐 / 冲突 / 通用术语不合并（JSON 主 + JATS 次），
  预期 `status=success`、26 节点 / 11 边 / 7 查询；`DesalNet` 跨篇合并，`ML` 同名
  冲突，graphene oxide 等通用术语不合并。
- `examples/demo_case2/`：不同主题（NLP）泛化（JATS 主 + JSON 次），预期
  `status=success`、18 节点 / 9 边 / 7 查询；`KGGraph` 合并，BERT 等通用术语不合并。
- 示例输出目录只保留 `result.json` 以控制包体积；实际运行还会生成
  `graph.json / nodes.csv / edges.csv / graph.dot / graph.mmd / graph_report.md`。

## 目录结构

```
SKILL.md                         平台加载入口（YAML frontmatter）
README.md                        本文件
RESULTS.md                       实测结果与同输入对照
PLAN.md                          先规划后动手的说明
arm_manifest.json                技能/基线入口与复现命令清单
GITHUB_URL.txt                   无公开仓库，写 N/A
src/reproduce.py                 真实入口脚本
scripts/kgraph/                  确定性管线
  loader.py                      多格式输入发现与解析
  extract.py                     span 锚定实体/关系抽取
  align.py                       跨篇对齐、合并/冲突记录
  query.py                       7 个真实查询（含无法确定关系）
  build.py                       编排、增量日志、导出、契约字段
  lexicon.py                     通用科学词典与线索词
  pdftext.py                     标准库 PDF 文本回退后端
scripts/baseline_naive.py        本地“无技能”代理基线（非平台白板）
scripts/metrics.py               可复现指标计算
SUMMARY.md                       一页速览
verify.sh                        一键验收（自检 + demo + 包规格）
AUDIT.md                         逐条评分自查表
references/                      按主题拆分的方法文档
examples/demo_case/              合成演示案例 1（JSON 主 + JATS 次）
examples/demo_case2/             合成演示案例 2（不同主题：NLP）
evidence/                        真实运行日志、指标、异常测试、确定性检查
environment/resources.yaml       运行环境声明
```

## 运行时输入

`src/reproduce.py` 默认读 `/input/case.json`。loader 会：

1. 读 `corpus-manifest.json`（DOI/作者/source_hash/license）；
2. 解析 `case.json` 声明的材料路径；
3. 补上 `primary-material.json`、`secondary-material.json`、
   `primary-publisher.txt`、`secondary-publisher.txt`；
4. 扫描目录其它 `.json/.xml/.txt/.md/.pdf`；
5. 跳过 `case.json`、`task.md`、manifest；
6. `material.json` 存在主/次材料时只当汇总索引，不重复计为第三篇；
7. 强制主论文排在最前，根 DOI/标题/作者不会套到第二篇。

段落 ID 使用源文件提供的值；缺失时生成并标 `id_source=generated`。JATS 与 JSON 的
图表题注（caption）也会成为证据段落；同篇唯一展开的缩写会传播到后文出现位置。

## 运行时输出

`result.json` 主要字段：

| 字段 | 内容 |
|-|-|
| `case_id` / `status` / `run_status` | 输入标识、`success/partial/failed`、原因 |
| `reading_result` | 论文清单、图规模、实体/关系类型统计 |
| `graph.nodes` / `graph.edges` | 带 `sources[]` / 证据短引的知识图谱 |
| `queries` | 真实执行的 Q1–Q7（含 `no_result` 与无法确定的关系）；输入有问题时追加 Q8+ |
| `evidence.paragraph_index` | `source_id#paragraph_id` → 原文片段，用于回查 |
| `alignment` | merge_decisions / conflicts / not_merged / unresolved_edges / edge_conflicts / negated_relations |
| `incremental_update` | 每篇的新增、合并、冲突、边数、编号稳定性 |
| `uncertainty` / `limitations` | 未报告、生成 ID、通用术语不合并等 |
| `coverage` | 必需实体/关系类型的已出现与未出现，明确「未报告」 |
| `missing_fields` | 未识别的输出契约字段（不硬猜） |
| `parse` / `case_status` | 输入可读性 / 合同完成度两个独立状态 |
| `missing_information` | 缺哪个必填项、属于哪类缺失 |
| `answers` / `document_structure` | 带短引的答案 / 带 locator 的文档结构 |
| `verification` | 实际执行的检查逐条 pass/fail |
| `output_contract_resolution` | 契约字段 → 结果的真实来源 |
| `output_contract` | 按输入契约字段名自动填充 |

另外导出 `graph.json / nodes.csv / edges.csv / graph.dot / graph.mmd /
graph_report.md`。写失败会在 `artifacts` 记录原因，不影响 `result.json`。

## 复现对照（详见 RESULTS.md）

```bash
# skill
python src/reproduce.py --case examples/demo_case/input/case.json --out /tmp/skill
# local proxy baseline (not the platform whiteboard)
python scripts/baseline_naive.py --case examples/demo_case/input/case.json --out /tmp/base
# metrics
python scripts/metrics.py --a /tmp/skill/result.json --b /tmp/base/result.json \
  --out /tmp/comparison.json
```

## 异常行为

- 没有材料 → `failed`，写原因，退出码 0；
- 有材料但无正文/无边 → `partial`；
- 单个 JSON 损坏 → 跳过并记 `unparsed_file:<name>`，其它材料继续；
- 同名不同指 → 独立节点 + conflict；
- 查询无结果 → `no_result` + uncertainty；
- `case.json` 本身不存在 → 仍写出 `status=failed` 的 `result.json`，退出码 0，
  并提示 `--case`。

矩阵见 `references/operations.md`。

## 边界

- 只用输入提供的文本；不推断 PDF 页码、图像像素、补充附件或底层数据。
- 不编造数值、链接、时间戳或实验结果。示例语料是合成的，DOI/数值为占位。
- 抽取基于确定性的词典+词法规则；召回不足时不会用常识补造实体。
- 结论与边带 `attribution`：`author_self` / `reported_by_other` /
  `paper_statement`，用于区分作者自述与他人转述。

## 复现示例（真实运行输出）

```
$ python src/reproduce.py --case examples/demo_case/input/case.json --out examples/demo_case/output
case_id=demo-synthetic-001 status=success nodes=26 edges=11 queries=7
result=examples/demo_case/output/result.json
```

更多真实数字见 `RESULTS.md` 与 `evidence/`。
