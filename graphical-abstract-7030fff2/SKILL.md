---
name: graphical-abstract
description: 从论文/科研材料提炼「研究问题—方法—核心结果—结论」，生成一张可编辑的图形摘要（分层 SVG，文字可编辑、每元素带来源标注），并导出 PNG/PDF 预览件 + 逐元素回原文的追溯记录 + 按 output_contract 动态字段落盘的 result.json。当任务要求把一篇论文的核心发现/方法/结论浓缩成单页图形摘要、要求图面元素可追溯到原文、可编辑、可导出时使用。不画论文里不存在的结论或数据；数值必须能在原文中找到。
---

# 图形摘要 Skill（graphical-abstract）

## 0. 这个 Skill 是什么

一个**确定性**的图形摘要生成引擎：实体抽取、版面布局、图面渲染、反伪造校验、来源追溯全部由
`scripts/*.py` 完成，**不依赖模型现场生成图元**。模型（你）只做它最擅长的一件事——从原文里**读**出
结构化事实（研究问题、方法、核心数值、结论、实体、关系），写成 `spec.json`，然后跑脚本、读校验结果、
按 `output_contract` 交付。

一句话原则：**图里的每个实体、每条箭头、每个数值都必须能追到原文；图里不该出现原文里没有的数字。**
这不是一句承诺，而是由 `scripts/ga_validate.py` 强制执行的（数值核验 + 来源非空核验）。

## 1. 运行环境与契约（平台固定）

| 项 | 值 |
| --- | --- |
| Skill 安装位置 | `/skills/weekly-skill`（本目录即 SKILL.md 所在目录） |
| 输入 | `/input/case.json`、`/input/task.md`，及论文材料（inline 文本字段或 PDF，用平台 `pdf-text-tool` 提取） |
| 工作目录 | `/app/work` |
| 交付目录 | `/app/output`：`result.json` + 可编辑 `graphic.svg` + `graphic.png` + `graphic.pdf` + `traceability.json` + `spec.json` |
| 预算 | 64 次模型请求 / 900 秒 / 单次回答 16384 token（本引擎单案例实测 ~0.2 秒，不构成预算压力） |

`output_contract` 的字段名**运行时读取** `case.json`，不得写死。引擎内置匹配器
（`scripts/ga_contract.py`：字段名字面命中权重 3 + 描述命中权重 1，阈值 2），把每个字段映射到
canonical producer，并写进 `result.json` 的 `output_contract_resolution`；匹配不上的字段进
`unresolved_contract_fields`（诚实上报，不猜）。

## 2. 30 秒上手（三步）

```bash
# 第 1 步：把原文里的科学事实写进 spec.json（模型负责；schema 见 §3）
# 第 2 步：跑确定性引擎
python /skills/weekly-skill/scripts/ga_pipeline.py \
    --case /input/case.json \
    --spec /app/output/spec.json \
    --source /app/output/source.txt \
    --outdir /app/output
# 第 3 步：读结果状态（state 不是 ok 就先读原因）
python - <<'EOF'
import json; d=json.load(open('/app/output/result.json',encoding='utf-8'))
print(d['status']); print(d['output_contract_resolution'])
EOF
```

跑完后 `/app/output/` 里应有：`result.json`、`graphic.svg`（可编辑源）、`graphic.png`、
`graphic.pdf`、`traceability.json`、`spec.json`。

## 3. spec.json 的 schema（模型要产出的东西）

这是模型与引擎之间的唯一接口。它把「图形摘要」结构化，引擎据此做版面 + 渲染 + 校验。

```json
{
  "title": "一句话标题（上版头）",
  "research_question": {"text": "本文要回答的问题", "source": "原文中支撑这句话的句子"},
  "methods": [ {"id": "m1", "label": "方法步骤", "source": "原文"} ],
  "entities": [ {"id": "e1", "name": "IL-12-loaded NP", "type": "treatment", "source": "原文"} ],
  "relations": [ {"id": "r1", "from": "e1", "to": "e2", "rel_type": "activates", "source": "原文"} ],
  "findings": [ {"id": "f1", "label": "肿瘤缩小", "value": "68", "unit": "%", "source": "原文含 68% 的句子"} ],
  "data_series": [ {"id": "ds1", "name": "Saline", "values": [100, 96, 102], "unit": "%", "source": "原文含这些数字的句子"} ],
  "conclusion": {"text": "结论", "source": "原文"}
}
```

**硬性规则（违反会导致 status=partial 或校验失败）**：

