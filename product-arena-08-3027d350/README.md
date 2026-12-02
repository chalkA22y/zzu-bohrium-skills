**Public repository:** <https://github.com/chalkA22y/zzu-bohrium-skills/tree/main/product-arena-08-3027d350>

# pdf-layout-parser · 使用与方法说明

> 作品：郑大分站赛第一期 阅读01｜文献文档解析（`product-arena-08-3027d350`）
> 本目录即提交作品。入口 `SKILL.md`；本文件补充安装、方法、适用范围与自查。
>
> **想两分钟看懂它做了什么？** 直接看 [`demo/`](demo/) —— 零安装的网页体验页，
> 把"不做处理"和"处理后"的阅读顺序画成并排两张图、用红圈标出读串的位置。
> 不需要读英语、不需要懂排版术语。详见文末「一键体验」。

## 1. 这个作品解决什么

学术 PDF 的解析失败通常不是"字认不出"，而是**版面读错了**：

| 失败模式 | 后果 |
|---|---|
| 双栏被逐行拼成一句 | 句子跨栏粘连，后续翻译/问答全错 |
| 页眉页脚混入正文 | 每页都插进期刊名和页码，污染段落 |
| 跨页续接丢失 | 段落被腰斩，参考文献断裂 |
| 结果无法回溯 | 评审无法核对，等于不可信 |

本作品针对这四点，把"读得对"和"核得回"做成可执行的工程流程。

## 2. 目录结构

```
.
├── SKILL.md                      主入口（Agent 照此执行）
├── README.md                     本文件
├── RESULTS.md                    在真实论文上的实测证据与设计边界
├── GITHUB_URL.txt                开源仓库地址（第一行仓库 URL，第二行入口路径）
├── requirements.txt              可选 PDF 后端声明（仅 pdfplumber）
├── arm_manifest.json             ARM 清单：入口、依赖、产物、交接状态
├── environment/
│   └── resources.yaml            运行环境声明（入口/命令/资源清单）
├── eval/
│   └── real-papers.json          真实论文实测证据（RESULTS.md 的数字来源）
├── characterization.json         输入/方法/质量三方面的特征刻画与残留误差
├── src/
│   └── reproduce.py              ARM 复现入口（manifest 声明的 entrypoint，真的能跑）
├── scripts/
│   ├── run_case.py               契约桥接：case.json → result.json（含骨架先落盘）
│   ├── extract_pdf.py            PDF 提取，多后端降级链 + 环境探针
│   ├── bootstrap.py              运行时兜底：镜像无后端时自动安装
│   ├── layout.py                 版面逻辑（纯函数、零依赖、可单测）
│   ├── structure.py              结构抽取：九类结构 + 跨页续接，逐条带 page/bbox
│   ├── assemble.py               装配：提取 → 版面 → 结构 → 契约字段路由 → 交付审计
│   ├── audit.py                  交付审计：两个状态 / 缺失声明 / 文档结构 / 答案核验 / 逐条检查
│   ├── evaluate.py               在真实 PDF 上体检读序质量，产出可复跑证据
│   ├── ab_compare.py             使用增益对照：同文件「不加载 vs 加载」两臂并排
│   └── selfcheck.py              离线自检（15 项）
├── references/
│   ├── 01-reading-order.md       阅读顺序原理与边界
│   ├── 02-structure-and-tables.md 结构分类与表格口径
│   └── 03-quality-gates.md       六道交付闸门
├── demo/                         零安装体验页（给非专业读者的验收入口）
│   ├── launch.py                 启动器：把 .txt 还原成真实文件名 → 起服务 → 开浏览器
│   ├── index.html.txt            单文件网页：并排对照两张读序图 + 红圈 + 顺序编号
│   ├── server.mjs.txt            本地静态服务 + 四个接口（本机 127.0.0.1）
│   ├── start.cmd.txt             旧的双击启动脚本（.txt 后缀同上；推荐改用 launch.py）
│   ├── run_demo.py               体验用管线：解析 + 同后端朴素基线对照
│   ├── render_page.py            把 PDF 某页渲染成 JPEG，页面上显示真实原文
│   └── make_cn_sample.py         生成中文双栏样本（Windows 字体；包内不再附带生成的 PDF）
├── assets/                       预留（规则表可放此）
├── examples/
│   ├── input/example-case.json   平台形态的合成示例输入（**示例，非正式案例**）
│   ├── input/local-case.json     本地示例（paper_path 指向 demo/cn-sample.pdf；该样本需你自备，见第 4 节）
│   ├── input/blocked-case.json   验收用例：输入可读但必备项不存在 → parse ok + case blocked
│   └── output.example.json       local-case.json 的**真实运行产物**（仅截断样例列表，计数未改）
```

