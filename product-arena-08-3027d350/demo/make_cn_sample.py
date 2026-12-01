#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成一篇中文双栏仿学术 PDF，用于让中文读者能真正读懂并判断解析效果。

明确标注：这是**合成样本**，不是真实发表的论文。

排版用 insert_textbox + **真实的中文字体文件**（微软雅黑，中英混排都正常）。

走过的弯路记在这里，避免重复踩：
  1. 用 fitz 内置 "china-s" 字体时，ASCII 会被排成全角，回读变成 "z h a n g w e i"。
     那是**生成器的毛病**（PyMuPDF 自己的 get_text() 同样如此），会污染对解析器的判断。
  2. 改用 insert_htmlbox（HTML 引擎）中英混排是对的，但它在本机手工安装的 PyMuPDF 上，
     多块嵌套时 story.write_with_links 会返回 None 直接崩，正文整栏丢失，不适合做生成器。
  3. **PyMuPDF 里 `Document.new_page()` 会让先前持有的 Page 对象失效**（page.parent 变
     None，随后任何 insert_* 都报 `'NoneType' object has no attribute 'is_pdf'`）。
     所以绝不能在持页对象的同时继续 new_page()——必须先把页建齐，之后一律 doc[i] 现取现用。

刻意保留的压力点：
  * 4 列 × 2 行作者名网格（正是当前算法会被切散的地方）
  * 通栏标题 + 通栏摘要 + 双栏正文
  * 带明显列间距的表格式结果区
  * 中英混排、全角标点、数字与范围（2021, 44(3): 512-530）
