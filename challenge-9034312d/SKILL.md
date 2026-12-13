---
name: apparatus-route-diagram
description: 从科研材料（装置清单、工艺描述、技术路线段）抽取「实体—连接—步骤/阶段—流向」的结构化中间表示，据此生成可编辑的分层 SVG 装置示意图/技术路线流程图，并渲染 PNG/PDF、逐字溯源到原文。遇到"画实验装置怎么搭、工艺步骤怎么走、物料从哪来到哪去、技术路线分几阶段"类绘图任务时使用；纯数据拟合、论文排版或与结构表达无关的问答不要用。
---

# apparatus-route-diagram（实验装置与技术路线图）

challenge: `challenge-9034312d`

一句话：**先把「装置怎么连、步骤怎么走、物料朝哪流」从原文抓成结构，再据此布图，并让图上每个元素都能逐字指回原文。** 这类图错的不是画得丑，而是部件名对不上、管路凭空补齐、箭头指反、步骤编号错位。本 skill 用一个**结构化的中间表示（scene.json）**做枢纽：你只负责从材料抽语义，布局、渲染、逐字核验、导出全部由确定性脚本完成，重复运行结果一致。

## 什么时候用

- 输入是论文方法段 / 装置清单 / 工艺描述 / 技术路线，要画**装置示意图**、**流程/步骤图**、**技术路线图**、**物料流向图**。
- 要求交付**可编辑源文件**（能改标注）+ **可检查的预览**（PNG/PDF）。
- 要求**核得回**：每个部件、每条箭头、每个步骤都能指到原文。

## 什么时候不要用

- 数据分析与数值拟合、图表数据拟合——本题不负责（交给绘图/统计流程）。
- 判断实验方案本身科不科学、对不对——本 skill 不评判科学合理性。
- 论文排版、期刊投稿格式适配——不负责。

## 输入是什么

运行时固定输入：

| 文件 | 说明 |
|---|---|
| `/input/case.json` | 案例说明。关键：`case_id`、`output_contract`（dict：字段名→要求）、材料路径/内嵌文本 |
| `/input/task.md` | 本题任务口径 |
| 实际材料 | 装置/工艺/路线描述；可能是 `/input` 下的 txt/md/json 内嵌文本，或 PDF |

`output_contract` 的字段名**每个案例都可能不同**，必须运行时读，不要预设。

## 怎么执行（照着做）

### 第 0 步：先占位，别让超时变成 0 交付

```bash
python3 scripts/run_case.py --case /input/case.json --scaffold --out /app/output/result.json
```

立刻落一份 `status=partial` 骨架。后面任何一步崩了也有可交付物。

### 第 1 步：看契约要什么、材料在哪、环境有什么

```bash
python3 scripts/run_case.py --case /input/case.json --list-contract
python3 scripts/extract.py --probe
ls -R /input
```

- `--list-contract` 打印 `output_contract` 字段清单，后面逐条对着填。
- `--probe` 打印可用的 PDF 后端（pymupdf→pdfplumber→pdfminer→pypdf）。
- `ls -R /input` 找到实际材料文件（PDF / txt / md / 内嵌在 case.json 的文本）。

### 第 2 步：把材料落成纯文本（逐字核验的比对语料）

```bash
python3 scripts/extract.py /input --out /app/work/source.txt
```

（材料在 case.json 的内嵌文本字段里时，`extract.py` 也会把长文本字段抽出来合并。）
这份 `source.txt` 是后面**逐字追溯**的根据——你抽的每条 `quote` 必须在它里面逐字出现。

### 第 3 步：读材料，抽语义，写 scene.json

```bash
python3 scripts/run_case.py --work /app/work --init-scene   # 生成空模板
```

然后**逐句读 `source.txt`**，把装置/路线抽成一份结构化 `scene.json`（可多图，
顶层放 `figures` 列表，一张装置图 + 一张路线图）。**这是本 skill 唯一需要你动脑
的步骤**，schema 见下，抽的时候只认材料里**真的写出来的**东西：

1. **实体（nodes）**：材料里出现的部件/单元/步骤/阶段/仪表/物料。同类部件要分开编
   号（如"预热器温度传感器""反应釜温度传感器"是 E8/E9 两个节点），**名称用材料原词**。
2. **连接（edges）**：谁到谁、什么类型、方向。`from`→`to` 永远是**实际流向/先后
   方向**；回流/循环/返回这类从下游指回上游的，设 `direction: "backward"`。
3. **编号与顺序**：步骤/阶段的顺序按材料正文顺序，不要打乱；并行支路、循环回流、
   终止条件单独标出来。
4. **每条节点/边都要 `source`**：`locator`（材料段落/句定位）+ `quote`（**逐字
   抄材料里的一句话**，不能改写、不能补字）。`validate` 会核这句是否真的在
   `source.txt` 里逐字出现——这是"不画材料里没有的组件/参数/步骤"的硬闸门。