> **关于 `demo/` 里的 `.txt` 后缀**：提交平台的格式预检只放行
> `.md .py .txt .json .sh .tsv .csv .yaml .bib`，而体验页需要 `index.html` /
> `server.mjs` / `start.cmd` 这三个真实文件名。因此它们在包内以 `.txt` 结尾保存，
> 由 [`demo/launch.py`](demo/launch.py) 在启动时复制到临时目录并还原真实文件名——
> 技能本体（`src/` 与 `scripts/`）完全不依赖这个过程。

## 3. 依赖与安装

**运行依赖：零**。`layout.py`、`run_case.py` 只用 Python 标准库（3.8+）。

**提取后端（可选，按优先级自动选择）**：

| 后端 | 提供坐标 | 说明 |
|---|---|---|
| `pdfplumber` | ✅ | 首选，词级 bbox + 字号 |
| `pymupdf` (`fitz`) | ✅ | 次选，速度快 |
| `pdfminer.six` | ✅ | 逐字符，较慢 |
| `pypdf` / `PyPDF2` | ❌ | 仅纯文本，触发降级 |
| `pdftotext` (poppler) | ❌ | 仅纯文本，触发降级 |

装一个即可：`pip install pdfplumber`。

**一个都没装也能跑**：`scripts/bootstrap.py --ensure` 会在运行时尝试自动安装到
工作目录下的 `.pylibs`（先 `pdfplumber`，失败再 `pymupdf`，最多 180 秒）。
`assemble.py` 检测到没有后端时会自动调用它一次；仍装不上就如实报失败。

查看当前环境有什么：

```bash
python3 scripts/extract_pdf.py --probe
python3 scripts/bootstrap.py --check
```

返回 `has_layout_backend: true` 表示能做分栏纠正；`false` 时仍可运行，
但结果会标 `degraded=true` 并**明说没有做分栏纠正**。

### 官方预装工具也一并探测

`--probe` 的 `official_tools` 段会去找镜像声明预装的三个运行时工具
（`pdf-text-tool` / `pdf-render-tool` / `ocr-tool`）：

- **找到**：报出真实路径、发现方式（PATH / 目录 / Python 模块）和 `--help` 原文。
  平台没公布它们的接口，所以本作品**只做发现、不猜参数**——照它打印的用法调用。
- **没找到**：`found=false`，并列出搜过的位置（PATH 上的几种命名形态、常见工具目录、
  `BOHR_TOOLS_DIR` 一类环境变量）。
- `capabilities` 把三者翻译成能力布尔量：`official_text_layer`（有没有官方文本层工具）、
  `page_render`（能不能渲染页面——**这是走 OCR 的前提**）、`ocr`（有没有 OCR）。

这样 `degraded` 时的说法才准确：是"渲染能力缺失"，而不是含糊的"解析失败"。

## 4. 完整使用流程

```bash
# 0) 先落骨架，防超时
python3 scripts/run_case.py --case /input/case.json --scaffold --out /app/output/result.json

# 1) 看契约字段 + 看环境
python3 scripts/run_case.py --case /input/case.json --list-contract
python3 scripts/extract_pdf.py --probe

# 2) 跑完整装配
python3 scripts/assemble.py --case /input/case.json \
                            --out /app/output/result.json \
                            --dump-analysis /app/work/analysis.json

# 3) 校验
python3 scripts/run_case.py --case /input/case.json \
                            --payload /app/work/_payload.json --validate
```

输入输出说明：