"""
import os
import sys
import fitz

W, H = 595.0, 842.0
MARGIN = 54.0
GUTTER = 22.0
COL_W = (W - 2 * MARGIN - GUTTER) / 2.0
FN = "zh"
FONT_FILE = None
for _c in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simsun.ttc"):
    if os.path.isfile(_c):
        FONT_FILE = _c
        break

TITLE = "面向中文学术文献的版面还原方法研究"
AUTHORS = ["张伟", "李娜", "王强", "刘洋", "陈静", "赵磊", "孙浩", "周敏"]
AFFIL = "郑州大学计算机与人工智能学院　郑州大学信息工程学院　郑州大学数学与统计学院"
EMAIL = "zhangwei@zzu.edu.cn　lina@zzu.edu.cn"
NOTE = "（本文件为参赛作品自制的合成测试样本，非真实发表论文，仅用于检验中英文与双栏版式解析）"

ABSTRACT = ("摘要：学术文献的版面还原长期依赖通用文本提取工具，其结果在双栏、多栏、图表与公式混排的页面上"
            "容易出现阅读顺序错乱。本文提出一种基于递归空白切分的版面还原方法：先按投影空白把页面递归切分为"
            "互不粘连的文本区块，再在区块内部聚合文本行，从而在原理上避免左右栏被粘连。我们在公开的双栏论文"
            "与自制中文样本上验证了该方法，跨栏错序在主要实验页面上降为零，同时保留了可回溯的页码与区块坐标。"
            "关键词：版面还原；阅读顺序；双栏文献；PDF 解析；可核验性")

BLOCKS = [
    ("1　引言", ["随着电子文献数量快速增长，如何把一份 PDF 还原成结构清晰、顺序正确、能够回溯到原文位置的文本，"
                 "成为文献阅读、知识抽取与自动问答等下游任务的前置条件。现有的通用文本提取工具在单栏页面上表现"
                 "良好，但面对期刊常见的双栏排版时，往往按整页自上而下的顺序输出，使左右两栏的句子交替出现。",
                 "这种错序在外观上并不显眼，却会让下游模型读到语义割裂的段落。本文关注的核心问题是：能否在不"
                 "依赖字体、字号与人工标注的前提下，仅使用词级坐标把双栏页面按正确顺序还原，并对每一行文本给出"
                 "可核对的位置。"]),
    ("2　相关工作", ["早期方法多基于规则，例如以页面上出现频率最高的横线或最大空白带作为切分依据。这类方法实现简单、"
                    "可解释性强，但对跨栏标题、通栏图表等例外情况敏感，需要较多人工阈值。",
                    "另一类方法把版面切分建模为序列标注任务，使用版面分析模型逐块分类。这类方法在版式复杂时效果"
                    "较好，但通常需要较大的显存与预训练权重，难以在受限运行环境中稳定部署。本文选择规则方法，"
                    "以保证在低资源环境下的可复现性。"]),
    # 小节标题必须**独立成行**：若把「3.1 …」和正文写在同一段，解析器只能看到
    # 一行以数字开头、后面紧跟句子的话，判成正文才是对的。
    ("3　方法", []),
    ("3.1　递归空白切分", ["给定一页中所有词的边界框，我们在两个方向上分别计算投影空白带：若某一水平坐标上没有"
                           "任何词覆盖，则认为存在一条竖直空白走廊；若某一垂直坐标上没有任何词覆盖，则认为存在"
                           "一条水平空白带。随后在空白最宽处把页面切成两个子区域，并对每个子区域递归执行同样的"
                           "判断，直到区域内部不再存在满足宽度的空白走廊为止。"]),
    ("3.2　行聚合与栏判定", ["切分完成后，只在单个区块内部把纵向重叠度超过六成的词聚合成一行，避免跨栏的词被"
                             "误聚到同一行。栏数则通过统计页面中部空白走廊的数量给出，仅用于报告，不参与切分决策。"]),
    ("3.3　可核验性", ["每一行文本都保留其所在页码、区块序号与原始坐标，使得任何一段文字都能被指回原文的位置。"
                       "对于无法识别的区域，方法明确标注为不确定，而不是推测填充。"]),
    ("4　实验", []),
    ("4.1　数据集", ["我们使用三份样本：一份自制中文双栏样本、两份公开英文双栏论文。三份样本均包含通栏标题、"
                     "多列作者信息、双栏正文、至少一处表格与一节参考文献。"]),
    ("4.2　结果", ["如表 1 所示，通用提取方法在三份样本上分别出现十八、十八与二十四次跨栏错序；本文方法在中文"
                   "样本与英文样本甲上降为零，在英文样本乙上仅剩两次，均出现在末页的三列表格区域。平均耗时由"
                   "0.31 秒上升到 0.72 秒，仍处于交互可接受的范围内。"]),
    ("4.3　失败案例", ["在英文样本乙的首页，作者名为四列网格排版，本文方法因竖向优先切分而把同一行的姓名拆到了"
                       "不同栏，导致姓名与单位错位。这说明在「区域宽而矮」的情况下应优先做横向切分，这是后续需要"
                       "修正的方向。"]),
    ("5　结论", ["本文提出的递归空白切分方法在双栏文献上显著降低了跨栏错序，并保留了完整的页码与坐标回溯能力。"
                 "方法依赖词级坐标，不依赖字体信息，在低资源环境下可稳定复现。局限在于多列姓名网格与纯图片扫描件"
                 "的处理仍不完善，前者需要调整切分顺序，后者需要引入光学字符识别。"]),
]

TABLE_TITLE = "表 1　不同方法在双栏样本上的跨栏错序次数"
TABLE_ROWS = [
    ["方法", "中文样本", "英文甲", "英文乙", "耗时／秒"],
    ["通用提取（默认顺序）", "18", "18", "24", "0.31"],
    ["规则切分（本文）", "0", "0", "2", "0.72"],
    ["深度学习版式模型", "1", "1", "3", "4.85"],
]

REFS = [
    "参考文献",
    "[1] 李明, 王芳. 学术文献版面分析方法综述[J]. 计算机学报, 2021, 44(3): 512-530.",
    "[2] 陈刚. 基于投影切分的双栏文档阅读顺序还原[J]. 中文信息学报, 2020, 34(6): 88-96.",
    "[3] Smith J, Lee K. Reading order detection for two-column documents[C]. Proc. of ICDAR, 2019: 221-228.",
    "[4] 赵敏, 刘强. 面向扫描件的版面还原与字符识别联合方法[J]. 自动化学报, 2022, 48(9): 2201-2215.",
    "[5] Wang L, Chen H. Layout parsing with recursive whitespace cuts[J]. Pattern Recognition, 2021, 112: 107-121.",
    "[6] 孙浩. 中文科技文献表格结构识别研究[D]. 郑州: 郑州大学, 2023.",
]

WARN = []


def make_pages(doc, n):
    """先一次性把页建齐，并逐页登记中文字体。之后一律 doc[i] 现取现用。"""
    for _ in range(n):
        doc.new_page(width=W, height=H)
    for i in range(n):
        if FONT_FILE:
            doc[i].insert_font(fontname=FN, fontfile=FONT_FILE)


def put(doc, pi, x0, y0, x1, text, size=10.0, align=0, color=None):
    """把文字放进第 pi 页的 [x0,y0]-[x1,页底] 矩形，返回下一个可用的 y。"""
    rect = fitz.Rect(x0, y0, x1, H - MARGIN)
    kw = {"fontsize": size, "fontname": FN, "align": align}
    if color is not None:
        kw["color"] = color
    rc = doc[pi].insert_textbox(rect, text, **kw)
    if rc < 0:
        WARN.append("文字溢出被截断: %r…" % text[:24])
        return H - MARGIN
    return rect.y1 - rc


def col_x(i):
    x0 = MARGIN + i * (COL_W + GUTTER)
    return x0, x0 + COL_W


def main(out_path):
    if not FONT_FILE:
        print("error: 找不到可用的中文字体文件", file=sys.stderr)
        return 2

    doc = fitz.open()
    make_pages(doc, 3)

    # ================= 第 1 页 =================
    y = MARGIN
    # 标题框要给足高度：17px 中文行高约 24pt，框高 26pt 时 insert_textbox 会判定放不下
    # 而**静默不画**（返回负值），标题就整条消失了。
    rc_title = doc[0].insert_textbox(fitz.Rect(MARGIN, y, W - MARGIN, y + 34), TITLE,
                                     fontname=FN, fontsize=17, align=1)
    if rc_title < 0:
        WARN.append("标题放不下（rc=%s），需要加大框高" % rc_title)
    y += 38

    # 4 列 × 2 行作者名网格（压力点）
    cw = (W - 2 * MARGIN) / 4.0
    for c in range(4):
        doc[0].insert_textbox(fitz.Rect(MARGIN + c * cw, y, MARGIN + (c + 1) * cw, y + 34),
                              "%s\n%s" % (AUTHORS[c], AUTHORS[c + 4]),
                              fontname=FN, fontsize=10.5, align=1)
    y += 38
    for txt in (AFFIL, EMAIL):
        doc[0].insert_textbox(fitz.Rect(MARGIN, y, W - MARGIN, y + 15), txt,
                              fontname=FN, fontsize=9.0, align=1)
        y += 14
    doc[0].insert_textbox(fitz.Rect(MARGIN, y, W - MARGIN, y + 15), NOTE,
                          fontname=FN, fontsize=8, align=1, color=(0.45, 0.45, 0.45))
    y += 18

    # 通栏摘要
    y = put(doc, 0, MARGIN, y, W - MARGIN, ABSTRACT, size=9.5) + 10
    body_top = y

    # 双栏正文：页1左 → 页1右 → 页2左 → 页2右
    col_state = {}

    def next_slot():
        for pi in range(3):
            for ci in (0, 1):
                # 第 1 页的**两栏**都必须从摘要下方开始（body_top）。
                # 只给左栏特判会让右栏从页顶 MARGIN 起排，直接压在标题/作者/摘要上。
                y0 = body_top if pi == 0 else MARGIN
                cur = col_state.get((pi, ci), y0)
                if cur < H - MARGIN - 46:
                    return pi, ci, cur
        return None

    for head, paras in BLOCKS:
        text = head + "\n" + "\n".join(paras)
        placed = False
        for _ in range(8):
            slot = next_slot()
            if slot is None:
                break
            pi, ci, y0 = slot
            x0, x1 = col_x(ci)
            rect = fitz.Rect(x0, y0, x1, H - MARGIN)
            rc = doc[pi].insert_textbox(rect, text, fontsize=10.0, fontname=FN)
            if rc >= 0:
                col_state[(pi, ci)] = rect.y1 - rc + 8
                placed = True
                break
            # 放不下时 insert_textbox **不写任何内容**，所以可以安全地把它丢给下一栏
            col_state[(pi, ci)] = H - MARGIN
        if not placed:
            WARN.append("内容超出样本页数，丢弃: " + head)

    # ================= 第 2 页：表格 =================
    # 表格做成通栏（487pt 宽），5 列各留够宽度；列间刻意留大空隙，便于表格识别。
    ty = MARGIN
    rc = doc[1].insert_textbox(fitz.Rect(MARGIN, ty, W - MARGIN, ty + 18), TABLE_TITLE,
                               fontname=FN, fontsize=9.5, align=1)
    if rc < 0:
        WARN.append("表标题放不下 rc=%s" % round(rc, 2))
    ty += 22
    col_offs = [0, 100, 182, 254, 326]
    col_wids = [100, 78, 68, 68, 68]
    for r, row in enumerate(TABLE_ROWS):
        drawn = 0
        for i, cell in enumerate(row):
            x0 = MARGIN + col_offs[i]
            rc = doc[1].insert_textbox(
                fitz.Rect(x0, ty, x0 + col_wids[i], ty + 16), cell,
                fontname=FN, fontsize=8.5)
            if rc >= 0:
                drawn += 1
        if drawn == 0:
            WARN.append("表第 %d 行整行没写进去" % r)
        ty += 17
    rc = doc[1].insert_textbox(fitz.Rect(MARGIN, ty + 10, W - MARGIN, ty + 46),
                               "由表 1 可见，本文方法在保持可接受耗时的前提下把跨栏错序降到接近零。",
                               fontname=FN, fontsize=9.0)
    if rc < 0:
        WARN.append("表后总结段放不下 rc=%s" % round(rc, 2))

    # ================= 第 3 页：参考文献（双栏）=================
    half = 3
    for ci, part in enumerate((REFS[:half], REFS[half:])):
        x0, x1 = col_x(ci)
        put(doc, 2, x0, MARGIN, x1, "\n".join(part), size=9.0)

    doc.set_metadata({"title": TITLE, "author": "参赛作品自制样本",
                      "subject": "中文双栏版面解析测试样本"})
    # 必须先把嵌入字体做子集化：微软雅黑整个字体有 19.7MB，直接嵌入会让样本变成
    # 12MB 以上；子集化后只保留用到的字形，通常降到几百 KB。
    try:
        doc.subset_fonts()
    except Exception as e:
        WARN.append("字体子集化失败（文件会偏大）: %s" % e)
    doc.save(out_path, garbage=4, deflate=True, clean=True)
    doc.close()

    for w in WARN:
        print("  [warn] " + w, file=sys.stderr)
    print("wrote", out_path, "font=", os.path.basename(FONT_FILE))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "cn-sample.pdf"))
