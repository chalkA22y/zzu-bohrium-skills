# apparatus-route-diagram — 实验装置与技术路线图 Skill

把科研材料（装置清单、方法段、工艺描述、技术路线）变成**可编辑的分层 SVG 装置/路线图**，
并渲染 PNG/PDF、逐字溯源到原文。

## 依赖

- 无第三方硬依赖即可画 SVG（主交付）；`Pillow`（PNG 预览）、`reportlab`（矢量 PDF）按可用性
  自动降级。Python 3.8+。
- 中文字体：PDF 用 reportlab 内置 STSong-Light（无需装字体）；PNG 用系统 CJK 字体（可选）。

## 快速开始

```bash
# 1) 生成 scene 模板，照着填语义
python3 scripts/run_case.py --work /app/work --init-scene

# 2) 材料落纯文本（逐字核验语料）
python3 scripts/extract.py /input --out /app/work/source.txt

# 3) 一条命令跑完布局+渲染+核验+导出
python3 scripts/run_case.py --case /input/case.json \
    --scene /app/work/scene.json --sources /input \
    --work /app/work --out /app/output/result.json --assemble

# 4) 自检（离线，不依赖案例）
python3 scripts/selfcheck.py
```

复现入口（三种布局都能跑）：

```bash
python3 src/reproduce.py --case /input/case.json --scene /app/work/scene.json \
    --sources /input --out /app/output/result.json --work /app/work
```

## 本地跑示例（产物是示例，不是正式案例结果）

```bash
python3 src/reproduce.py --case examples/case.json --scene examples/scene.json \
    --sources examples/source-material.txt --out /tmp/out/result.json --work /tmp/out/work
```

会在 `/tmp/out/` 产出 `figure-1.svg/.png/.pdf`（装置图）+ `figure-2.svg/.png/.pdf`
（技术路线图）+ `result.json`。

## 参数（scripts/run_case.py）

| 参数 | 说明 |
|---|---|
| `--case` | case.json（默认 `/input/case.json`） |
| `--out` | result.json 输出（默认 `/app/output/result.json`） |
| `--work` | 工作目录（默认 `/app/work`） |
| `--scene` | scene.json 路径（默认 `<work>/scene.json`） |
| `--sources` | 材料文件/目录（默认扫 `/input`） |
| `--scaffold` / `--list-contract` / `--init-scene` / `--assemble` | 子命令 |

环境变量：`SKILL_SCRIPTS`（覆盖脚本目录定位）、`CJK_FONT`（指定 PNG 中文字体文件）。

## 布局无关性

入口 `src/reproduce.py` 会用多候选探测定位 `scripts/`（开发树 / 技能包 / ARM bundle
三种布局都能跑），命中判据是目录含 `run_case.py`。找不到会打印搜索过的位置并提示设
`SKILL_SCRIPTS`，不静默失败。

## 目录

```
SKILL.md           入口说明（frontmatter + 完整执行/输出/异常）
src/reproduce.py   复现入口（布局无关）
scripts/
  scene.py         图元注册表 + 场景校验 + 中间表示
  layout.py        分层布局 + 连线路由
  render.py        SVG/PNG/PDF 三后端
  validate.py      逐字溯源 + 拓扑/方向/成环 核验
  extract.py       材料 → source.txt
  run_case.py      案例编排器
  selfcheck.py     离线自检（正/负样本）
references/        场景 schema / 布局导出 / 质量闸门
examples/          自造装置+路线材料的最小示例（明确标注为示例）
RESULTS.md         示例上的运行证据
```

## 限制

- 不判断实验方案科学性；不做数据拟合/数值分析；不换排版/投稿格式。
- 图面几何是自动布局（拓扑驱动），不是 P&ID 级精确管道走向。
- 详见 `SKILL.md` 的「能力与边界」「异常与降级」。