**绝不做**：编造材料里没有的连接方向；凭常识"补一条管路"；把正文顺序打乱。

#### scene 的 kind 参考

- 节点 `kind`：`tank`(罐) `vessel`(容器) `reactor`(反应釜) `pump`(泵)
  `valve`(阀) `heater`(加热器) `cooler`(冷却/冷凝) `exchanger`(换热器)
  `column`/`tower`(塔) `sensor`/`instrument`/`meter`(仪表/传感器)
  `material`(物料) `energy`(能量) `signal`(信号) `stage`/`step`/`process`
  `decision`(判断分支) `milestone`(里程碑) `start`/`end` `output`/`result` `other`
- 边 `kind`：`pipe`(管线) `flow`(物料流) `energy`(能量) `signal`(信号)
  `sequence`(先后) `dependency`(依赖) `recycle`/`return`(回流) `branch`(分支)
  `attach`(装配/安装)
- 边 `direction`：`forward`（默认，from→to 沿主流向）| `backward`（回流/返回）。

### 第 4 步：一条命令跑完布局 + 渲染 + 核验 + 导出

```bash
python3 scripts/run_case.py --case /input/case.json \
    --scene /app/work/scene.json --sources /input \
    --work /app/work --out /app/output/result.json --assemble
```

它会：逐图布局（回流自动绕行、步骤沿主轴推进）→ 写分层 SVG → 渲染 PNG/PDF →
逐字核验 → 按 `output_contract` 路由字段 → 写 `result.json`。产物落在
`/app/output/`：单图叫 `diagram.svg/.png/.pdf`，多图叫 `figure-1.svg/...`。

### 第 5 步：核对，别信第一遍

```bash
python3 -c "import json;d=json.load(open('/app/output/result.json'));print(d['status'],d['case_status'],d['verification']['counts'],d['uncertainty'])"
python3 scripts/run_case.py --case /input/case.json --list-contract  # 再对一遍字段
```

- `status=complete` 且 `verification.verdict=pass`：全对。
- `status=partial/blocked`：读 `uncertainty` 和 `missing_information`，点名哪条
  check 差多少、哪个节点/边没核过（是缺 quote 还是引文在材料里找不到），据此**改
  scene.json 重跑**，直到缺得有理。
- 引文核验通过但还剩图面问题 → 改 scene 的 `label`/`kind`/`from`/`to` 或 `notes` 重跑。

## 输出什么（result.json 结构）

```json
{
  "case_id": "<原样抄 case.json>",
  "skill": "apparatus-route-diagram",
  "status": "complete | partial | failed",
  "case_status": "complete | incomplete | blocked | failed",
  "case_status_reason": "…",
  "fields": { "<output_contract 每个字段>": "值" },   // 动态字段，顶部同名再镜像一份
  "missing_fields": [], "missing_information": [],
  "figures": [ {"title":"…","diagram_type":"apparatus|route","artifacts":{"svg":"…","png":"…","pdf":"…"}} ],
  "artifacts": { "svg": "…", "png": {"png":"…","font":"…"}, "pdf": {"pdf":"…","font":"STSong-Light"} },
  "export_checks": [ {"svg_produced":true,"png":{…},"pdf":{"produced":true,"font":"STSong-Light"}} ],
  "traceability": { "nodes":[{ "id":"E1","label":"…","locator":"§2第2句","quote":"…","status":"verified"}],
                    "edges":[…], "verified_nodes":N,"total_nodes":M,"verified_edges":… },
  "verification": { "checks":[{ "name":"…","result":"pass|warn|fail","detail":"…"}], "verdict":"pass|fail", "counts":{…} },
  "sources": [{"path":"/app/work/source.txt","chars":N}],
  "uncertainty": [ "…" ],
  "change_records": [ {"step":"extract|render|validate|assemble","detail":"…"} ],
  "output_contract_resolution": [ {"field":"…","matched_producer":"…","score":1.0} ]
}
```

要点：

- `traceability` 是**元素—来源逐字追溯**：每个图元素都带原文 `quote`，且 `status=verified`
  表示它在 `source.txt` 里逐字命中；`unverified` 会被判 fail 并把 `case_status` 降级。
- `verification.checks` 含五类闸门：`unique_ids`（id 唯一）、`node_labels`、
  `node_traceability`（节点逐字追溯）、`marking_consistency`（回流必须标 backward）、
  `acyclic`（主流向无环，回流已按方向剔除）。
- `export_checks` 报告 SVG/PNG/PDF 是否真的产出、PNG 用的什么字体、PDF 用的什么字体。
- `uncertainty` 诚实点名：材料缺失、引文未逐字命中、PNG 找不到中文字体等。
- 状态由校验决定，不由乐观决定：有一处 fail 就 `status=partial`，绝不硬写 `complete`。

## 可编辑性与导出（这题的核心交付）