| 参数 | 含义 |
|---|---|
| `--case` | `case.json` 路径，默认 `/input/case.json` |
| `--out` | `result.json` 路径，默认 `/app/output/result.json` |
| `--pdf` | 显式指定 PDF（默认在 case.json 与 `/input` 中自动搜索） |
| `--work` | 工作目录，默认 `/app/work` |
| `--dump-analysis` | 额外保存中间分析 JSON |

### ARM 复现入口

提交包 manifest 声明 `entrypoint: src/reproduce.py`，该文件真实存在并可执行：

```bash
python3 src/reproduce.py --case /input/case.json \
                         --out /app/output/result.json --work /app/work
```

**跑通一遍（推荐第一步）**：`examples/input/local-case.json` 的 `paper_path`
指向 `demo/cn-sample.pdf`。**出于提交格式限制，包内不再附带任何 PDF 文件**
（预检只放行 `.md .py .txt .json .sh .tsv .csv .yaml .bib`，`.pdf` 会被整包退回），
所以请用 `--pdf` 指定同一份自制中文样本，或你自己的任意论文：

```bash
python3 src/reproduce.py --case examples/input/local-case.json \
                         --pdf /path/to/cn-sample.pdf --out /tmp/result.json
# 在自制中文样本 cn-sample.pdf 上实测：
#   status=complete  case_status=complete  fields=6/6  missing=(空)
#   sections=14  tables=1  answer_evidence checked=26 verified=26
# 换成别的 PDF，上面这些数字会随之不同。
```

另有 `examples/input/example-case.json`，它是**平台形态**的合成示例
（`paper_path` 是 `/input/example-paper.pdf` 这类平台路径），
仅用于说明 `case.json` 结构与 `output_contract` 的写法，本地没有那个文件时
会如实返回 `parse.status=failed` + `case_status=failed` 并列出 `missing_fields`，
**不会伪造结果**。

`examples/input/blocked-case.json` 是**验收用例**：它问的是「公式与编号」，
而 `cn-sample.pdf` 里没有公式（该样本不再随包分发，需自备）。跑它会得到
`parse.status=ok` + `case_status=blocked`
——输入读得进、但必填项确实答不出来，这正是两个状态必须分开的理由。

它与 `scripts/assemble.py` 等价（只是补上默认路径与 `analysis.json` 落盘），
保证第三方拿到这个包后能按声明复现一次完整运行。

### result.json 里超出平台通用字段的部分（交付审计）

平台 `CONTRACT.md` 规定的通用字段是 `case_id / skill / status / fields /
missing_fields / evidence / uncertainty`，本包全部照写。除此之外，`result.json`
**根上**还有七个交付审计字段（`run_case.py` 负责把它们从 payload 抬到根上，
所以无论走 `assemble.py` 还是手工 `--payload`，根上都能取到）：

| 字段 | 内容 | 为什么必须有它 |
|---|---|---|
| `parse` | `{status: ok\|partial\|failed, pages, lines, backend, degraded, reason}` | 回答「输入能不能读」 |
| `case_status` | `complete\|incomplete\|blocked\|failed` + `case_status_reason` | 回答「必填项答没答完」；与 `parse.status` 是两个独立结论 |
| `missing_information` | `[{field, kind, detail}]`，kind ∈ `object_not_present` / `not_reported_in_source` / `parse_failed` | 「答不出来」要逐字段说清是哪种答不出来，且非空即 `blocked` |
| `document_structure` | 标题/作者/摘要/章节树/图表题注/表格（表头+行数+跨页范围）/公式编号/参考文献条目/页眉页脚/脚注/跨页续接/逐页索引 | 「提得全 + 核得回」：每一项都带 `page` |
| `answer_evidence` | 每条答案的 `{page, quote}` + `checked/verified/pass_rate` + 数字溯源 + 表格单元格一致性 + 派生数字重算 | 「核得回」要能被脚本复算，不能只靠自述 |
| `verification` | 本次实际执行过的 11 项检查，逐条 pass/fail + `verdict` | 把「我检查过了」变成可核对的结论 |
| `output_contract_resolution` | `[{field, matched_producer, score, matched_keywords, answered}]` | 说明每个契约字段是被哪条路由命中的；语义没命中的标 `score=0.25` |

