# Demo example（示例，非正式案例结果）

这个目录是一份自带的**最小调用示例**，用来演示接口和完整流程；
它的产物是示例，不冒充平台正式案例的结果。

- `data.csv` — 源数据表（3 组 × 2 系列，含 mean 与 sem 误差列）
- `case.json` — 案例描述：`figure_spec`（图型、x/y、系列、单位）+
  `output_contract`（要求返回的字段）
- `task.md` — 自然语言任务说明

跑一次：

```bash
python src/reproduce.py --input examples --work /tmp/work --output /tmp/out
```

输出在 `/tmp/out/`：`figure1.svg`（可编辑矢量）、`figure1.png`（300 dpi）、
`figure1.pdf`（矢量）、`result.json`（含 data_mapping 与 verification）、
`data_mapping.json`、`source_table.json`。