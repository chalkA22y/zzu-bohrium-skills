# SUBMISSION — evidence-deck（学术 PPT 生成，证据映射）

## 好任务

科研人员频繁把同一份材料"翻译"成幻灯片：组会、开题、答辩、评审。这一步的难点不在复制
段落，而在**取舍与重排**——哪些结果单独占页、方法压到几条、图 3 和图 4 谁先出现。现有
Agent 的典型失败：整段塞进文本框把页面压满；关键数字抄错或按印象取整；图表放占位图或
凭空生成曲线；改一页顺手改坏母版。本作品解决：**从科研材料确定性地产出结构清楚、每页
可追溯回原文、可编辑的学术 PPT**，并附可检查的版式预览。

## 好作品

一条命令完成端到端：

```bash
python src/reproduce.py --input /input --work /app/work --output /app/output
python src/reproduce.py --self-test    # 14 项断言全过退出码 0
```

- **输入**：`/input/case.json`（材料内嵌文本或 `material`/`pdf` 文件）+ `/input/task.md`
  （听众/页数/时长/语言约束）。JSON-Schema 风格的 `output_contract` 会被识别为契约，不会
  误当正文。
- **关键流程**：句子切分（保留字符偏移）→ 按叙事角色打分抽取主张（question/method/
  result/limitation/claim）→ 页级规划（每页有明确角色与要点预算）→ 从原文数据表重绘图表
  （matplotlib 图 + python-pptx 原生可编辑条形图双写）→ 生成可编辑 .pptx → reportlab 生成
  PDF 预览 + matplotlib 逐页 PNG 预览 → 写 `result.json`。
- **证据映射**：每页 `page_evidence_map[i].evidence[]` 含 `source_start`/`source_end`/
  `section`/`source_excerpt`（原文字符偏移精确到字节），任何数字都能核回原文。
- **诚实层**：材料缺失/无数据表/缺图分别降级 `blocked`/`partial`，并写入 `sources`/
  `uncertainty`/`change_records`，**不伪造数字、不放假图**。
- **输出**：`presentation.pptx`（可编辑，python-pptx 可重开）、`presentation.preview.pdf`、
  `previews/slide_*.png`、`result.json`（case_id + output_contract 字段 + status/sources/
  uncertainty/change records）。

## 好效果

- **可复跑**：脚本不读网络、不随机（matplotlib 仅渲染），同一输入产出确定结果；布局无关，
  在开发树 / 技能包 / ARM bundle 三种布局下都能定位脚本。
- **自检含负样本**：验证器会把篡改过的数字判为违规（`negative_control_caught`），证明核验
  不是空转；正样本 20 处数字/主张全部逐字命中原文、偏移合法。
- **跨平台一致**：Windows（Py 3.12）与 Linux 沙箱（Py 3.10.6）自检均 14/14，数字一致。
- **边界诚实**：PDF 文本提取依赖环境引擎（pypdf/fitz/pdf-text-tool）；中文在无中文字体的
  Linux 上预览可能退化为标准字体（正文数字/事实不受影响）。

说明：本作品聚焦「学术页面生成 + 证据映射」这一明确问题；对已有 PPT 的"多轮局部编辑并
保留母版不改坏"未做完整实现，相关局限见报告「已知缺陷与边界」。