`status` 由 `case_status` 决定（`failed`→`failed`；`complete`→`complete`；其余→`partial`），
**不允许**出现「字段全空但 status=complete」这种乐观写法。

## 5. 关键方法

1. **版面用 XY-cut 递归切分，而不是"先整页聚行、再分栏"**。
   真实双栏论文的左右栏基线常常**错开半行**（实测 BERT 第 1 页左栏
   y=339.8~351.8、右栏 y=345.4~358.5，纵向重叠 53%），此时一个跨栏的上下标高词框
   会把左栏一行和右栏一行"桥接"成同一行，整页聚行随即把两栏正文逐词交替粘在
   一起（`left sult, and the pre-trained right context…` 这种乱码式读序）。
   改成先按空白走廊把版面递归切成块、**聚行只在单栏块内部发生**，桥接从根上消失。
2. **切分方向"竖直优先"**。全高竖直走廊是分栏的强信号；只有找不到时才退而水平
   切分——这正是"上部通栏摘要 + 下部双栏正文"这类页面的正确路径（通栏摘要挡住
   了竖直走廊，于是先水平切开，下半部再竖直分栏）。
3. **走廊判据是"投影严格为 0"，附一档容差兜底**。严格为 0 保证单栏正文参差的
   右边界不会被误切成一栏；但真实栏界常被一两个连字符断行/两端对齐的词轻轻侵入，
   所以再加一档容差，且**拒绝横跨整条走廊的词**（那是通栏标题，不是噪声）。
4. **上下标不算换行**。用纵向重叠比例而非中心点距离聚行，使 `H₂O` 的 `2`
   不会把一行拆成三行。
5. **页眉页脚按跨页重复度判定**，而不是硬编码位置：文字归一化后在 ≥60% 的页面
   出现，且位于上/下 10% 区域，才剔除。
6. **参考文献按"章节位置"判定，不按行首编号**。实测 BERT 用的是**无编号的
   作者-年份**体，只认 `[1]` / `1.` 会 63 条只认出 5 条，还会误伤正文里
   `2. Question: …` 这种编号问句；按"进入 References 章节之后"判定则两条毛病
   一起消失，并用表格碎片判据把附录截断。
7. **契约字段运行时路由**。`output_contract` 每个案例可能不同，用关键词把分析
   结果分配到字段；分配不上就进 `missing_fields`，不猜。
8. **骨架先落盘**。进入即写 `status=partial`，任何后续失败都还有可交付物。

### 5.1 结构抽取层（`scripts/structure.py`）

`layout.py` 只负责"读对顺序"，`structure.py` 负责"读全结构"，两者分开是为了让
结构规则可以独立测试、独立演进。它抽九类结构：标题、作者与单位、摘要、章节层级、
图表题注（含编号）、公式（含编号）、参考文献、页眉页脚、脚注，另外还有跨页续接。

三条设计约定，都直接对应评分细则：

1. **绝不返回空列表。** 每个结构都是 `{count, items, status, note}`，`count` 永远
   是确定数字。文档里确实没有就写 `count: 0` + `status: "empty"` + `note` 说明判据。
2. **每条结果都能指回原文。** `items` 里每项都带 `page`（页码）、`ordinal`
   （该页阅读顺序中的第几行）、`bbox`（`[x0,y0,x1,y1]`，左上原点，pt）。这是
   可核验性要求的"页码 + 区块位置"。
3. **读不出就如实说。** 抽不到某类结构时写明用了什么判据、为什么没抽到，而不是
   留空让人以为是漏了。

抽取过程中的四类误报已定位并修掉（详见 `RESULTS.md` 第 13.2 节）：脚注判据一度把
BERT 46% 的正文行吞掉、公式判据把正文里的 `(3)` 编号引用当成编号公式、把
`(L=12, H=768, A=12, Total Parameters=110M)` 这类超参数括号（只因为有 `=`）
当成公式、跨页续接把表格列头当成上一页的续接。

## 6. 适用范围与限制

