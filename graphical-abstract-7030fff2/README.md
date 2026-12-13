# graphical-abstract — 可编辑科研图形摘要 Skill

把一篇论文的「研究问题 → 方法 → 核心结果 → 结论」提炼成一张**可编辑**的单页图形摘要：

- **可编辑源文件**：分层 SVG（background / panels / entities / relations / data / labels / legend / title 命名分组），文字是真 `<text>` 元素，**每个元素带 `data-kind` / `data-source` 属性**。
- **导出件**：PNG（Pillow）+ PDF（reportlab），与 SVG 出自同一份图元模型，几何一致。
- **逐元素追溯**：`traceability.json` 把每个框/箭头/数字/图例映射回原文句子。
- **反伪造校验**：图中所有数值必须能在原文里找到，找不到就 `status=partial` 并点名，不静默放行。
- **契约驱动**：按 `case.json` 的 `output_contract` 动态字段名落盘 `result.json`。

## 快速开始

```bash
# 完整流程见 SKILL.md §2/§5。核心一条命令：
python scripts/ga_pipeline.py \
    --case examples/demo-paper/case.json \
    --spec examples/demo-paper/spec.json \
    --source examples/demo-paper/source.txt \
    --outdir /tmp/ga-out
```

## 自检与复跑

```bash
python src/reproduce.py --check          # 重跑示例 + 断言（含负样本证明核验器非空转）
python scripts/run_examples.py --outdir /tmp/ga-selftest
python scripts/spec_check.py .           # 包规格自检（文件数/体积/白名单扩展名/frontmatter）
```

## 依赖

`Pillow`、`reportlab`（平台 fixed image 已装，`requirements.txt` 声明以便复现）。SVG 只用标准库。

## 已知边界

见 `SKILL.md` §7：数值溯源是「数字是否在原文出现」的包含检查（不做数字—量词绑定）；版面是固定四面板流；
中文 PNG 因沙箱无 CJK 字体以占位渲染（SVG 不受影响）。均已如实写进 `export_report`。