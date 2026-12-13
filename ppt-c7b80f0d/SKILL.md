---
name: paper2ppt
description: >
  把一篇学术论文（PDF 或已提取的正文文本）重组为可编辑、可放映、证据可回溯的学术 PPT（.pptx）。
  使用场景：用户要求「论文转 PPT / 学术汇报 / 组会 slides / paper to presentation」，
  要提取问题-方法-结果-结论主线、按听众和时长组织页级主张、把每页内容追溯回论文图表与原文，
  并用 python-pptx 生成文字/图表可编辑的 .pptx 与渲染预览。仅当任务是把论文做成演示稿时使用；
  不负责科研绘图本身的图形美化，也不负责写作润色。
---

# 论文转学术 PPT（paper2ppt）

把一篇论文变成「能讲、能核验、能编辑」的学术 PPT，是本 Skill 的全部职责。核心不是
「把段落贴进页面」，而是一次结构重写：一页一个主张，主张背后挂着论文里的某张图、
某张表或某段结论，且每一处数字/单位/图表编号都能回溯到论文原文。

## 何时使用

- 输入是一篇论文（PDF 或正文文本），输出要一份学术汇报 PPT。
- 要求「不要逐节搬运」「图表编号别错位」「数字别编造」「换成别的机器打开也不崩」。
- 需要页级证据映射（哪一页引了论文哪一张图/表/哪一段）。

相邻但**不属于**本 Skill 的：科研示意图的绘制美化、论文写作润色、公式/流程图的图形
设计。那些是 `科研绘图` / `学术语言润色` 类 Skill 的事。

## 输入 / 输出

输入（平台运行时固定，通常位于 `/input/`）：
- `/input/case.json`：论文正文（可能内联在 `text`/`content`/`material.text` 等字段，也可能
  只给一个 PDF 文件路径）、听众/时长/页数上限等约束、`output_contract`（评审要看到的产物字段）。
- `/input/task.md`：本题任务说明。
- 论文 PDF（若 `case.json` 只给路径），以及平台预装的解析工具（`pdf-text-tool` 等）。

输出（写入 `/app/output/`）：
- `deck.pptx`：python-pptx 生成的可编辑演示文件（标题/正文/图注/备注全部可编辑）。
- `evidence_map.json` 与 `result.json` 中的 `evidence_map` 字段：页级证据映射。
- `previews/slide_*.png`：每页渲染预览（Pillow 绘制，用于不打开 PowerPoint 也能核对版面）。
- `result.json`：`case_id` + 全部 `output_contract` 字段 + 诚实的 `status`/`sources`/`uncertainty`/`change_records`。

生成逻辑是**确定性 Python**（`scripts/` 下），只有「主线叙事」这一步需要你（模型）来做。
这样做的好处是：布局、证据映射、反编造核验都不靠模型临时发挥，可复现。

## 执行协议（按顺序，务必照做）

### 第 0 步：读输入
读 `/input/case.json` 与 `/input/task.md`。从 `case.json` 里找三样东西：
1. 论文正文：能否内联（`text`/`content`/`paper_text`/`material.text`…）直接拿到？
2. 约束：`audience`（听众）、`duration_minutes`（时长）、`max_slides`（页数上限）——写计划时遵守。
3. `output_contract`：评审要的字段名。**不要假设字段名**，确定性脚本会逐一解析，你只要保证内容齐。

### 第 1 步：拿到论文正文成文本文件
若正文已内联，原样写到 `/app/work/paper.txt`（UTF-8）。
若是 PDF：用平台 `pdf-text-tool` 提取全文（保留阅读顺序；图表提取为「Figure N. 图注」形式的
说明行；表格同理），把提取出的文本写到 `/app/work/paper.txt`。
- 若 PDF 加密/扫描无法提取文字，**不要硬造**：把现状写进 `/app/work/paper.txt`（能拿多少写多少），
  并在 result 的不确定项里如实标注「OCR/文字提取失败」。这比编造一篇假论文要强得多。

### 第 2 步（可选）：先看确定性脚本怎么拆论文
```
python /skills/weekly-skill/src/reproduce.py --case /input/case.json --paper /app/work/paper.txt --out /app/work/_baseline --work /app/work
```
读 `/app/work/_baseline/result.json` 里的 `outline`、`sources`（图/表清单、头条数字）。
这让你知道脚本已经识别出哪些图、表、数字——你写计划时引用它们就不至于张冠李戴。

### 第 3 步：写主线叙事 `slides_plan.json`（你最核心的产出）
把 `/app/work/slides_plan.json` 写成一份页级计划。这是本 Skill 相对「逐节搬运」的真正增量：
你基于论文自身的贡献（不是段落顺序）重排页面。

**每页一个主张**，模板如下（`kind` 见下）：
```json
{
  "deck_title": "论文标题（可简短改写，但别改事实）",
  "slides": [
    {
      "kind": "title",
      "title": "标题",
      "bullets": [{"text": "作者列表", "source": null}],
      "notes": "开场白（不是标题复读，讲清主线走向）",
      "transition": "过渡到下一页的一句话"
    },
    {
      "kind": "content",
      "title": "页标题（一个主张，不是章节名复读）",
      "claim": "本页一句话主张（可选）",
      "bullets": [
        {"text": "要点短语，可含论文里的确切数字", "source": {"kind": "section", "heading": "3 Results"}},
        {"text": "另一要点", "source": {"kind": "figure", "number": 2}},
        {"text": "超参要点", "source": {"kind": "table", "number": 1}}
      ],
      "notes": "讲这页时强调什么、被追问时能补什么证据（不要复读页面文字）",
      "transition": "过渡"
    }
  ]
}
```