- **SVG 是主交付物，分层且文字可编辑**：`<g id="layer-title|layer-edges|layer-nodes|
  layer-legend|layer-notes">` 分层（Inkscape 认 `inkscape:groupmode`）；所有文字是
  `<text>`（不是栅格/路径），`data-entity-id`/`data-kind`/`data-source-locator`/
  `data-source-quote` 直接挂在元素上，`<metadata>` 里还有完整追溯 JSON。评审想改标注，
  直接改 `<text>` 内容再保存即可。
- **PDF 中文正确**：reportlab 内置 `STSong-Light` CID 字体，无需系统装中文字体，
  导出的 PDF 中文不会变方框。
- **PNG 是预览**：用系统 CJK 字体（Windows msyh / macOS PingFang / Linux Noto CJK），
  找不到时如实降级并在 `uncertainty` 声明"PNG 可能豆腐块，以 SVG/PDF 为准"。

## 能力与边界

**能做**

- 装置结构表达：部件/接口抽成节点，管路/信号/回流抽成边，同类部件分开编号，
  安装关系用 `attach` 边表达。
- 步骤/路线顺序表达：主序列沿主轴推进，回流/循环沿远侧绕回，保证推进顺序而非并列罗列。
- 物料/能量/信息流向：`pipe/flow/energy/signal` 四种线型+颜色，图例与图形一致。
- 逐字溯源：每条元素引用在材料里逐字核验，编造必被抓。
- 确定性：同一 scene 重复跑出逐字节一致的 SVG。

**不做**

- 不画材料里没写的组件/参数/步骤（核验会拦）。
- 不判断实验方案本身的科学合理性。
- 不做数据拟合、数值分析、期刊排版。
- 不自带正式测试案例或白板答案。

## 异常与降级

| 情况 | 表现 | 处置 |
|---|---|---|
| 找不到材料 | `sources` 里 chars=-1 或 corpus 空 | `uncertainty` 写"未获得材料"，引文核验降级 unverified，status=partial，不臆造 |
| 材料是 PDF 且无文字层 | `extract.py --probe` 无后端或提取字符极少 | 需 pdf-render-tool + ocr-tool；都没有就明说，status=partial |
| scene 引文没逐字命中 | traceability 里 status=fuzzy_match/unverified | fuzzy 是"去标点后命中"（警告），unverified 是"找不到"（fail）；回改 quote 把它抄成原文 |
| 回流的边漏标 backward | 成环 + marking 警告 | 把 `direction` 改成 `"backward"` 重跑 |
| PNG 无中文字体 | export_checks.png.font=missing_cjk | 以 SVG/PDF 为准；SVG 可编辑，PDF 内置 CID 字体 |
| reportlab 缺失 | pdf not_produced | 仍交付 SVG+PNG，如实写出来 |

## 自检

```bash
python3 scripts/selfcheck.py
```

应打印 `SELFCHECK PASS: 12 passed, 0 failed`。覆盖：布局无重叠、流向顺序、SVG 分层
与可编辑文字与 data-source、PNG 产出、逐字核验通过，以及四个负样本（伪造引文、
悬空连接、漏标 backward 的回流、重复 id）都被核验器拒绝，外加确定性（两次渲染逐字节一致）。

## 参考文档

- `references/01-scene-schema.md` — scene.json 字段、kind 全集、写法约定
- `references/02-layout-and-export.md` — 布局算法、三个渲染后端、字体策略
- `references/03-quality-gates.md` — 交付前必须过的闸门与失败清单
- `README.md` — 本地安装/调用/参数
- `RESULTS.md` — 示例材料上的真实运行证据与边界
- `examples/` — 自造装置+路线材料、scene.json、case.json 的完整最小示例（**明确是示例，
  不是正式案例结果**）

---

# English summary

This skill turns apparatus / process / technical-route text into a **structured
intermediate representation** (nodes = entities, edges = connections, each carrying a
verbatim `quote` + `locator` from the source), then deterministically draws editable,
layered SVG diagram(s), renders PNG/PDF, and **verifies every element traces back to a
verbatim substring of the source**. The only part the agent fills by hand is the semantic
`scene.json`; layout, rendering, verbatim traceability checks, and contract-field routing
are all deterministic Python (stable across repeated runs).

Flow: `scaffold` → read material → `extract.py` to `source.txt` → author `scene.json` →
`run_case.py --assemble` → write `result.json` (contract fields + case_id + honest
status/sources/uncertainty/change records).

Checks: unique ids, node labels, verbatim node/edge traceability (fabricated quotes fail;
fuzzy non-verbatim matches warn), recycle/return edges must be marked `direction=backward`,
and the main flow must be acyclic once backward edges are removed. SVG is layered
(`<g id="layer-*">`) with editable `<text>` and inline `data-source-*` attributes; PDF uses
reportlab's built-in STSong-Light CID font so Chinese never turns into boxes; PNG renders
via a discovered system CJK font and degrades honestly (documented) when none exists.

Does not: invent components/parameters/steps absent from the source, judge scientific
validity, do data fitting, or ship official-case answers.