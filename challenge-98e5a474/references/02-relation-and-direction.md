# 02 · 关系方向与箭头语法（打分红线）

> 结构画错比画得难看更致命。这里把「受控词表 → 箭头/横杠」与「方向归一化」讲透。

## 1. 受控词表（完整）

`type` 字段只允许这些动词（脚本 `scripts/vocab.py` 的 `RELATION_SEMANTICS` 是关键依据，同义动词会归一化）：

### 激活族（→ 实心箭头，有向）

`activates` `stimulates` `promotes` `upregulates` `induces` `enhances` `phosphorylates` `increases`

> 任一都画成**实心箭头**，语义 = 上游使下游"更强/更多/更活跃"。

### 抑制族（⊣ 端头横杠，有向）

`inhibits` `suppresses` `blocks` `downregulates` `represses` `decreases` `antagonizes`

> 任一都画成**端头横杠**（不是箭头）。`blocks`/`antagonizes` 也归此族——这是"抑制≠激活"的直接落点。

### 生成/转化/因果族（→ 实心箭头）

`converts_to` `produces` `generates` `catalyzes` `leads_to` `results_in`

### 分类族（▷ 空心三角）

`is_a` `subtype_of` `instance_of`

### 转运/易位族（⇢ 虚线箭头）

`translocates_to` `transports_to`

### 结合族（— 直线，无方向）

`binds` `interacts_with` `associates_with` `complexes_with`

### 包含/组成族（◇ 菱形）

`is_part_of` `part_of` `consists_of` `contains` `has_part`

## 2. 方向归一化（from → to）

`from` = 调节者/上游；`to` = 被调节者/下游。箭头永远 from 指向 to。

**被动语态陷阱**（高频错误）：

| 原文 | 正确写法 |
|---|---|
| "A activates B" | `from: A, to: B, type: activates` |
| "B is activated by A" | `from: A, to: B, type: activates`（"by" 后是上游） |
| "B is inhibited by A" | `from: A, to: B, type: inhibits` |
| "A is suppressed by B" | `from: B, to: A, type: inhibits` |

脚本会给含 `inhibited/activated/... by X` 的引文打 `relation_passive_dir` **警告**，提示复核方向——看到这个警告就去核对 `from/to` 有没有写反。

## 3. 包含 vs 并列（结构红线）

| 原文 | 错误画法 | 正确画法 |
|---|---|---|
| "complex X consists of A, B, C" | X→A、X→B、X→C 三条箭头 | `container X` 包住 A/B/C，或 `A is_part_of X` |
| "A is a subunit of X" | A→X 激活箭头 | `A is_part_of X`（菱形） |
| "A, B, C are three independent factors" | 画成容器嵌套 | 三个并列节点（真正的并列才并列） |

判断口诀：**"组成/属于/包含" → 容器或菱形；"先激发谁、谁抑制谁" → 箭头/横杠。**

## 4. 方向合法性自检（写完后自己过一遍）

1. 每条抑制是不是都用了抑制族动词（横杠）？
2. 每条激活是不是都用了激活族动词（箭头）？
3. 有没有被动语态没归一化就写进 from/to？
4. 有没有把"组成关系"误写成"并列箭头"？
5. 每个 from/to 的 id 是不是都在 entities 里出现过？

全过再交给脚本渲染。