**`kind` 取值**：`title`（封面）、`section`（章节分隔，展示主线转折）、`content`（正文要点）、
`figure`（专讲一张图，`figure` 字段填 `"Figure N"`，图注放 bullets）、`conclusion`（结论）、
`references`（参考文献）、`thank_you`。

**`source`（证据定位）四选一**，优先级从精确到粗：
- `{"kind":"figure","number":2}` → 引论文 Figure 2（编号必须存在）
- `{"kind":"table","number":1}` → 引论文 Table 1
- `{"kind":"section","heading":"3 Results"}` → 引某章节
- `{"kind":"paragraph","index":N}` → 引某段（N 是脚本在 result.json `outline` 或 `sources` 里给的段落序号；不确定就用 section 级）

### 第 4 步：跑确定性流水线生成 PPT
```
python /skills/weekly-skill/src/reproduce.py --case /input/case.json --paper /app/work/paper.txt --plan /app/work/slides_plan.json --out /app/output --work /app/work
```
脚本会：解析论文→套用你的计划→生成 `deck.pptx`→逐页核验→渲染预览→写 `result.json`。

### 第 5 步：读核验结果，修到全绿（循环上限 3 次）
读 `/app/output/result.json`，看两个字段：
- `status.state`：应追求 `"ok"`；`"partial"` 表示有硬违规。
- `verification.hard_violations`：**必须为 0**。逐条看 `verification.slides[*].violations`：

| 违规类型 | 含义 | 修法 |
|-|-|-|
| `number_not_in_paper` | 页面上有论文里不存在的数字（编造） | 改回论文原文的数字，或删掉该句 |
| `measurement_rewritten` | 数字+单位对在论文里不存在（如把 17.3% 写成 17.3、5 mL 写成 5 L） | 恢复原文的「数字+单位」 |
| `dangling_reference` / `dangling_figure_field` | 页面上引了不存在的 Figure N / Table N | 改成真实存在的编号（见 `sources.figures`/`sources.tables`） |
| `source_unresolved` | 某要点的 source 定位到了不存在的图/表/章节 | 修正 source，或删掉该要点 |
| `unsourced_bullet`（软） | 要点没写 source | 补上 source（封面/参考文献/分隔页可豁免） |

修完 `slides_plan.json` 后重新执行第 4 步。**不要**为了让状态变绿而删掉核验、也不要悄悄改论文原文——
核验器是本 Skill 的「诚实层」，它拦下的正是「把示意图当实验数据、把数字改错」。

### 第 6 步：（可选但推荐）产出真实 PDF 预览
若平台提供 `office_render` / `office_convert` 等工具，用它们把 `/app/output/deck.pptx` 渲染成
PDF/PNG 预览；拿不到这些工具就用脚本已经产出的 `previews/*.png`（已在 result.json 里登记）。

## 硬规则（不许违反）

1. **不许编数字/单位/图表**。页面上出现的任何数字、单位、图表编号，都必须能在论文原文里找到
   （核验器会逐项查；编造的会被 `hard` 拦下）。
2. **图表编号要对得上**。正文里说 `Figure 2`，本页引用的就必须是论文里真实存在的 Figure 2。
3. **示意图 ≠ 实验数据**。图页只展示图注+编号（脚本不含栅格图，图位是诚实占位），不把示意图
   当成数值结果去报。
4. **每页一个主张**。`content` 页要点 ≤ 7 条，长句由脚本按显示宽度截断，你要写的是短语不是段落。
5. **讲稿 ≠ 页面复读**。`notes` 写「过渡、强调点、被追问时的补充证据」，不把 bullets 抄一遍。
6. **主线跟着论文贡献走**。页序是「问题→方法→结果→局限→结论」，不是「Abstract→1→2→3…」逐节搬运。
7. **不脑补模板**。有给定模板（case.json 里的 `template` 字段）就遵其占位符/配色/页脚；没有就用
   脚本内置的 16:9 学术母版。错过页数上限（`max_slides`）要在 `uncertainty` 里说明。

## 确定性脚本一瞥（评审复现用）

- `scripts/paper_model.py`：论文→结构化模型（章节/段落/图/表/参考文献/每个数字及其位置）。
- `scripts/plan.py`：页计划 schema + 无模型兜底大纲 `auto_outline`（作为基线）。
- `scripts/build_deck.py`：python-pptx 生成可编辑 .pptx（16:9、字体、备注、溢出控制）。
- `scripts/verify.py`：反编造+证据映射核验（数字成员 / 数值+单位对 / 图表编号完整性 / 来源可回溯）。
- `scripts/render_preview.py`：Pillow 逐页 PNG 预览。
- `scripts/contract.py`：`output_contract` 字段名动态解析（永不硬编码字段名，未产出就写 not_found）。
- `src/reproduce.py`：布局无关的复现入口（`--case/--paper/--plan/--self-test`）。

复现：`python src/reproduce.py --self-test` 应输出 `SELF-CHECK 7/7` 且退出码 0；
`python src/reproduce.py --case <case> --out <dir>` 跑一次完整生成。

## 异常与降级

- 论文正文缺失/为空 → `status.state=error`，`uncertainty` 记 `U000 材料缺失`，不产出空 PPT。
- PDF 加密/纯扫描、公式是图片、字体导出缺失 → 在 `uncertainty` 如实标注，能做的部分继续做。
- 无栅格图（只有文字）→ 图页用「图编号 + 图注」诚实占位，不伪造图。
- 超过 `max_slides` / 模板占位符不足 → 记录到 `uncertainty`，不静默删页。