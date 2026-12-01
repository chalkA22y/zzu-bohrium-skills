# 负样本（故意植入缺陷，用于验证核验器真的能抓错）

`injected-defects.md` 是 `examples/case-01-en-abstract/draft.md` 的**人工改写稿**，其中故意植入 6 类缺陷：

| 植入缺陷 | 位置 | 应当被哪个检查抓到 |
| --- | --- | --- |
| 引用编号 `[4]` → `[5]` | 第 1 段第 1 句 | `protected_tokens` |
| `12.5%` → `13%` | 第 1 段第 5 句 | `numbers` |
| `5mL` 未加空格 | 第 1 段第 3 句 | `residual_rules` / `measurements` |
| 删掉限定词 `may` | 第 2 段第 3 句 | `hedge` |
| 加入 `proves` | 第 1 段第 6 句 | `booster` |
| 把相关写成因果 `... proves that ... causes ...` | 第 1 段第 6 句 | `causal` / `correlation` |

运行 `python scripts/run_examples.py --negative-only` 会断言核验器**必须**判它不通过（退出码 2）。
如果这个负样本被报告为"通过"，说明核验器失效，不得采信任何正样本结论。

## 中文负样本 `zh-clean.md` → `zh-injected-defects.md`

中文没有词边界，很多检查在中文上会静默失效，所以中文缺陷必须单独有负样本：

| 植入缺陷 | 位置 | 应当被哪个检查抓到 |
| --- | --- | --- |
| 中英混用：`固定了` → `fix了` | 第 1 段第 1 句 | `mixed_language` / `residual_rules` |
| 括号风格不一致：`（a）` 与 `(b)` 同句混用 | 第 1 段第 2 句 | `bracket_style` |
| 程度副词被误删：`非常重要的` → `重要的`（结论强度被削弱） | 第 1 段第 3 句 | `degree` |

这个样本是本轮修复（D1 中英混用 / D2 括号风格 / D3 程度副词被误删）的回归护栏：
把其中任意一条检查改回宽松方向，它都会立刻变红。