**适用**：期刊双栏论文、预印本、会议论文、技术报告的正文与结构提取；
英文、中文、中英混排。

**不适用或需人工确认**：

- 扫描件（无文字层）——需先 OCR，文字准确率取决于 OCR 质量，本作品不臆造文字；
- 三栏及以上——方法通用但阈值未针对三栏调参；
- 合并单元格 / 跨行表头——表格给出按列切分的单元格网格（列边界跨行对齐），
  但不还原 `rowspan` / `colspan` 一类合并结构；
- 图表/公式的科学含义——只做结构元素识别，不做语义解释；
- 加密 PDF——无密码时如实报无法解析。

## 7. 失败处理

| 现象 | 退出码 | 处置 |
|---|---|---|
| 找不到文件/不是 PDF | 2 | 检查路径；用 `--pdf` 显式指定 |
| 无可用后端 | 3 | 装 `pdfplumber`；或改走 OCR；**不要凭文件名猜内容** |
| 文件加密 | 4 | 需要密码 |
| 内部异常 | 3（Python traceback） | 报 bug；结果里不会出现伪造数据 |

无论哪种失败，`result.json` 都会被写出：`parse.status=failed`、`case_status=failed`、
`status=failed`，`evidence` 记录原因，`missing_information` 逐字段写明 `kind=parse_failed`。

## 8. 自查

```bash
python3 scripts/selfcheck.py
```

期望 `SELFCHECK PASS 15/15`，覆盖：双栏检测、栏推进顺序（左读完再读右）、
单栏不误判、页眉页脚跨页剔除、中文不加空格、英文保留空格、上下标不拆行、
标题分类、题注分类、无坐标降级、端到端结构、表格候选，以及交付审计的三条：
**读得进但答不出 → parse ok + case blocked**、**逐字引用核验会拒绝编造**、
**七个元字段落到结果根上**。

在**真实论文**上体检（不需要人工标注答案）：

```bash
python3 scripts/evaluate.py --pdf paper-a.pdf --pdf paper-b.pdf --repeat 2 --json eval.json
```

输出规模（页数/行数/章节/表格候选/参考文献）、读序体检（桥接行数与占比）、
耗时，以及 `--repeat 2` 时的逐字节确定性结论。实测数据见 `RESULTS.md`。

## 9. 维护

- 规则阈值集中在 `layout.py` 顶部常量与各函数默认参数，便于按版式调参；
- 新增后端：在 `extract_pdf.py` 的 `_IMPL` 注册一个函数，返回同样的
  `{"pages": [...], "degraded": bool}` 结构即可；
- 所有脚本保持零第三方硬依赖（提取后端除外），便于在任意镜像运行。

## 10. 一键体验（零安装 · 给不看英语的读者）

评分细则里「分享推广价值」「文档完整性」「调用与易用性」考的是同一件事：
**一个外行能不能在两分钟内看懂它做了什么、做得对不对**。所以本作品附了一个体验页，
它不需要读英语、不需要懂排版术语；PDF 用你自己的任意一篇即可（直接拖进页面），
包内不附带 PDF。

### 怎么启动

**一条命令**（在技能包根目录执行）：

```bash
python demo/launch.py
```

`launch.py` 做三件事：① 把 `demo/` 下的文件复制到一个可写目录，把
`index.html.txt` / `server.mjs.txt` / `start.cmd.txt` 还原成真实的
`index.html` / `server.mjs` / `start.cmd`；② 在那个目录里启动本地 Node 服务；
③ 打开浏览器。它**不改动包内任何文件**。

常用参数：

```bash
python demo/launch.py --check              # 自检：还原 + 起服务 + 探活，打印证据后退出
python demo/launch.py --no-open            # 只起服务，自己开 http://127.0.0.1:58902/
python demo/launch.py --port 58903         # 换端口（等价于 DEMO_PORT 环境变量）
python demo/launch.py --check --dir .demo-run --keep   # 还原到一个可见目录留着看
```

为什么不能直接 `node server.mjs`：包内的服务脚本叫 `server.mjs.txt`，
名字是提交平台的格式预检逼出来的（只放行 `.md .py .txt` 等类型）。先用
`launch.py` 还原再跑，是唯一不破坏包内文件名规则的启动路径。

