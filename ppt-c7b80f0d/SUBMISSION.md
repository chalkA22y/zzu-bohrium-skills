# SUBMISSION.md — 论文转学术 PPT（paper2ppt）

## 好任务

把一篇学术论文组织成可放映、可编辑、证据可回溯的汇报 PPT，是每个研究生周会、组会、开题、
结题都要做的重复劳动。真正的难点不是「生成 slides」——任何通用工具都能拼出页面——而是：

- 主线要跟着论文自身的贡献走，而不是把 Abstract→结论逐节搬运；
- 页面上的数字、单位、方法名、图表编号必须与论文一致（把示意图当实验数据、把 17.3% 写成
  17.3、引用不存在的图，都是实际汇报里高频且致命的事故）；
- 每一页能被复核：这条结论挂在论文哪张图/哪张表/哪一段；
- 换机打开、导出 PDF 后字体/版式不崩，源文件仍能逐页编辑。

现有通用 PPT 工具对「结构重写 + 证据保真」几乎不负责。本 Skill 针对的正是这条链路。

## 好作品

方案 = **确定性 Python 管道 + 一道反编造核验门**，只有「主线叙事」需要模型。

1. `paper_model.py` 把论文拆成**事实模型**：章节、段落、图/表（编号+图注）、参考文献，以及
   **每个数字/数值+单位在原文的位置**（这是唯一的「事实库」，只记录字面存在的东西）。
2. Agent 按 `plan-schema.md` 写 `slides_plan.json`：一页一个主张，每个要点带 `source` 定位
   （图/表/章节/段落）。重排页面 = 主线增量；确定性 `auto_outline` = 无模型兜底基线。
3. `build_deck.py` 用 python-pptx 生成**可编辑** 16:9 .pptx（含讲稿备注、溢出控制、跨平台字体）。
4. `verify.py` 逐页核验四件事：每个数字在论文里、每个「数字+单位」对在论文里（抓单位改写）、
   每个 `Figure N`/`Table N` 命中真实存在的图/表、每个要点 source 能回读原文。硬违规记 `hard`、
   降级状态并逐条点名，**绝不偷偷改内容**。
5. `contract.py` 把 `/input/case.json` 的 `output_contract` 字段名**动态解析**到产物（永不硬编码
   字段名，未产出写 `not_found`），产出诚实的 `status/sources/uncertainty/change_records`。

输入：`/input/case.json`（论文正文/约束/契约）+ 论文 PDF（Agent 用平台 `pdf-text-tool` 提文字）。
输出：`deck.pptx` + `evidence_map.json` + `previews/*.png` + `result.json`。

## 好效果

- 自带示例（自造论文 GridFormer，非真实论文）：10 页主线 PPT，`self-test` 7/7，硬违规 0。
- **负样本能被打出**：给页计划塞一个论文里不存在的 `99.9%` 和 `Figure 9`，核验器如实报
  `number_not_in_paper` + `measurement_rewritten` + `dangling_reference`（证明核验器不是空转）。
- **正样本不被误杀**：论文原文的 `17.3%`、`421.7` 等真实数字不报违规。
- 相对基础 Agent 的增量：基础 Agent 只拿 pdf-text-tool 把段落贴进页；本 Skill 提供主线重排协议 +
  可编辑产出 + 逐项反编造/证据回溯，让「讲得通、核得回、打得开」变成可复核的确定性结果。
- 可复现：`python src/reproduce.py --self-test` 退出码 0；整包复制到全新目录仍能跑。

（以上均为自造样例上的运行证据；正式 3 个固定案例的对照由平台统一评测。）