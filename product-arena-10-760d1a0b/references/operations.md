# 运行、输入约定、异常处理与扩展

## 1. 环境

- Python 3.8+，**只用标准库**（`json / re / csv / hashlib / xml.etree / argparse`）。
- 无第三方依赖、无网络、无模型请求。`bs4/defusedxml` 即使存在也不使用。
- 可选：系统有 `pdftotext` 时会对 `.pdf` 做尽力文本抽取；没有则明确降级为
  `parse_error` / `no_paragraphs`，不崩溃。
- 固定镜像与预装工具见 `environment/resources.yaml`。

## 2. 输入发现顺序

`src/reproduce.py` 默认读 `/input/case.json`、写 `/app/output/`。`loader.load_case()`：

1. 读取 `case.json`（`case_id / materials / output_contract / lexicon` 等）；
2. 读取同目录 `corpus-manifest.json`（DOI、作者、source_hash、license）；
3. 解析 `case.json` 声明的相对/绝对材料路径；
4. 补上已知文件名：`primary-material.json`、`secondary-material.json`、
   `primary-publisher.txt`、`secondary-publisher.txt`；
5. 扫描目录内其它 `.json/.xml/.jats/.nxml/.txt/.md/.pdf`；
6. 跳过 `case.json / task.md / manifest`，以及自身输出（`result.json / graph.json /
   nodes.csv / edges.csv / graph_report.md / graph.dot / graph.mmd`）和资源文件
   （`entities.json / lexicon.json / output_contract*.json`），避免自我摄入或把词表
   当论文；
7. 若同时存在 `material.json` 与主/次材料，则 `material.json` 只当汇总索引，
   不作为第三篇论文重复计数（记录 `material_index_skipped_using_primary_secondary`）。

支持 JSON 中任意嵌套的 `paragraphs / body / sections / papers / items`，支持
`{paragraph_id, text, section}` 列表、`id->text` 映射、JATS `<sec><p id=...>`、
JATS `<table-wrap>/<fig>` 的 `caption`、JSON 材料里的
`caption / fig_caption / figure_caption / table_caption`，以及纯文本按空行分段。
段落 ID 优先用源文件 `id`；缺失时生成并标 `id_source=generated`。图表题注因此也能
作为带 `section=<章节> / table-wrap` 的证据位置。

manifest 绑定按 DOI → 标题包含 → 文件名；单条记录回退只在“只有一个论文候选”时启用。
匹配失败时 `paper_summary[].manifest_matched=false`，并在 `uncertainty` 说明
DOI/作者可能缺失，不把别的记录硬套过来。

## 3. 异常与降级矩阵

| 情况 | 行为 | 状态 |
|-|-|-|
| case.json 不存在 | stderr 警告 + 提示 `--case`，仍写出失败结果，退出码 0 | `failed` |
| case.json 损坏 | 继续用目录扫描；警告写入 limitations | 视材料而定 |
| 某个材料 JSON 损坏 | 跳过该文件，记 `unparsed_file:<name>` | 其它材料照常 |
| 材料为空 / 段落全空 | 不崩溃，`no_paragraphs` 警告 | `partial` |
| 完全没有材料 | 写出 0 节点结果，原因写明 | `failed` |
| PDF 无 pdftotext / 不是真 PDF | `parse_error:no_pdftotext_available` 或空段落 | `partial` |
| 扫描件（pdftotext 无文本） | `parse_error:no_extractable_text_possibly_scanned_or_image_pdf`，不做 OCR | `partial` |
| 没有关系线索词 | 实体照常导出，无边 | `partial` |
| 同名不同指 | 独立节点 + conflict 记录 | `success`（仍可回答） |
| 查询无结果 | `status=no_result` + uncertainty | `answered` 流程内降级 |
| 输出目录不可写 / 输出路径是普通文件 | 捕获 `OSError`，明确警告并以退出码 0 结束；能写时照常写 result.json | 视情况（不抛栈） |
| 管线内部异常 | 捕获异常，尝试写 `failed` 结果并 exit 0，不把栈抛给平台 | `failed` |

**退出码约定**：0 = 已写 result.json（即使科学状态是 partial/failed，或连
case.json 都找不到时写出的失败结果）；3 = 管线导入失败（环境问题）。

## 4. 可配置项

- `--case PATH` / 环境变量 `KG_CASE`
- `--out DIR` / 环境变量 `KG_OUT`
- `--no-exports`：只写 result.json
- 输入目录的 `entities.json` 或 `case.json` 的 `lexicon`：补充领域词典
- `case.json` 的 `questions/queries/tasks`：追加逐题查询（Q8+）

## 5. 扩展建议

- 新领域：在 `lexicon.py` 增加 METHODS/MATERIALS/TASKS/METRICS 条目，或提供
  `entities.json`；关系线索词在 `RELATION_CUES` 扩展。
- 增加关系类型：在 `RELATION_CUES` 加 `(type, regex, direction, strength)`，
  并在 `query.py` 的类型说明中登记。
- 自定义输出契约：`case.json` 的 `output_contract`（或 `outputContract` /
  `output_schema` / `result_contract`）若是 `{field: ...}`、JSON-Schema 风格
  `{properties: {...}}`、`{required: [...]}`，或同目录的
  `output_contract.json / output-contract.json / output_schema.json`，都会按字段名
  自动填充到 `output_contract`，并在顶层补同名键（不存在时）。
  常见别名（answer/graph/queries/evidence/uncertainty/change_records）已内置。

## 6. 已知限制（如实）

- 实体/关系基于词典与词法线索，不是语义大模型；覆盖不到的词不会凭空补全，
  会体现为召回不足而不是伪造。
- 位置是输入段落 ID，不是 PDF 页码；本包不推断图像、补充附件或底层数据。
- 结论按句抽取、不跨篇合并；不做数值的跨篇统计合并。
- 增量更新按全量重算实现，但节点编号稳定；未做持久化图数据库写入。