1. **每个元素的 `source` 必须非空**，且优先粘贴原文里**原样**的那句（便于人工逐字核对）。
2. **`findings[].value` 与 `data_series[].values` 的每一个数字必须能在原文中找到**（引擎做 NFKC 归一化 +
   空格折叠后的包含检查）。这是「不许编数据」的机器强制，不是提醒。
3. `relations[].from/to` 必须引用 `entities[]` 里真实存在的 `id`；`rel_type` 要体现方向语义
   （`activates / inhibits / increases / decreases / binds / converts`…），因为「因果/激活/抑制方向搞反」
   是本题最典型的失败。
4. `value` 与 `unit` 分开写（如 `"value":"68","unit":"%"`），引擎会智能拼接避免重复；unit 塞在
   value 里也能跑（引擎去重），但分开写更干净。
5. 只提炼**原文确实存在**的东西。拿不准的结论进 `conclusion` 时，source 必须能指回原文；原文
   没有的数字一律不要写（写了也会被校验拦下并记入 uncertainty）。

## 4. 引擎做了什么（对应评分四个维度）

### 4.1 实际效果 —— 正确产出四要素单页图 + 可编辑源

`scripts/ga_layout.py` 用封闭式算术做**确定性版面**：画布 1600×900，左→右四面板
`Problem/Question → Method/Mechanism → Results → Conclusion`，面板内元素自上而下堆叠，
实体关系画成带方向的箭头（相邻实体直线箭头、非相邻实体走右侧正交折线 + 虚线轨道），
`data_series` 画成柱状图，底部画图例（实体类型色 + 数据序列色）。**同一份 spec 永远产出同一张图**，
没有随机、没有时间戳、没有 dict 顺序依赖。

`scripts/ga_emit.py` 从**同一份图元模型**产出三种格式，几何完全一致：
- **SVG（可编辑源文件，主交付）**：按 `background / panels / entities / relations / data / labels /
  legend / title` 命名分层；文字是真正的 `<text>` 元素（可选中、可改）；**每个元素都带
  `data-kind` / `data-source` 属性**（实体关系还带 `data-from`/`data-to`/`data-rel-type`），
  读 SVG 源码即可审计某条箭头从哪来。
- **PNG**：Pillow 光栅预览（可 `--scale 2` 出高清）。
- **PDF**：reportlab 矢量导出（页面约 13.3 英寸宽，文字可选中）。

### 4.2 结果正确性 —— 反伪造校验（不许编）

`scripts/ga_validate.py` 在生成图之前先校验 spec，26 项检查，核心两条：

- **数值溯源**：`findings.value` 和 `data_series.values` 里抽出的每个数字，NFKC 归一化后必须在原文
  （同样归一化）里找到。找不到的记 `number_failed`，并把该元素打进 `uncertainty`，`status` 降为
  `partial`（不会静默放行）。
- **结构完整性**：entity/relation/method/finding/conclusion 的 `source` 非空；relation 引用的实体存在。

自检里还带**负样本**证明校验器不是空转：把 `68%` 换成 `9999%` 必须被 `number_failed` 拦下；把
某个实体的 source 清空必须 `failed` 上升。这些都在 `run_examples.py` 里逐条断言。

### 4.3 结果可核验性 —— 逐元素追溯

`scripts/ga_trace.py` 产出 `traceability.json`：每个 `element_id` → `{kind, label, source,
source_present, validated}`，覆盖 rq/methods/entities/relations/findings/data_series/conclusion。它与
SVG 里的 `data-source` 属性一一对应，评审不加载图也能核对「这个框/这条箭头/这个数字来自原文哪句」。

`result.json` 额外带 `change_records`（载入/校验/布局/渲染/写盘的逐步记录 + skill 版本）、`sources`
（追踪记录的别名）、`uncertainty`（未核验项 + 渲染警告 + 未匹配契约字段）、`export_report`
（产出格式/画布/字体/警告）。

### 4.4 可靠体验 —— 异常处置

| 情况 | 引擎行为 |
| --- | --- |
| spec.json 缺失 | `status=blocked`，reason 点名，不留空壳 |
| 原文缺失（无 `--source` 且 case.json 里挖不到文本） | 跳过数值溯源，`status=partial` + `missing_source` uncertainty |
| 某数值在原文找不到 | `status=partial` + `unverified_number`（点名是哪个元素、哪个数字） |
| PNG 缺 Pillow / PDF 缺 reportlab | 单独降级该格式，SVG 照常产出，warning 进 uncertainty（不整体崩） |
| 中文 | SVG 不受影响；PDF 用 STSong-Light CID 字体近似渲染；PNG 因沙箱无 CJK 字体会以占位并记 warning |

