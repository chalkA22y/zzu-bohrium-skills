# scene.json 结构约定（references/01-scene-schema.md）

scene.json 是本 skill 的**结构化中间表示**。你（Agent）从材料抽取语义，落成这份 JSON；
布局/渲染/核验全部从这里读。字段：

## 顶层

| 字段 | 必填 | 说明 |
|---|---|---|
| `title` | 建议 | 图组名 |
| `figures` | 二选一 | 多张图的数组；每张图 = 一个完整子 scene。缺省时把顶层本身当单图 |

一份 case 常同时要「装置图 + 技术路线图」，用 `figures` 放两张图。

## 一张图（figure）的字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `diagram_type` | 否 | `apparatus`（默认 lr 左→右）\| `route`（默认 tb 上→下）\| `combined` |
| `orientation` | 否 | `lr`（装置）\| `tb`（路线）。缺省按 diagram_type 推断 |
| `title` | 否 | 图名 |
| `notes` | 否 | 图中未说清的关系 / 待人工确认项 |
| `nodes` | 是 | 实体数组 |
| `edges` | 是 | 连接数组（可为空） |
| `legend` | 否 | `{kind: 中文名}`，缺省用内置图例 |

## node 字段

| 字段 | 说明 |
|---|---|
| `id` | 唯一标识，如 `E1`/`S2`；同类部件分开编号 |
| `label` | 显示文字，**用材料原词**（如「预热器（120 ℃）」） |
| `kind` | 图元类型（见下），决定形状/颜色 |
| `source.locator` | 材料定位，如 `§2 第3句` |
| `source.quote` | **逐字**抄材料里的一句话（validate 核这句是否在 source.txt 里逐字出现） |
| `x` / `y` / `w` / `h` | 可选手工坐标（所有节点都给了才整表生效，否则自动布局） |

## edge 字段

| 字段 | 说明 |
|---|---|
| `id` | 唯一，如 `F1` |
| `from` / `to` | 节点 id；**from→to 永远是实际流向/先后方向** |
| `kind` | 边类型（见下） |
| `direction` | `forward`（默认）\| `backward`（回流/循环/返回，从下游指回上游） |
| `label` | 线上标注，如物料名「未反应气体回流」 |
| `source.locator` / `quote` | 同 node，逐字引文 |

## 节点 kind 全集（scripts/scene.py 是唯一权威源）

`start` `end`（胶囊）· `tank` `vessel`（矩形）· `reactor`（圆角+搅拌桨）·
`pump`（圆+叶轮）· `valve`（蝶阀）· `heater`（加热）· `cooler` `exchanger`（冷却）·
`column` `tower`（塔盘）· `sensor` `instrument` `meter`（圆）· `material` `energy`
`signal`（标注）· `stage` `step` `process`（流程框）· `decision`（菱形）·
`milestone`（粗框）· `output` `result`（圆角）· `other`（默认矩形）

## 边 kind 全集（同一权威源）

`pipe`（管线，实线）· `flow`（物料流）· `energy`（能量，虚线）· `signal`（信号，点线）·
`sequence`（先后，实线）· `dependency`（依赖，虚线）· `recycle` `return`（回流，红）·
`branch`（分支，无箭头）· `attach`（装配/安装，灰点线，无箭头）

## 写法三条铁律

1. **名称用原词**，参数只在原文有写时才放进 label（如原文写 120 ℃ 才写「预热器（120 ℃）」）。
2. **quote 逐字**：直接复制 source.txt 里的一段，不改写、不加字、不缩略。
3. **不画没有的东西**：材料没写的连接方向、管路、组件，一律不造。