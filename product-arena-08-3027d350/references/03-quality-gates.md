# 交付前的质量闸门

解析跑完不等于可以交。下面六项逐条过一遍，任何一项不过就不要声明 `complete`。

## 闸门 1：契约字段覆盖率

```bash
python3 scripts/run_case.py --case /input/case.json --payload /app/work/_payload.json --validate
```

- `missing_count == 0` → 可以声明 `complete`。
- 有缺失但**缺失有正当理由**（材料里确实没有）→ `status=partial`，把理由写进 `uncertainty`。
- 有缺失而理由是"没来得及做" → 仍然 `partial`，并写明还差什么。
- **禁止**为了把 `missing_count` 刷成 0 而填入猜测内容。

## 闸门 2：阅读顺序抽检

打开 `/app/work/analysis.json`：

- `stats.columns_by_page` 与论文实际栏数是否一致；
- 若为 2，`lines` 里同一页的左栏行是否连续，之后才是右栏行；
- 有没有 `L1 R1 L2 R2` 这种交错——有就是没生效。

## 闸门 3：页眉页脚污染

- 检查 `removed_headers_footers` 里的条目是不是真的页眉页脚；
- 若误删了正文（例如每页重复出现的章节标题被当成页眉），需要在
  `uncertainty` 里说明，并考虑关掉该剔除（改动 `strip_headers_footers` 的阈值后重跑）。

## 闸门 4：首尾完整性

- 第一页：论文标题、作者、单位、摘要是否都在结果里；
- 最后一页：参考文献最后一条是否被截断；
- 总页数与实际页数是否一致（`stats.pages`）。

## 闸门 5：诚实性

- `uncertainty` 不能为空，也不能是套话；
- 若 `degraded=true`，**必须**明说没做分栏纠正；
- 若走了 OCR，必须说明 OCR 的不确定性；
- 缺失的页、读不出的区域，要指出具体位置。

## 闸门 6：可回溯性

- `evidence` 里要有 `backend`、`pages`、`locator_scheme`；
- 关键结果要带 `page` 字段；
- 第三方拿着结果 + 原 PDF，能定位到具体页码。

## 闸门 7：两个状态与答案核验（交付审计）

- `parse.status` 与 `case_status` 必须**分别**给出结论，且都由检查决定；
- 骨架一律 `incomplete`；答不出的字段进 `missing_information` 并让 `case_status=blocked`；
- `answer_evidence` 的 `checked/verified` 必须是**回原文逐字重查**的真实计数，
  不是"我认为对"；表格答案要给 `table/row/column/value`，派生数字要能重算；
- `verification` 逐条列出**实际执行过**的检查与 pass/fail。

## 自检命令

```bash
python3 scripts/selfcheck.py     # 期望 SELFCHECK PASS 15/15
python3 scripts/extract_pdf.py --probe
```

`selfcheck.py` 是离线逻辑自证，覆盖分栏、栏推进、页眉页脚、中英文拼接、
上下标、标题/题注分类、降级路径、端到端与表格候选，以及交付审计的三条
（答不出但读得进 → parse ok + case blocked、逐字核验拒绝编造、元字段落到根上）。
它通过不代表案例结果正确，但失败一定说明代码坏了。
