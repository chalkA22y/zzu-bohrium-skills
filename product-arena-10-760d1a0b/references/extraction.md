# 抽取：只从真实文本 span 出发

实现：`scripts/kgraph/extract.py`，词典：`scripts/kgraph/lexicon.py`。

## 1. 实体抽取的五条证据来源

1. **通用科学词典**：方法、材料、任务、指标（见 `lexicon.py` 的
   `METHODS / MATERIALS / TASKS / METRICS`）。大小写不敏感、整词匹配，多词条目
   优先；匹配到的 surface 必然真实出现在原文中。
2. **缩写定义**：识别 `Full name (ABBR)` 与 `ABBR (Full name)` 两种形式，展开句
   会去掉 “we used / this paper proposes / the / was / called / compared with / such as”
   等从句噪声；缩写与全称作为同一实体的别名。定义原文保留在 `alignment` 的
   merge evidence 中。若同一篇内该缩写只有一个展开，定义会**传播**到全文后续出现的
   缩写位置（`via=abbreviation_propagated`），使后面段落的关系也能连到同一实体；
   同篇内一个缩写有多个展开时不传播。
3. **化学式**：形如 `LiFePO4 / CO2 / Fe3O4`，要求至少两个元素组且含数字。
4. **专名**：CamelCase（如 `DesalNet`）或 2–12 位全大写缩写；类型由邻近的
   `model / dataset / membrane` 等线索或句中的 use/propose 动词推断，否则记
   `CONCEPT`，不凭常识补全。
5. **首字母大写名词短语**：如 “Random Forest model”，仅当短语以类型线索词
   （classifier/model/network/dataset…）结尾时收录。

去重：同一段落内重叠 span 按“词典/定义/化学式 > 专名 > 名词短语”优先级保留，
避免 “random forest” 与 “The random forest model” 产生重复节点。

## 2. 关系抽取：线索词 + 方向 + 条件

每条边必须同时满足：

- 句子里命中 `RELATION_CUES` 中的显式模式；
- 线索词**之前最近的实体**是主语，**之后最近的实体**是宾语；
- 类型约束（`ACHIEVES` 的宾语必须是 METRIC/DATASET，且主语必须是
  METHOD/PAPER/DATASET/CONCEPT；`USED_FOR` 的宾语必须是 TASK）；
- 主语和宾语不是同一个节点。

`condition` 取线索词后的第一个介词短语（in/on/for/under/with/using/at…），例如
“under high-salinity conditions”。`evidence_strength` 在句子含
may/might/could/suggest/likely 等 hedge 词时降为 `weak`。

被动句会被保守纠向：当线索词前是 `be + 过去分词` 且句中有 “by” 时，把 agent 设为
主语（`voice=passive`），例如 “A was outperformed by B” → `B OUTPERFORMS A`；只对
语义主体可由 “by” 恢复的关系类型生效，USES/BASED_ON/USED_FOR/EVALUATES_WITH 保持
表面方向，避免臆造原文没有的施动者。

否定：线索词前 40 字符内出现 not / never / no / fail to / cannot 等否定词时，不建立
正向边，而是记入 `alignment.negated_relations`（Q7 会列出）；`not only` 是递进而非
否定，仍正常建边。

**反例（不会建边）**：两个实体只是同句共现；综述性转述没有明确主语；只有
“and” 连接；句中没有线索词。无法确定的关系集中在查询 **Q7**
（`cooccurrence_without_cue / weak_edges / unresolved_edges /
cross_paper_not_merged / edge_conflicts`）与 `unresolved_edges` 中，而不是被写成事实。
同一对实体若同时出现 SUPPORTS 与 CONTRADICTS、或互相声称 OUTPERFORMS、或 ACHIEVES
数值不一致，会在 `alignment.edge_conflicts` 中并列保留，不擅自择一。

## 3. 结论抽取与自述/转述区分

`CONCLUSION_CUES` 要求作者主语（we、our study/findings、the authors、this
study/paper/work、the findings/results）后接
conclude/find/show/demonstrate/suggest/indicate/report/propose/argue。每条结论
按句子唯一编号，跨篇**永不合并**，避免把不同论文的样本/条件/数值拼成一个结论。

每条结论和每条边还带 `attribution`：

- `author_self`：句中出现 we/our/us，作者自己的陈述；
- `reported_by_other`：句中出现 `[12]`、`et al.`、`(Zhang, 2020)` 等引用标记；
- `paper_statement`：论文陈述但没有第一人称或引用标记。

## 4. 指标数值

METRIC mention 前后 40 字符内出现数字（可带 % / ms / s 等单位）时写入
`reported_values`；只有句子同时有 `ACHIEVES` 线索词时才在边上带 `value`。数值
不参与跨篇相加或平均。

## 5. 自定义词典

在输入目录放 `entities.json`，格式任选：

```json
{"METHOD": {"my model": "my model"}, "MATERIAL": ["sample X"]}
```

或在 `case.json` 里写 `"lexicon": {...}`。自定义条目只补充 surface→类型/规范名，
仍然只匹配原文实际出现的 span。
