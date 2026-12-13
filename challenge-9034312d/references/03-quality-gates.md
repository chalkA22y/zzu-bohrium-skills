# 交付前质量闸门与失败清单（references/03-quality-gates.md）

## 五道自动闸门（scripts/validate.py，result.json 的 verification.checks）

1. `unique_ids` —— 节点 id 唯一。重复 → fail。
2. `node_labels` —— 每个节点都有 label。空 label → fail。
3. `node_traceability` —— 每个节点 `source.quote` 在材料里**逐字**命中。
   `fuzzy_match`（去标点后命中）→ warn；`unverified`（找不到）→ fail。
4. `marking_consistency` —— `recycle`/`return` 边必须 `direction=backward`；反之
   `direction=backward` 必须是 recycle/return。不一致 → warn。
5. `acyclic` —— 剔除 backward 边后主流向无环；否则说明有回流漏标 backward → fail。

逐字核验分三档：`verified`（空白归一后原样子串命中）、`fuzzy_match`（去标点后命中，
提示"非逐字，请核对"）、`unverified`（找不到 = 编造或抄错）。`fuzzy_match` 不挡交付
但进 `uncertainty`；`unverified` 让 `verdict=fail`、`status` 降级。

## 边级失败（进 failures）

- 节点/边 `source.quote` 找不到（编造）。
- 边 `from`/`to` 指向未声明的节点（悬空连接）。
- 节点/边 quote 为空。

## 交付前手工要过的门

1. **核对顺序**：路线图里步骤/阶段是否按材料正文编号顺序（不是并列堆着）。
2. **核对方向**：每条物料/信号/回流箭头的 `from→to` 是否与原文"X 送入 Y""返回 Z"一致。
3. **核对名称与参数**：每个 `label` 是否材料原词，参数（温度/体积/条件）只在原文有才写。
4. **核对回流**：回流/返回边是否都标了 `backward`。
5. **核对图例**：图上用到的 kind 是否都在 `legend` 里，图例文字与线型颜色一致。

## 已知失败清单（会诚实降级、不装成功）

- 材料里根本没有某类信息（如没写仪表）→ 不造，`traceability` 里根本没有多余元素。
- 引文抄得和材料有个别标点差异 → `fuzzy_match` 警告，提示回改。
- Linux 无中文字体 → PNG 豆腐块，`uncertainty` 声明以 SVG/PDF 为准。
- PDF 后端缺失 → `pdf not_produced`，仍交付 SVG+PNG。

## 状态判定（只由校验决定，不由乐观决定）

- 全部 pass 且渲染成功 → `status=complete` / `case_status=complete`。
- 有 fail（编造/悬空/成环）→ `status=partial`；硬失败（无 material 可比对/引文空/label 空）
  → `case_status=blocked`，逐条写进 `missing_information`。
- 骨架阶段 → `incomplete`。

## 自检（scripts/selfcheck.py）

12 条断言：正样本全通过 + 4 个负样本（伪造引文、悬空连接、漏标 backward 的回流、
重复 id）都被拒绝 + 确定性（两次渲染逐字节一致）。跑通应输出
`SELFCHECK PASS: 12 passed, 0 failed`。