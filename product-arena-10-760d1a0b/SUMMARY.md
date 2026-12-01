# lit-kg-evidence — 一页速览

把输入论文材料建成**每条节点/边都能回到原文段落与短引**的知识图谱，并真实执行查询、
记录别名合并/不合并、增量更新、否定与冲突。确定性 Python 标准库管线，0 次模型请求。

## 一条命令

```bash
python src/reproduce.py --in /input/case.json --out /app/output
python src/reproduce.py --self-test        # SELF-TEST OK 16/16
python src/reproduce.py --version          # lit-kg-evidence 1.1.0
bash verify.sh                             # 自检 + demo + 包规格
```

## 产物与证据

- `result.json`：`case_id/status`、`graph{nodes,edges}`、7 条真实查询、证据索引、
  对齐/冲突、增量日志、`coverage`、`uncertainty`。
- 每条节点/边：`source_id + paragraph_id + locator + 原文短引`；边另有
  `cue/condition/evidence_strength/attribution/voice`。
- 合成 demo 实测：`26 节点 / 11 边 / 7 查询`（`examples/demo_case`）。
- 真实 PDF 实测（stdlib PDF 引擎，单篇）：BERT `284/76/7`、RoBERTa `251/60/7`、
  Attention `156/38/7`；另有 BERT+RoBERTa 双篇 `527/136/7`。

## 契约与退出码

正常/部分/失败都会写 `result.json`（缺失 case.json 也写失败结果）；`--strict` 在非
success 或有 uncertainty 时退出 1；用法错误由 argparse 退出 2；管线导入失败退出 3，
只打印 `error: E3: ...` 一行与搜索路径，不抛 traceback。

## 已知限制

- 规则+词典抽取，领域外实体/关系可能召回不足（不伪造）。
- stdlib PDF 文本抽取不处理 CID/ToUnicode 字体，双栏阅读顺序按内容流。
- 位置是输入段落 id 或 PDF 生成的文本块 id，**不是**原 PDF 页码。
- 增量按全量重算但节点 id 稳定；未实现持久化图数据库。
- 未运行平台隐藏案例，不声称任何官方分数。
