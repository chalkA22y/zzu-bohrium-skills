# 生物机制图与通路图绘制 Skill（biological-mechanism-pathway）

把一段生物通路/分子机制文字材料，变成**可被逐条质疑的机制陈述图**：

- 分层、文字可编辑的 **SVG 源图**（`<g id="compartments|edges|feedback-edges|nodes|node-labels|edge-labels|legend|...">`）
- 渲染 **PNG / PDF** 导出件
- **实体清单 + 关系清单**（每条实体/关系/方向都能回到材料的来源句子）
- **图例**（颜色/箭头/形状编码，由渲染参数自动生成，永远与图形一致）
- **校验报告**（errors/warnings，自动核对「实体标签是否在材料里」「数字是否来自材料」「图例是否覆盖全部关系类型」）
- 平台要求的 **result.json**（case_id + output_contract 字段 + 诚实 status/sources/uncertainty/change_records）

## 目录结构

```
SKILL.md                       # 主说明（frontmatter: name + description）
src/reproduce.py               # ARM 入口：重跑全套自检，布局无关
scripts/pipeline.py            # 端到端入口：case→material→spec→render→result.json（S0 兜底，退出码恒 0）
scripts/pathway.py             # 确定性核心：布局 + 渲染 + 图例 + 校验 + TSV 追溯
scripts/contract.py            # output_contract 解析 + result.json 构建（逐字段非空）
scripts/extract.py             # 材料 → 草稿 spec 的确定性候选抽取
scripts/run_examples.py        # 自检：示例 + 负样本 + 管线 + CJK + S0，全程断言
references/relation_semantics.json  # 关系动词 -> 类型映射（中英）
references/entity_rules.md     # 实体分类 + 命名规范
examples/erk-pathway/          # 一个完整示例（task.md / case.json / material.txt / spec.json）
requirements.txt               # matplotlib（PNG）、reportlab（PDF/CJK）
GITHUB_URL.txt                 # 公开仓库链接占位（如实写 N/A）
```

## 用法

### 在评测器里（保证按 /skills/weekly-skill 安装时的调用）

**第 0 步（必做，S0 兜底）：先跑端到端管线**，它保证 result.json + SVG 立刻落地，后续精修再跑一次：

```bash
python /skills/weekly-skill/scripts/pipeline.py \
    --case /input/case.json --task /input/task.md --out /app/output
# （可选精修）写好 /app/work/spec.json 后带上 --spec 重跑，即得 success 级结果
```

管线会：自动定位材料 → 无 spec 则确定性抽取草稿 → 渲染 SVG/PNG/PDF → 校验 → 用 contract.py 填满
output_contract 每个字段 → 写 result.json。**任何情况下退出码 0**（blocked/partial 也是合法交付）。

### 本地 / 云端自检

```bash
python scripts/run_examples.py                    # 示例+负样本+管线+CJK+S0，逐条断言
python src/reproduce.py                           # 等价入口（bundle 布局也能定位）
python src/reproduce.py --outdir /tmp/check       # 落盘产物供肉眼核验
```

成功判据：示例 9 实体 / 9 关系、validation 0 error 0 warning、SVG 含全部分层、
PNG/PDF 产出、负样本（错误类型/缺失实体/伪造数字/伪造标签）全部被 validator 抓住。

## 关键方法（为什么不画错）

1. **实体/关系抽取由 LLM 做、渲染/布局/校验由确定性脚本做**——重复运行结果稳定，图例与图形
   从同一份样式表生成，结构上不会「图例与图不符」。
2. **方向可追溯**：`relations[].from → to` 显式写上下游，TSV 里逐条带来源句子；负反馈
   单独标 `feedback:true` 画成绕左侧回环，不混入正向主线。
3. **抑制绝不画成激活**：`inhibition` 用 T 形横杠（红），`activation` 用箭头（绿），
   `binding` 无箭头，`modification` 虚线+箭头，`transport` 点线+箭头，`unknown` 虚线+“?”。
4. **只画材料里有的实体/数字**：`--material` 下脚本会把「标签逐字找不到」与「数字 token 不在
   材料里」标成 warning，人工补来源或删除。
5. **区室层级**：胞外→质膜→胞质→核 从上到下，跨膜受体放膜上，转录因子/基因放核内。

## 适用范围与边界

- 聚焦**生物通路/分子机制示意图**（点-边 + 区室 + 图例 + 可编辑源文件）。
- **不覆盖**定量数据图表（柱状/折线，属相邻数据图题）、版面美化、无来源文字的插画。
- 中文标签若在目标环境缺 CJK 字体，matplotlib 的 PNG/PDF 可能渲染为占位框（SVG 文本仍可编辑、
  可替换字体）；机制图核心标签（基因/蛋白符号）通常为拉丁字母，不受影响。
- `unknown` 关系是「完成将就」而非「确认」：凡拿不准方向/类型就标 unknown 并写进 uncertainty，
  由研究者复核。

## 复现与证据

`scripts/run_examples.py` 每次从头重跑示例 + 负样本，所有计数来自当次输出；`src/reproduce.py`
在 ARM bundle 布局下同样能定位并运行它（布局无关），是「产物确实来自脚本」的可复核证据。