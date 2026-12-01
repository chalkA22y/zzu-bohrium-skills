#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版面逻辑层：纯函数、零第三方依赖、可在任意环境运行与单测。

输入是 extract_pdf.py 归一化后的 document dict：
    {
      "source": "in.pdf",
      "backend": "pdfplumber",
      "degraded": false,          # True 表示只有纯文本、没有坐标
      "pages": [
        {"page": 1, "width": 612.0, "height": 792.0,
         "words": [{"text": "Hello", "x0": 72, "y0": 690, "x1": 101, "y1": 702}, ...],
         "text": "..."}           # degraded 时才用
      ]
    }

输出是带阅读顺序、页眉页脚剔除、章节切分的结构。

坐标系：沿用 PDF 原生的左下原点（y 越大越靠上）。本模块内部统一用
"从页面顶部往下的距离" top = height - y1，避免上下颠倒的经典错误。
"""
from __future__ import annotations

import re
from collections import Counter

# 栏间空隙的相对阈值。实测依据：BERT 16 页 8620 个词间隙里 87.5% < 10pt
# （普通词距），真实栏间距约 17pt。取 1.5% 页宽（A4 约 8.9pt）既能抓住栏间
# 隙，又不至于把宽词距当成分栏；早先用 3%（约 17.9pt）恰好越过真实栏间距，
# 导致多数双栏页被判成单栏。
min_gap_ratio_default = 0.015

# ---------------------------------------------------------------- 基础聚类

def _median(values):
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def word_top(word: dict, page_height: float) -> float:
    """把 PDF 的 y1（顶部坐标）换成"距页面顶端距离"。"""
    return page_height - float(word.get("y1", 0.0))


def group_lines(words: list, page_height: float, tol: float = 2.0) -> list:
    """按纵向重叠把词聚成行。返回每行 {top, bottom, words}。

    用重叠比例而不是"中心点距离"来判断同一行，这样上下标
    （如 H₂O 的 2）不会把一行拆成两行。
    """
    if not words:
        return []
    items = []
    for w in words:
        top = word_top(w, page_height)
        bottom = page_height - float(w.get("y0", 0.0))
        items.append((top, bottom, w))
    items.sort(key=lambda t: (t[0], float(t[2].get("x0", 0.0))))

    lines = []
    for top, bottom, w in items:
        placed = False
        for line in lines:
            # 与当前行有足够的纵向重叠即视为同一行
            overlap = min(line["bottom"], bottom) - max(line["top"], top)
            height = min(line["bottom"] - line["top"], bottom - top) or 1.0
            if overlap > 0.6 * height:
                line["words"].append(w)
                line["top"] = min(line["top"], top)
                line["bottom"] = max(line["bottom"], bottom)
                placed = True
                break
        if not placed:
            lines.append({"top": top, "bottom": bottom, "words": [w]})

    for line in lines:
        line["words"].sort(key=lambda w: float(w.get("x0", 0.0)))
        line["text"] = _join_words(line["words"])
    lines.sort(key=lambda l: (l["top"], float(l["words"][0].get("x0", 0.0))))
    return lines


def _join_words(words: list) -> str:
    """拼接一行内的词：中文之间不加空格，西文之间按实际字距决定是否加空格。"""
    out = []
    for i, w in enumerate(words):
        t = str(w.get("text", ""))
        if not t:
            continue
        if out and _needs_space(words[i - 1], w):
            out.append(" ")
        out.append(t)
    return "".join(out).strip()


_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef]")

# 东亚宽字符（汉字/假名/谚文/全角标点）在排版里占两个西文字符宽，判断"这行够不够长"
# 必须按显示宽度算，否则中文文献条目会被系统性漏判。
_WIDE = re.compile(r"[\u1100-\u115f\u2e80-\ua4cf\ua960-\ua97f\uac00-\ud7a3"
                   r"\uf900-\ufaff\ufe10-\ufe19\ufe30-\ufe6f\uff00-\uff60\uffe0-\uffe6]")


def _display_width(text: str) -> int:
    """按"占几个西文字符宽"估算文本宽度。"""
    return sum(2 if _WIDE.match(ch) else 1 for ch in text)


def _as_word(w):
    """允许传入词字典或裸字符串。"""
    if isinstance(w, dict):
        return str(w.get("text", "")), w.get("x0"), w.get("x1")
    return str(w), None, None


def _char_width(w) -> float:
    """词内单个字符的平均宽度（用于判断字距是否属于"词内"）。"""
    t, x0, x1 = _as_word(w)
    if not t or x0 is None or x1 is None:
        return 0.0
    try:
        return max(0.0, (float(x1) - float(x0)) / len(t))
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def _needs_space(prev, cur) -> bool:
    """是否需要在这两个相邻词项之间插入空格。

    仅靠"是不是西文"判断是不够的：中文 PDF 常用 CJK 字体排西文，此时
    ASCII 字符会以全角步进逐个成项，若一律加空格就会把 `zhangwei` 拆成
    `z h a n g w e i`、把 `2021` 拆成 `2 0 2 1`。这里改用**字距相对字宽**
    来判断：间距远小于字符宽度即为词内字符，不加空格。
    """
    pt, _px0, _px1 = _as_word(prev)
    ct, _cx0, _cx1 = _as_word(cur)
    if not pt or not ct:
        return False
    if _CJK.search(pt[-1]) or _CJK.search(ct[0]):
        return False
    if pt[-1] in "([{/-":
        return False
    if ct[0] in ")]},.;:!?%":
        return False
    cw = min(_char_width(prev), _char_width(cur))
    if cw <= 0:
        return True
    try:
        gap = float(_cx0) - float(_px1)
    except (TypeError, ValueError):
        return True
    if gap < 0.25 * cw:
        return False
    return True


# ------------------------------------------------------------ 分栏与阅读顺序

def _row_clusters(words: list) -> list:
    """按纵向重叠把词聚成"行组"，不依赖页面高度。返回 [{y0,y1,words}]。"""
    items = sorted(words, key=lambda w: -float(w.get("y1", 0.0)))
    rows = []
    for w in items:
        y0 = float(w.get("y0", 0.0))
        y1 = float(w.get("y1", 0.0))
        placed = False
        for r in rows:
            overlap = min(r["y1"], y1) - max(r["y0"], y0)
            h = min(r["y1"] - r["y0"], y1 - y0) or 1.0
            if overlap > 0.5 * h:
                r["words"].append(w)
                r["y0"] = min(r["y0"], y0)
                r["y1"] = max(r["y1"], y1)
                placed = True
                break
        if not placed:
            rows.append({"y0": y0, "y1": y1, "words": [w]})
    return rows


def detect_columns(words: list, page_width: float, min_gap_ratio: float = 0.015) -> list:
    """检测分栏：找"整页反复出现的竖直空白走廊"。

    为什么不用整页覆盖直方图：跨栏标题会把栏间空白填满，直方图法直接失效。

    为什么不用"行内空隙中心聚类"：段末短行会让空隙中心散成好几簇
    （实测 BERT 一页能散出 4 簇，且真实栏界只拿到 9~10 票），投票被稀释。

    本方法：把内容区横向切成 2pt 的格子，逐格统计"有多少行在这里是空白"。
    真正的栏界在每一行正文里都是空白、位置固定，所以计数最高；随机出现的
    宽词距位置不固定，计数低。跨栏标题所在的行不贡献计数，但它只占页面一
    小部分，压不垮正文区域那条高计数走廊。

    实测依据（BERT 16 页，8620 个词间隙）：87.5% 的间隙 < 10pt（普通词距），
    真实栏间距约 17pt —— 所以 min_gap 必须低于 17，早先的 3%（=17.9）恰好
    越界，导致多数双栏页被误判成单栏。

    返回 [(x_start, x_end), ...]，从左到右。单栏返回 [(0, width)]。
    """
    if not words or page_width <= 0:
        return [(0.0, float(page_width or 0.0))]

    rows = _row_clusters(words)
    if len(rows) < 4:
        return [(0.0, float(page_width))]

    xs0 = min(float(w.get("x0", 0.0)) for w in words)
    xs1 = max(float(w.get("x1", 0.0)) for w in words)
    if xs1 - xs0 < page_width * 0.30:
        return [(0.0, float(page_width))]

    step = 2.0
    n = int((xs1 - xs0) / step) + 1
    support = max(3, int(len(rows) * 0.28))

    # 逐格统计空白行数
    free = []
    for i in range(n):
        x = xs0 + i * step
        c = 0
        for r in rows:
            for w in r["words"]:
                if float(w.get("x0", 0.0)) <= x <= float(w.get("x1", 0.0)):
                    break
            else:
                c += 1
        free.append(c)

    # 走廊要多宽才算栏界？用本文档自己的词距分布定：普通词距的中位数
    # ×2.5。真实论文词距约 3.6pt → 门槛约 9pt，17pt 的栏间距稳稳通过、
    # 3.6pt 的词距被排除；行距稀疏的合成夹具词距 20pt → 门槛 50pt，
    # 130pt 的真栏间通过、20pt 的假走廊被排除。这样同一套参数能同时适配
    # 密排正文和稀疏夹具，不必为夹具写特例。
    all_gaps = []
    for r in rows:
        ws = sorted(r["words"], key=lambda w: float(w.get("x0", 0.0)))
        for a, b in zip(ws, ws[1:]):
            g = float(b.get("x0", 0.0)) - float(a.get("x1", 0.0))
            if g > 0:
                all_gaps.append(g)
    median_gap = _median(all_gaps)
    min_band = max(7.0, min(median_gap * 2.5, page_width * 0.08))

    # 连续的高计数格子合成一条走廊
    bands = []
    i = 0
    while i < n:
        if free[i] >= support:
            j = i
            while j + 1 < n and free[j + 1] >= support:
                j += 1
            width = (j - i) * step
            if width >= min_band:
                bands.append({"c": xs0 + (i + j) / 2.0 * step,
                              "w": width,
                              "n": max(free[i:j + 1])})
            i = j + 1
        else:
            i += 1

    if not bands:
        return [(0.0, float(page_width))]

    # 只保留"票数接近最强走廊"的那些：真栏界整页重复，随机宽词距不重复
    best = max(b["n"] for b in bands)
    keep = max(3, int(best * 0.55))

    # 页边距不是栏界：离左右内容边界太近的走廊丢掉
    margin = page_width * 0.05
    boundaries = sorted(b["c"] for b in bands
                        if b["n"] >= keep and xs0 + margin < b["c"] < xs1 - margin)
    if not boundaries:
        return [(0.0, float(page_width))]

    # 靠得太近的走廊合并（三栏时每栏宽约页宽 30%，10% 合并是安全的）
    merged = []
    for b in boundaries:
        if merged and b - merged[-1] < page_width * 0.10:
            merged[-1] = (merged[-1] + b) / 2.0
        else:
            merged.append(b)

    # 拆出来的"栏"必须真的有内容，否则就是页边空白。真实论文的正文栏宽
    # 至少是页宽的 30%（双栏）到 23%（四栏），而含大表格的页面右侧会留下
    # 40~166pt 的空走廊（实测 BERT 第 5/9/12/15 页均如此），按 8% 收口会把它
    # 误认成第三栏。取 15% 能排掉这些假栏，同时对四栏版面仍然安全。
    edges = [xs0] + merged + [xs1]
    columns = []
    for a, b in zip(edges, edges[1:]):
        if b - a >= page_width * 0.15:
            columns.append((a, b))
    if len(columns) < 2:
        return [(0.0, float(page_width))]
    return columns


def _column_of(word: dict, columns: list) -> int:
    """按词的水平中心落点判定它属于哪一栏。"""
    x0 = float(word.get("x0", 0.0))
    x1 = float(word.get("x1", 0.0))
    cx = (x0 + x1) / 2.0
    for i, (a, b) in enumerate(columns):
        if a <= cx < b:
            return i
    return len(columns) - 1 if cx >= columns[-1][0] else 0


def _is_spanning(word: dict, columns: list, ratio: float = 0.6) -> bool:
    """判断一个词是否横跨栏间空白（跨栏标题、跨栏图注等）。"""
    if len(columns) < 2:
        return False
    x0 = float(word.get("x0", 0.0))
    x1 = float(word.get("x1", 0.0))
    for i in range(len(columns) - 1):
        gap_a, gap_b = columns[i][1], columns[i + 1][0]
        if x0 < gap_a and x1 > gap_b:
            return True
    return False


def _row_crosses(row: dict, boundaries: list, min_gap: float) -> bool:
    """这一行是否"整行跨栏"（通栏标题、跨栏图注、通栏摘要）。

    判据必须成对出现，缺一不可：
      ① 行的横向范围越过栏界（x0 < b < x1）；
      ② 该行在栏界处**没有**栏间大空隙。

    只看 ① 会把双栏正文行也当成跨栏——它的左右两半正好分别落在两栏里；
    只看 ② 会把段落末的短行当成跨栏。

    这里必须按"行"判断而不是按"词"判断：通栏摘要整行跨过栏界，但摘要里
    没有任何**单个词**横跨栏界（每个词都在某一栏内），按词判断会让通栏
    摘要被从中间劈成两半——这正是真实论文上读序碎成 "and"/"as"/"them"
    的根因，合成夹具抓不到。
    """
    if not boundaries or not row.get("words"):
        return False
    x0 = min(float(w.get("x0", 0.0)) for w in row["words"])
    x1 = max(float(w.get("x1", 0.0)) for w in row["words"])
    ws = sorted(row["words"], key=lambda w: float(w.get("x0", 0.0)))
    for b in boundaries:
        if not (x0 < b < x1):
            continue
        biggest = 0.0
        for a, c in zip(ws, ws[1:]):
            g0 = float(a.get("x1", 0.0))
            g1 = float(c.get("x0", 0.0))
            if g0 <= b <= g1:
                biggest = max(biggest, g1 - g0)
        if biggest < min_gap:
            return True
    return False


def _zero_bands(words: list, axis: str, lo: float, hi: float, step: float = 2.0,
                max_cover: int = 0) -> list:
    """在 [lo,hi] 上找"几乎没有词覆盖"的空隙带，返回 [(中心, 宽度)]。

    只返回**内部**空隙：贴着区域两端的空白是页边距，不是切分线。

    这是 XY-cut 的投影剖面，但故意留了一个 `max_cover` 容差档：
      * max_cover=0 是教科书版——切分线处投影必须严格为 0。单栏正文的参差
        右边界总有一两条长行覆盖到，投影不为 0，因此不会被误切成一栏。
      * max_cover>0 是工程版容差档。真实论文的栏间走廊常常被一两个词轻轻
        侵入（连字符断行、两端对齐的拉伸、上下标的高词框），严格为 0 会把
        整条真栏界否掉，于是退化成水平切分、最终把左右栏的正文逐词交替粘
        在一起。先试严格档、不成立再试容差档，既能保住单栏安全性，又不会
        因为个别词丢掉整条栏界。
    """
    if hi <= lo:
        return []
    n = int((hi - lo) / step) + 1
    cover = [0] * n
    for w in words:
        a = float(w.get(axis + "0", 0.0))
        b = float(w.get(axis + "1", 0.0))
        if b < lo or a > hi:
            continue
        i0 = max(0, min(n - 1, int((a - lo) / step)))
        i1 = max(0, min(n - 1, int((b - lo) / step)))
        for i in range(i0, i1 + 1):
            cover[i] += 1

    bands = []
    i = 0
    while i < n:
        if cover[i] <= max_cover:
            j = i
            while j + 1 < n and cover[j + 1] <= max_cover:
                j += 1
            if i > 0 and j < n - 1:                      # 只取内部空隙
                bands.append((lo + (i + j) / 2.0 * step, (j - i) * step))
            i = j + 1
        else:
            i += 1
    return bands


def _xycut(words: list, page_height: float, out: list, depth: int = 0,
           max_depth: int = 12) -> None:
    """递归 XY-cut：按空白走廊把版面切成块，块的先后就是阅读顺序。

    为什么必须"先切块、后在块内聚行"，而不是"先整页聚行、再分栏"：
    真实双栏论文里左右两栏的基线常常**错开**半行（实测 BERT 第 1 页左栏
    y=339.8~351.8、右栏 y=345.4~358.5，纵向重叠 53%）。此时某个跨栏的词会
    把左栏一条行和右栏一条行"桥接"成同一行，整行聚行随即把左右两栏的正文
    逐词交替粘在一起（表现为 "left sult, and the pre-trained right context…"
    这种乱码式读序）。按块递归后，聚行永远发生在单栏内部，左右栏的基线错开
    再也不会互相污染。

    切分方向策略：**竖直优先**。全高竖直走廊是分栏的强信号（真实栏间距
    17pt，而栏内行与行往往紧贴、水平空隙为 0）；只有找不到有效竖直走廊时才
    退而求水平切分——这正是"上部通栏摘要 + 下部双栏正文"这类页面的正确处理
    路径（通栏摘要挡住了竖直走廊，于是先水平切开，下半部再竖直分栏）。
    """
    if not words or depth > max_depth:
        return
    if len(words) <= 2:
        out.extend(group_lines(words, page_height))
        return

    xs0 = min(float(w.get("x0", 0.0)) for w in words)
    xs1 = max(float(w.get("x1", 0.0)) for w in words)
    ys0 = min(float(w.get("y0", 0.0)) for w in words)
    ys1 = max(float(w.get("y1", 0.0)) for w in words)

    # 竖直走廊的门槛。**不能**从词距分布里推：夹具里每栏只有一个词
    # （"LEFT-0" 直接横跨 60~240），唯一的间隙就是栏间距本身，用"中位词距
    # ×2.5"会算出 225pt 反而把 90pt 的真栏界否掉。改成按区域宽度取 2%
    # （A4 约 12pt，刚好低于实测的 17pt 栏间距），真正防止误切的是上面
    # "投影必须严格为 0"这条硬约束——单栏正文的参差右边界总有一两条长行
    # 覆盖到，投影不为 0，所以不会被误切成一栏。
    min_v = max(7.0, (xs1 - xs0) * 0.02)

    heights = [float(w.get("y1", 0.0)) - float(w.get("y0", 0.0)) for w in words]
    min_h = max(4.0, _median(heights) * 0.45)

    vbands = _zero_bands(words, "x", xs0, xs1)
    vbest = max(vbands, key=lambda t: t[1]) if vbands else None

    def _no_spanning_word(center, width, axis="x"):
        """走廊里不能有"横跨整条走廊"的词——那是通栏标题/图注，不是噪声。

        容差档只该容忍"擦到走廊边缘"的侵入（连字符断行、两端对齐拉伸、
        上下标高词框），绝不能容忍整条横跨。夹具里那个通栏标题本身只有
        一个词，按"允许 1 个词侵入"就会把它放行，于是先切栏再切标题，
        读序变成 LEFT…/标题/RIGHT…；按"是否横跨"判断则直接被否掉。
        """
        lo, hi = center - width / 2.0, center + width / 2.0
        for w in words:
            a = float(w.get(axis + "0", 0.0))
            b = float(w.get(axis + "1", 0.0))
            if a < lo and b > hi:
                return False
        return True

    if not (vbest and vbest[1] >= min_v):
        tol = max(1, int(len(words) * 0.02))
        relaxed = [b for b in _zero_bands(words, "x", xs0, xs1, max_cover=tol)
                   if b[1] >= max(min_v, 10.0) and _no_spanning_word(*b)]
        rbest = max(relaxed, key=lambda t: t[1]) if relaxed else None
        if rbest:
            vbest = rbest

    # 多列「姓名 / 单位网格」：整体宽而矮、词数很少、竖向走廊 ≥2 条。
    # 这类块按"竖直优先"会被读成**逐列读**（张伟→王强→…），正确读法是逐行。
    # 约束词数 ≤40 且高度 ≤3 倍中位行高，是为了**不波及正文分栏与表格内部**：
    # 那些块行多词多，条件不成立。（早先按"行数≤4 且宽>1.4×高"试过一次，
    # 因为表格内部同样"宽而矮"而被连带改掉，BERT 行数 1760→1726、表格 6→8。）
    n_vbands = len([b for b in vbands if b[1] >= min_v])
    med_height = _median(heights) or 1.0
    grid_like = bool(n_vbands >= 2 and len(words) <= 40
                     and (ys1 - ys0) <= 3.0 * med_height)

    hbands = _zero_bands(words, "y", ys0, ys1)
    hbest = max(hbands, key=lambda t: t[1]) if hbands else None

    def _cut_vertical() -> bool:
        cut = vbest[0]
        left = [w for w in words if (float(w.get("x0", 0.0)) + float(w.get("x1", 0.0))) / 2.0 < cut]
        right = [w for w in words if (float(w.get("x0", 0.0)) + float(w.get("x1", 0.0))) / 2.0 >= cut]
        floor = max(2, int(len(words) * 0.05))
        if len(left) >= floor and len(right) >= floor:
            _xycut(left, page_height, out, depth + 1, max_depth)
            _xycut(right, page_height, out, depth + 1, max_depth)
            return True
        return False

    def _cut_horizontal() -> bool:
        if not (hbest and hbest[1] >= min_h):
            return False
        cut = hbest[0]
        top = [w for w in words if (float(w.get("y0", 0.0)) + float(w.get("y1", 0.0))) / 2.0 > cut]
        bottom = [w for w in words if (float(w.get("y0", 0.0)) + float(w.get("y1", 0.0))) / 2.0 <= cut]
        if top and bottom:
            _xycut(top, page_height, out, depth + 1, max_depth)
            _xycut(bottom, page_height, out, depth + 1, max_depth)
            return True
        return False

    if vbest and vbest[1] >= min_v:
        # 网格块先横切成行；横切不成（没有水平走廊）再退回竖直。
        if grid_like and _cut_horizontal():
            return
        if _cut_vertical():
            return
        if _cut_horizontal():
            return
    elif _cut_horizontal():
        return

    out.extend(group_lines(words, page_height))


def page_layout(words: list, width: float, height: float) -> tuple:
    """单页版面还原：XY-cut 递归切块得到阅读顺序，另报栏数。

    返回 (columns, ordered_lines)。columns 只用于统计与证据展示，
    阅读顺序完全由 `_xycut` 决定。
    """
    if not words:
        return [(0.0, float(width or 0.0))], []
    columns = detect_columns(words, width)
    ordered = []
    _xycut(words, height, ordered)
    return columns, ordered


def order_page(lines: list, columns: list) -> list:
    """对已聚好的行按栏排序（保留给单栏/已分离场景使用）。"""
    if not lines:
        return []
    if len(columns) < 2:
        return sorted(lines, key=lambda l: l["top"])
    spanning = sorted(
        [l for l in lines if any(_is_spanning(w, columns) for w in l["words"])],
        key=lambda l: l["top"])
    span_ids = {id(l) for l in spanning}
    inner = [l for l in lines if id(l) not in span_ids]

    ordered = []
    edges = [-1e18] + [l["top"] for l in spanning] + [1e18]
    for k in range(len(edges) - 1):
        lo, hi = edges[k], edges[k + 1]
        band = [l for l in inner if lo < l["top"] < hi]
        for ci in range(len(columns)):
            ordered.extend(sorted(
                [l for l in band if _column_of(l["words"][0], columns) == ci],
                key=lambda l: l["top"]))
        if k < len(spanning):
            ordered.append(spanning[k])
    return ordered


# ------------------------------------------------------------ 页眉页脚剔除

def strip_headers_footers(pages_lines: list) -> tuple:
    """跨页重复的页眉页脚自动剔除。

    判据：同一段文字（数字归一后）在 ≥60% 的页面、且位于页面
    顶部 10% 或底部 10% 区域出现，视为页眉/页脚。
    """
    if len(pages_lines) < 2:
        return pages_lines, []

    def norm(text: str) -> str:
        return re.sub(r"\d+", "#", text.strip().lower())

    top_hits, bottom_hits = Counter(), Counter()
    for lines, height in pages_lines:
        for line in lines:
            n = norm(line["text"])
            if not n:
                continue
            rel = line["top"] / (height or 1.0)
            if rel < 0.10:
                top_hits[n] += 1
            elif rel > 0.90:
                bottom_hits[n] += 1

    threshold = max(2, int(len(pages_lines) * 0.6))
    drop = {k for k, v in top_hits.items() if v >= threshold}
    drop |= {k for k, v in bottom_hits.items() if v >= threshold}

    cleaned, removed = [], []
    for lines, height in pages_lines:
        keep = []
        for line in lines:
            n = norm(line["text"])
            rel = line["top"] / (height or 1.0)
            if n in drop and (rel < 0.10 or rel > 0.90):
                removed.append(line["text"])
                continue
            keep.append(line)
        cleaned.append((keep, height))
    return cleaned, removed


# ------------------------------------------------------------ 章节结构识别

_HEADING_PAT = [
    # 西文编号标题：编号与标题之间必须有空白（不能放宽！否则 "2018a) generalize…"、
    # "4We note…"、"1e-4" 这类脚注/参考文献条目会被整片误判成标题，
    # 实测会把 BERT 的章节数从 22 炸到 40）。
    (re.compile(r"^\s*(\d+(?:\.\d+)*)\s+([A-Z][^\n]{2,80})$"), 1),
    # 中文编号标题：允许「1引言」这种编号与标题之间没有空格，但**标题必须以汉字开头**，
    # 这样既认得中文，又不会把西文数字开头的行拉进来。
    (re.compile(r"^\s*(\d+(?:\.\d+)*)\s*[.、,:：]?\s*([\u3400-\u9fff][^\n]{1,80})$"), 1),
    (re.compile(r"^\s*(Abstract|摘要|Introduction|引言|前言|Related Work|相关工作|"
                r"Methods?|方法|Materials? and Methods?|Results?|结果|Discussion|讨论|"
                r"Conclusions?|结论|References?|参考文献|Acknowledg(e)?ments?|致谢)\s*$",
                re.I), 1),
    (re.compile(r"^\s*([IVX]+)\.\s+([A-Z][^\n]{2,80})$"), 1),
]

_SENT_BREAK = re.compile(r"[.。;；!?！？]\s+\S")
# 中文不用空格断句，所以中文的句末标点出现即视为"这句话还在继续"，
# 例如 "3.2　行聚合与栏判定。切分完成后…" 是正文首行，不是标题。
_CJK_SENT = re.compile(r"[。；！？]")


def _plausible_heading(title: str) -> bool:
    """编号后面的那串文字像不像一个标题（而不是正文被误当成标题）。

    实测反例：
      * BERT 正文 "0.3 F1 behind ﬁne-tuning the entire model. This"（句中断句）
      * RoBERTa 正文 "1024 V100 GPUs for approximately one day."（以句号收尾）
      * 中文正文 "3.2　行聚合与栏判定。切分完成后，只在单个区块…"
      * "4.2 SQuAD v1.1" 是**真标题**，其中的 "v1.1" 不能当成句中断句——
        所以西文的句点后必须跟空白才算断句；中文的句末标点则无条件算断句。
    """
    t = title.strip()
    if not t:
        return False
    if t[-1] in ".。;；,，":
        return False
    if _SENT_BREAK.search(t):
        return False
    if _CJK.search(t):
        if _CJK_SENT.search(t):
            return False
        # 中文标题都很短；30 字以上的中文"标题"必然是正文
        return len(t) <= 30
    words = [w for w in re.split(r"\s+", t) if w]
    return len(words) <= 10

_CAPTION_PAT = re.compile(
    r"^\s*(图|表|Figure|Fig\.?|Table|Tab\.?|Scheme|Algorithm)\s*"
    r"([0-9]+(?:[.\-][0-9]+)?)\s*[.:：|]?", re.I)

# 参考文献章节标题：进入之后的行一律算参考文献，直到下一个标题
_REFS_HEAD_PAT = re.compile(
    r"^\s*(References?|Bibliography|参考文献|引用文献)\s*$", re.I)


def classify_line(line: dict, body_size: float) -> str:
    """把一行归类：heading / caption / footnote / reference / body。"""
    text = line["text"].strip()
    if not text:
        return "empty"

    size = _median([float(w.get("size", 0) or 0) for w in line["words"]]) or body_size
    for pat, _ in _HEADING_PAT:
        m = pat.match(text)
        if m:
            grouped = (m.lastindex or 0) >= 2
            # 命名型标题（Abstract/摘要/References/参考文献…）只有一个捕获组，
            # 是整行唯一命中、语义无歧义，**不要求字号大于正文**——
            # 实测「参考文献」常与正文同字号，按字号卡会把它判成正文，
            # 连带整节参考文献条目都数不出来（中文样本 6 条只数到 2 条）。
            title = m.group(2) if grouped else text
            size_ok = (not grouped) or size >= body_size * 0.98 or bool(re.match(r"^\d", text))
            if len(text) <= 120 and size_ok and _plausible_heading(title):
                return "heading"
    if _CAPTION_PAT.match(text):
        return "caption"
    if re.match(r"^\s*\[\d+\]", text) or re.match(r"^\s*\d+\.\s+[A-Z][a-z]", text):
        # 阈值按**显示宽度**算（中文/全角算 2）：中文一条文献三十来字就到头了，
        # 直接用 len(text) 会把中文条目全部漏掉（实测 6 条只认出 2 条）。
        if _display_width(text) > 40:
            return "reference"
    if len(text) <= 6 and re.match(r"^\d+$", text):
        return "page_number"
    return "body"


def _looks_like_table_fragment(text: str) -> bool:
    """这一行像表格/图片里的碎片，而不像参考文献正文吗？

    用来判定"参考文献区到哪里结束"。实测 BERT 的参考文献在第 10~12 页，第 13
    页起是附录的表格，而表格的第一行是 "T1" 这种**单元格文字**——它既不是标题
    也不是题注，任何靠标题/题注的判据都抓不到它。表格碎片有很稳定的形态：短、
    或以数字/符号为主、或以项目符号开头、且不像句子那样以句读收尾。
    """
    t = text.strip()
    if not t:
        return True
    if t.endswith(("-", "–", "/")):
        return False                      # 连字符断行，是正文而不是表格
    if re.match(r"^[•·▪◦\u2022]", t):
        return True
    if (re.match(r"^[\d\s.,%+\-–—()]+$", t) and len(t) <= 12
            and not t.endswith(".")):
        return True
    if len(t) <= 14 and not t.endswith((".", ",", ";", ":", ")", "”", '"', "。")):
        return True
    return False


def count_reference_entries(lines: list) -> int:
    """数参考文献条目，不依赖编号。

    判据是**段落起始**：上一行以句读收尾、本行以大写字母（或编号标记/中日韩字）
    开头，就认定新条目开始。

    为什么不用"段落间距"：双栏论文的参考文献跨栏排布，从左栏底部跳到右栏顶部
    在阅读顺序里是一次**逆序**跳变（下一行的 top 反而更大），间距法会把整栏都
    算成同一条目的续行，实测 63 条只数出 4 条。
    为什么不用"行首编号"：实测 BERT 的参考文献是无编号的作者-年份体，行首既没有
    "[1]" 也没有 "1."，任何基于编号的规则都数不出来。
    """
    refs = [l for l in lines if l.get("kind") == "reference"]
    if not refs:
        return 0
    n = 1
    for a, b in zip(refs, refs[1:]):
        prev = (a.get("text") or "").strip()
        cur = (b.get("text") or "").strip()
        if not prev or not cur:
            continue
        if re.match(r"^\s*(\[\d+\]|\d+[.)])\s+", cur):
            n += 1
            continue
        if (prev.endswith((".", "。", "!", "?", "”", '"'))
                and re.match(r"^[A-Z\u4e00-\u9fff]", cur)):
            n += 1
    return n


def segment_sections(lines: list, body_size: float = 10.0) -> list:
    """把行序列切成章节块。返回 [{level, title, lines}]。

    参考文献的判定用"**章节位置**"而不是"行首形态"：只要进入 References /
    参考文献 章节，之后的行都算参考文献，直到遇到下一个标题或表格碎片为止。

    为什么不能只靠行首形态：实测 BERT 的参考文献是**无编号的作者-年份**体
    （"Alan Akbik, Duncan Blythe, and Roland Vollgraf. 2018. …"），只认
    "[1]" 或 "1. Xxx" 这类编号的首行，于是 63 条只认出 5 条；更糟的是它还
    会误伤正文里 "2. Question: Does MLM pre-training converge…" 这种编号问句。
    按章节位置判定则两条毛病一起消失。

    为什么还要"表格碎片"这条终止条件：章节位置判定的唯一弱点是它假设参考文献
    是最后一节。BERT 第 13 页起有附录，附录的表格首行是 "T1" 这种单元格文字，
    没有标题也没有题注；若不终止，附录的几百行都会被算成参考文献（实测 728 行
    对 63 条）。表格碎片判据正好在这一页把它截断。
    """
    sections = [{"level": 0, "title": "", "lines": []}]
    in_refs = False
    for line in lines:
        kind = classify_line(line, body_size)
        text = line["text"].strip()
        if kind == "heading":
            in_refs = bool(_REFS_HEAD_PAT.match(text))
        elif in_refs and kind == "body":
            if _looks_like_table_fragment(text):
                in_refs = False
            else:
                kind = "reference"
        line["kind"] = kind
        if kind == "heading":
            m = re.match(r"^(\d+(?:\.\d+)*)\s", text)
            level = m.group(1).count(".") + 1 if m else 1
            sections.append({"level": level, "title": text, "lines": [line]})
        else:
            sections[-1]["lines"].append(line)
    return [s for s in sections if s["lines"] or s["title"]]


# ------------------------------------------------------------ 表格启发式

def _column_separators(rows: list, min_gap: float = 10.0, tol: float = 6.0,
                       min_share: float = 0.5) -> list:
    """在一个表格块内部找"列分隔带"的 x 位置。

    做法是确定性的：把每行相邻词的横向缝隙取中点作为候选，按 tol 聚类，
    只保留在**至少一半行**都出现的候选——单行里偶尔出现的大空隙（公式、
    缩写、编号缩进）不足以成为列边界。返回升序的分隔 x 坐标。
    """
    n = len(rows)
    if n < 2:
        return []
    cands = []
    for r in rows:
        ws = r["line"]["words"]
        for a, b in zip(ws, ws[1:]):
            gap = float(b.get("x0", 0)) - float(a.get("x1", 0))
            if gap >= min_gap:
                cands.append((float(a.get("x1", 0)) + float(b.get("x0", 0))) / 2.0)
    if not cands:
        return []
    cands.sort()
    clusters = [[cands[0]]]
    for x in cands[1:]:
        if x - clusters[-1][-1] <= tol:
            clusters[-1].append(x)
        else:
            clusters.append([x])

    def row_mids(r):
        out = []
        ws = r["line"]["words"]
        for a, b in zip(ws, ws[1:]):
            if float(b.get("x0", 0)) - float(a.get("x1", 0)) >= min_gap:
                out.append((float(a.get("x1", 0)) + float(b.get("x0", 0))) / 2.0)
        return out

    need = max(2, int(min_share * n))
    seps = []
    for c in clusters:
        s = sum(c) / float(len(c))
        if sum(1 for r in rows if any(abs(m - s) <= tol + 2.0 for m in row_mids(r))) >= need:
            seps.append(s)
    return sorted(seps)


def _split_row_cells(words: list, seps: list) -> list:
    """按分隔带把一行的词切成单元格文本（复用 _join_words 的中英文空格规则）。"""
    cells, cur, idx = [], [], 0
    for w in words:
        cx = (float(w.get("x0", 0)) + float(w.get("x1", 0))) / 2.0
        while idx < len(seps) and cx > seps[idx]:
            cells.append(_join_words(cur))
            cur = []
            idx += 1
        cur.append(w)
    cells.append(_join_words(cur))
    return cells


def detect_table_rows(lines: list, columns: list, gap_ratio: float = 0.55) -> list:
    """识别"多单元格"行：一行内相邻词之间存在显著横向空隙且空隙对齐。

    输出块级信息（页码在调用方补）以及**重建的单元格网格**：
    `rows` 是每行的单元格文本、`column_boundaries` 是列分隔 x 坐标、
    `n_cols` 是列数。列边界由 `_column_separators` 在"跨行对齐"约束下求出，
    所以单行里的大空隙不会凭空造出一列。
    """
    if len(columns) < 1:
        return []
    candidates = []
    for line in lines:
        ws = line["words"]
        if len(ws) < 3:
            continue
        gaps = []
        for a, b in zip(ws, ws[1:]):
            gap = float(b.get("x0", 0)) - float(a.get("x1", 0))
            if gap > 0:
                gaps.append((gap, float(a.get("x1", 0))))
        big = [g for g in gaps if g[0] >= 12.0]
        if len(big) >= 2:
            candidates.append({"top": line["top"], "gaps": big, "line": line})
    if len(candidates) < 2:
        return []
    # 只要至少两行的空隙起点彼此接近，才算表格区块
    blocks, current = [], [candidates[0]]
    for prev, cur in zip(candidates, candidates[1:]):
        if abs(cur["top"] - prev["top"]) < 30:
            current.append(cur)
        else:
            if len(current) >= 2:
                blocks.append(current)
            current = [cur]
    if len(current) >= 2:
        blocks.append(current)

    out = []
    for b in blocks:
        seps = _column_separators(b)
        rows = [_split_row_cells(r["line"]["words"], seps) for r in b]
        width = max([len(r) for r in rows] or [0])
        rows = [r + [""] * (width - len(r)) for r in rows]
        rec = {
            "top": b[0]["top"],
            "bottom": b[-1]["top"],
            "row_count": len(b),
            "column_boundaries": [round(s, 1) for s in seps],
            "n_cols": width,
            "rows": rows,
        }
        out.append(rec)
    return out


# ------------------------------------------------------------ 顶层编排

def _line_bbox(line: dict):
    """一行的块坐标 [x0, y0, x1, y1]，**左上原点**，单位 pt。

    `line["top"] / ["bottom"]` 本身就是"距页顶的距离"，与左上原点的 y 同值，
    所以直接取词框的横向极值配上它们即可，不需要再做翻转换算。
    """
    ws = [w for w in (line.get("words") or []) if "x0" in w and "x1" in w]
    if not ws:
        return None
    try:
        return [round(min(float(w["x0"]) for w in ws), 2),
                round(float(line["top"]), 2),
                round(max(float(w["x1"]) for w in ws), 2),
                round(float(line["bottom"]), 2)]
    except (TypeError, ValueError):
        return None


def _line_size(line: dict) -> float:
    ws = line.get("words") or []
    return round(_median([float(w.get("size", 0) or 0) for w in ws]) or 0.0, 2)


def analyze(doc: dict) -> dict:
    """把归一化 document 变成带阅读顺序与结构的结果。

    输出里每条 line 都带 **page / ordinal / bbox / size / column**，
    这是「结果可核验性」要求"指回页码与区块位置"的数据基础：
    没有 bbox 的解析结果只能算"看起来像全文的文本"。
    """
    degraded = bool(doc.get("degraded"))
    pages = doc.get("pages") or []
    out_pages = []

    pages_lines = []
    page_cols = []
    for p in pages:
        height = float(p.get("height") or 792.0)
        width = float(p.get("width") or 612.0)
        if degraded or not p.get("words"):
            # 只有纯文本：按空行分段，坐标全为 None，如实标注
            lines = []
            top = 0.0
            for raw in str(p.get("text") or "").splitlines():
                if not raw.strip():
                    continue
                lines.append({"top": top, "bottom": top + 10, "text": raw.strip(),
                              "words": [{"text": raw.strip()}]})
                top += 12
            pages_lines.append((lines, height))
            page_cols.append([(0.0, width)])
            out_pages.append({"page": p.get("page"), "degraded": True, "lines": lines})
            continue
        cols, ordered = page_layout(p["words"], width, height)
        pages_lines.append((ordered, height))
        page_cols.append(cols)
        out_pages.append({"page": p.get("page"), "width": width, "height": height,
                          "columns": len(cols), "column_edges": [[round(a, 2), round(b, 2)]
                                                                 for a, b in cols],
                          "lines": ordered})

    cleaned, removed = strip_headers_footers(pages_lines)

    # 逐页补定位信息（page / ordinal / bbox / size / column），再拼成全文档行流
    all_lines = []
    for (lines, height), page, cols in zip(cleaned, pages, page_cols):
        for idx, line in enumerate(lines):
            line["page"] = page.get("page")
            line["ordinal"] = idx
            line["bbox"] = _line_bbox(line)
            line["size"] = _line_size(line)
            ws = line.get("words") or []
            if len(cols) > 1 and ws and "x0" in ws[0]:
                line["column"] = _column_of(ws[0], cols)
            else:
                line["column"] = 0 if ws else None
        all_lines.extend(lines)

    body_size = _median([float(w.get("size", 0) or 0) for l in all_lines for w in l["words"]]) or 10.0
    sections = segment_sections(all_lines, body_size)

    # 表格候选：**逐页**用该页自己的栏位，并补上页码与行文本
    # （早先用假栏位 [(0,1)] 全文一次算，结果不带页码，违反"核得回"）
    tables = []
    for (lines, height), page, cols in zip(cleaned, pages, page_cols):
        for t in detect_table_rows(lines, cols or [(0.0, 1.0)]):
            rows = [t_line for t_line in lines
                    if t["top"] <= t_line["top"] <= t["bottom"]]
            tables.append({
                "page": page.get("page"),
                "top": round(t["top"], 2),
                "bottom": round(t["bottom"], 2),
                "row_count": t["row_count"],
                "bbox": [round(min(float(l["bbox"][0]) for l in rows if l.get("bbox")), 2)
                         if any(l.get("bbox") for l in rows) else None,
                         round(t["top"], 2),
                         round(max(float(l["bbox"][2]) for l in rows if l.get("bbox")), 2)
                         if any(l.get("bbox") for l in rows) else None,
                         round(t["bottom"], 2)],
                "rows_text": [(l.get("text") or "") for l in rows][:40],
                # 单元格网格：列分隔带在同一表格块内跨行对齐求出的，
                # 因此单行的大空隙不会凭空造列。
                "n_cols": t.get("n_cols"),
                "column_boundaries": t.get("column_boundaries"),
                "cells": (t.get("rows") or [])[:40],
            })

    return {
        "degraded": degraded,
        "pages": out_pages,
        "lines": [{"page": l.get("page"), "ordinal": l.get("ordinal"),
                   "top": round(l["top"], 2), "bbox": l.get("bbox"),
                   "size": l.get("size"), "column": l.get("column"),
                   "text": l["text"], "kind": l.get("kind", "body")} for l in all_lines],
        # 每个章节都带上自己的首行定位（页码/页内序号/块坐标/跨页范围），
        # 下游 structure.sections_with_locators 才能做到「每项都指回原文」。
        # 这里只是把 segment_sections 内部已有的 lines 摘要出来，章节数与行数不变。
        "sections": [{"level": s["level"], "title": s["title"],
                      "line_count": len(s["lines"]),
                      "page": (s["lines"][0].get("page") if s["lines"] else None),
                      "ordinal": (s["lines"][0].get("ordinal") if s["lines"] else None),
                      "bbox": (s["lines"][0].get("bbox") if s["lines"] else None),
                      "pages": sorted({l.get("page") for l in s["lines"]
                                       if l.get("page") is not None}),
                      "char_count": sum(len(l.get("text") or "") for l in s["lines"]),
                      } for s in sections],
        "table_candidates": tables,
        "removed_headers_footers": removed[:50],
        "stats": {
            "pages": len(pages),
            "lines": len(all_lines),
            "sections": len(sections),
            "table_candidates": len(tables),
            "columns_by_page": [p.get("columns") for p in out_pages],
            "reference_lines": len([l for l in all_lines
                                    if l.get("kind") == "reference"]),
            "reference_entries": count_reference_entries(all_lines),
            "body_size": round(body_size, 2),
            "bbox_convention": "top-left origin, [x0, y0, x1, y1], PDF points",
        },
    }