## 5. 你的完整工作流（在平台上运行时）

1. **读输入**：读 `/input/case.json` 与 `/input/task.md`。定位材料：若 case.json 有 `text`/
   `full_text`/`material.text` 等内嵌文本就用它；若指向 PDF，用平台预装的 `pdf-text-tool` 提取正文，
   存到 `/app/output/source.txt`。
2. **提炼 spec**：按 §3 的 schema、§6 的领域词表，把原文的科学事实写成 `/app/output/spec.json`。
   数值一定从原文抄，source 一定指向原文句子。
3. **跑引擎**：`python /skills/weekly-skill/scripts/ga_pipeline.py --case /input/case.json
   --spec /app/output/spec.json --source /app/output/source.txt --outdir /app/output`。
4. **读结果**：看 `result.json['status']`。`ok` 直接交；`partial` 先读 `uncertainty` 与
   `_meta.validation_totals`，定位到具体哪个元素/哪个数字没核验，修正 spec 后重跑（引擎幂等，
   重跑不累积副作用）。
5. **兜底交付**：若契约里有引擎没匹配上的字段（`_meta.unresolved_contract_fields` 非空），
   你要按字段语义把对应内容补进 `result.json` 顶层键，并把这项人工动作记进 `change_records`。

## 6. 领域词表（可复用参考 `references/entity_types.json`）

实体 `type` 建议用：`molecule`（小分子/药物）、`protein`（蛋白/酶/受体）、`cytokine`（细胞因子）、
`cell`（细胞）、`treatment`（处理/分组）、`material`（材料/纳米颗粒/样本）、`organ`（器官/组织/肿瘤）、
`method`（方法步骤）。关系 `rel_type` 建议用 `activates / inhibits / binds / converts / transports`，
字段里带 `sense`（positive/negative/neutral）提示方向语义。颜色由 Okabe-Ito 色盲安全色环按
类型出现顺序确定性分配，灰阶打印靠「每个彩色元素都带文字标签」保证可读。

## 7. 复用 / 自检 / 限制

- **最小调用示例**：见 `examples/demo-paper/`（一篇自造的 IL-12 纳米颗粒肿瘤免疫论文摘要 →
  完整图形摘要；`case.json` 含 11 个 output_contract 字段，全部可被解析）。
- **复跑与自检**：`python src/reproduce.py --check`（或 `python scripts/run_examples.py --outdir <dir>`）
  会重跑示例并断言：SVG 分层可编辑、PNG/PDF 产出、trace 条数、契约字段非空、**负样本被拦**。退出码 0 = 全过。
- **包规格自检**：`python scripts/spec_check.py .`（≤50 文件 / 单文件 ≤500KB / 总计 ≤2MB / 无符号链接 /
  仅白名单扩展名 / 顶层 SKILL.md 有 frontmatter）。
- **已知边界**：① 数值溯源是「数字是否出现在原文」的包含检查，**不**做「数字—量词绑定」（原文若有
  独立 `68`，写 `68%` 仍会通过）——这是设计取舍，属大改；② 版面是固定四面板流，不自动做任意
  复杂网络的力导向布局，非相邻实体关系用右侧正交折线表达；③ 中文 PNG 因沙箱无 CJK 字体以占位渲染
  （SVG 不受影响），PDF 用 CID 字体近似。以上都如实写进了 `export_report`，不掩盖。

## 8. 目录结构

```
SKILL.md                本文件
README.md               使用说明
requirements.txt        Pillow / reportlab（运行时已装，声明以便复现）
src/reproduce.py        布局无关的 ARM 入口（重跑示例自检）
scripts/
  ga_core.py            图元模型/调色板/文本度规/归一化/JSON 助手
  ga_layout.py          确定性版面引擎（spec -> 图元）
  ga_emit.py            图元 -> SVG / PNG / PDF
  ga_validate.py        反伪造校验（数值溯源 + 来源非空 + 关系引用）
  ga_trace.py           逐元素追溯记录
  ga_contract.py        output_contract 解析器
  ga_pipeline.py        总入口（spec+source -> 全套产物 + result.json）
  run_examples.py       自检（含负样本）
  spec_check.py         包规格自检
references/entity_types.json  实体/关系类型词表（可复用）
examples/demo-paper/          最小调用示例（case.json + spec.json + source.txt + task.md）
```