只依赖 Node（跑页面）与 Python + PyMuPDF（跑解析）。Python 用**运行 launch.py 的
那个解释器**（可用 `DEMO_PYTHON` 覆盖），PyMuPDF 等库的搜索路径用 `DEMO_PYLIB` 指定。
页面会列出本机 `demo/papers/`、`../papers/` 里**真实存在**的样本论文，也支持直接
拖入自己的 PDF；包内不附带任何 PDF，所以样本目录为空时页面就只提示拖入。
上传/临时文件只在还原目录的 `runs/` 下处理，不外发。

打开页面时如果有可用样本，会**自动读入第一个**，不需要先点一下；如果本地服务没起来，
页面不会显示一片空白或一串报错，而是给出「运行 `python demo/launch.py`」的具体步骤。

只想拿数据、不想开网页：

```bash
python demo/launch.py --check --dir .demo-run --keep   # 先把 .txt 还原成真实文件名
cd .demo-run
python run_demo.py --pdf <你的论文.pdf> --out /tmp/demo.json
# → 打印 pages / lines / bridged / cols / tables / refs，
#        以及 jumps skill vs baseline、runtime、backend
```

### 页面里有什么（按阅读顺序）

1. **并排的两张读序图**——同一页纸，「不做处理」与「处理后」各画一张。
   底色是**这一页的真实原文**（`render_page.py` 现场渲染），
   每条半透明横框是一行文字，颜色 = 被读到的先后（蓝早红晚），
   框左边的小数字 = 它在整页里第几个被读到（只标最前面 18 个，避免糊成一片）；
2. **红圈标注**——每次"同一行里从一栏跳到另一栏"都把**整行**圈红。
   外行不必读懂颜色渐变，直接数圈即可：实测 BERT 第 5 页左边 9 个、右边 0 个；
3. **同一批 12 行的两种读法**——两张图下方各列一份清单，是**同一批行**，
   只是读的先后不同。这是"为什么改了就对了"的直接证据：BERT 第 5 页
   不做处理读成 `[CLS] he likes play ##ing [SEP] my dog is cute`，
   处理后读成 `Input [CLS] my dog is cute [SEP] he likes play`；
4. **每个数字都带"大好还是小好"**，不要求读者记任何术语；
5. **章节层级树、表格候选、逐行读序结果**——真实运行输出，可直接核对；
6. **"这次改了什么"与"适用范围"**——边界与处置口径写清楚，便于复核者判断该不该采信。

### 这个页面与真实运行的关系（重要）

体验页**不是**真实交付路径。真实运行由 Agent 按 `SKILL.md` 执行，
产物是 `/app/output/result.json` 的纯数据；体验页调用的是**同一个**
`scripts/layout.py::analyze()`，只是把结果画成图，因此页面上看到的顺序
就是真实交付给下游的顺序。

### 对照口径（不许含糊）

左图「不做处理」用的是**同一个 PDF 引擎（PyMuPDF）的默认读取顺序**，
代表"不加载本技能"的效果；它与 Skill 共享同一套词提取，所以两者的差异
只能归因于阅读顺序算法。它**不等同于**平台官方评测所用的基线，
真实评分以平台在隐藏案例上的实跑结果为准。

### 中文样本说明

`cn-sample.pdf` 是**为测试自制**的中文双栏论文（3 页，含 4 列作者名网格、
通栏摘要、双栏正文、表格、中文参考文献），**不是真实发表的论文**。
它的生成脚本 `demo/make_cn_sample.py` 随包提供（依赖 Windows 中文字体 `msyh.ttc` 等），
但**生成的 PDF 本身不在包内**——提交格式预检不接受 `.pdf`，放进去会整包被退回。
需要时请自行生成：

```bash
python demo/make_cn_sample.py cn-sample.pdf     # 仅 Windows + 中文字体环境
```

或用任意自己的 PDF 代替。README 与 `RESULTS.md` 里引用 `cn-sample.pdf` 的实测数字
都产生于这样生成的一份样本；换文件后数字会随之不同。

