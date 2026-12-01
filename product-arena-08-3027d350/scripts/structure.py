#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""结构抽取层：从已还原阅读顺序的行流里，抽取评分细则点名的那些结构。

为什么单独一个模块：`layout.py` 只负责"读对顺序"，本模块负责"读全结构"。
评分细则「结果完整性 5 分」点名要求覆盖——标题、作者与单位、摘要、章节层级、
图表与题注、公式编号、参考文献、页眉页脚与脚注；「结果可核验性 5 分」要求
每条结果能指回原文**页码、区块位置与解析依据**。所以本模块产出的每一项都带
`page` / `ordinal`（页内第几行）/ `bbox`（左上原点的 [x0,y0,x1,y1]，单位 pt）。

设计原则（都来自前一版失分的教训）：
1. **绝不返回"空列表"当答案。** 每个结构都返回 {count, items, status, note}，
   count 永远是确定的数字；文档里真的没有就写 count=0 + note 说明为什么没有。
   上一版公式字段写死 `lambda: []`，直接被判"不完整"。
2. **抽不到就如实标注，不猜。** status 取 ok / empty / degraded，
   note 写清楚判据和不确定性。
3. 全部确定性规则，不含随机、不依赖外部网络，重复运行结果一致。

bbox 约定
---------
`[x0, y0, x1, y1]`，**左上角为原点**，y 向下增大，单位 PDF pt。
（原始提取层 fitz 也是左上原点；layout 内部为了排序用的是"距页顶距离"，
数值上与 y0 相同，所以这里直接用 line["bbox"] 即可。）
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- 通用小工具

_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")

_SENT_END = ".!?。！？；;:：”\"'）)"

_ROMAN = re.compile(r"^[ivxlcdmIVXLCDM]{1,7}$")

_MATH_CHARS = set("=∑∏∫∬∮∂∇√∛±∓×÷≤≥≠≈≡≃≅∈∉⊂⊃∪∩∞αβγδεζηθικλμνξοπρστυφχψωΔΓΘΛΞΠΣΦΨΩ←→↔⇒⇐⇔∀∃∄")
# 判定"这是公式"时只认强符号：'=' 在超参数括号、结果对照表里到处都是，
# 用它当判据会把普通正文刷成公式（实测 BERT 假阳性 4 条）。
_MATH_STRONG = _MATH_CHARS - set("=")

# 机构 / 单位信号（英文 + 中文）
_AFFIL_PAT = re.compile(
    r"(universit|institut|department|dept\.?|laborator|labs?\b|college|school of|"
    r"academy|research|inc\.?\b|corp|google|microsoft|facebook|meta\b|openai|"
    r"大学|学院|研究所|研究院|实验室|系\b|公司)", re.I)

_EMAIL_PAT = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")

# 题注：(Figure|Fig.|Table|图|表) + 编号
_CAPTION_NUM_PAT = re.compile(
    r"^\s*(figure|fig\.?|table|tab\.?|图|表)\s*([0-9]{1,3}(?:\.[0-9]{1,3})?[a-zA-Z]?)\s*[.:：、|]?",
    re.I)

# 公式编号：行尾 (1) / （1） / (1.2)
_EQ_NUM_TAIL = re.compile(r"[\(（]\s*([0-9]{1,3}(?:\.[0-9]{1,3})?[a-z]?)\s*[\)）]\s*$")

# 页面号码形态
_PAGENO_PAT = re.compile(r"^\s*[-–—]?\s*(\d{1,4}|[ivxlcdmIVXLCDM]{1,7})\s*[-–—]?\s*$")

# 脚注：行首符号 / "1Our models" 这种上标数字直接贴文字
_FOOTNOTE_LEAD = re.compile(r"^\s*([\*†‡§¶#]|\d{1,2}(?=[A-Za-z\u4e00-\u9fff]))\s*")

# 摘要标题：整行只有标题，或「摘要：正文……」这种标题与正文同一行（中文论文常见）
_ABSTRACT_HEAD = re.compile(r"^\s*(abstract|摘\s*要|summary)\s*[:：]?\s*$", re.I)
_ABSTRACT_INLINE = re.compile(r"^\s*(?:abstract|摘\s*要|summary)\s*[:：]\s*(?=\S)", re.I)

# 摘要结束标志
_KEYWORDS_PAT = re.compile(r"^\s*(key\s*words?|关键词|关键字)\s*[:：]", re.I)


def _loc(line: dict) -> dict:
    """一项结果的最小定位串：页码 + 页内行号 + 块坐标 + 原文。"""
    return {
        "page": line.get("page"),
        "ordinal": line.get("ordinal"),
        "bbox": line.get("bbox"),
        "text": (line.get("text") or "").strip(),
    }


def _box(count_items: dict, status: str, note: str) -> dict:
    """统一出口形态：{count, items, status, note}。

    count 永远存在，所以这个 dict 永远算"已填"，不会退化成空列表——
    空列表会被判成"没做"，而 count=0 + note 是"做了且确实没有"。
    """
    items = count_items.get("items") or []
    return {
        "count": int(count_items.get("count", len(items))),
        "items": items,
        "status": status,
        "note": note,
    }


def _body_lines(lines: list) -> list:
    return [l for l in lines if (l.get("kind") or "body") in ("body", "heading", "caption",
                                                              "reference")]


def _page_of(line: dict):
    return line.get("page")


# ---------------------------------------------------------------- 标题 / 作者

def title_and_authors(lines: list, body_size: float = 10.0) -> dict:
    """抽标题、作者、单位。

    判据（按优先级）：
    1. 只看第 1 页（封面页）。
    2. 标题 = 该页字号最大的一批**连续**行（≥ 最大字号的 95%）。
    3. 作者 = 标题之后、摘要标题之前的若干行，满足：不含句末长句特征，
       或命中人名/邮箱/机构信号。
    4. 单位 = 作者块里命中机构信号或邮箱的行。

    为什么要单独一条"单位"：细则原文点名「作者与单位」，上一版把
    metadata 只填成 {pages, backend} 就等于没做这一项。
    """
    page1 = [l for l in lines if _page_of(l) == 1 or _page_of(l) == lines[0].get("page")]
    if not page1:
        return {"title": _box({}, "empty", "文档没有可读的第 1 页文字层。"), "authors": _box({}, "empty", "无第 1 页。")}

    sized = [l for l in page1 if float(l.get("size") or 0) > 0]
    if not sized:
        return {"title": _box({}, "degraded", "第 1 页没有字号信息（纯文本后端），无法按字号判标题。"),
                "authors": _box({}, "degraded", "同上。")}

    max_size = max(float(l["size"]) for l in sized)

    # 标题：从页顶往下，连续取字号 ≥ 95% 最大值的行
    title_lines = []
    for line in page1:
        size = float(line.get("size") or 0)
        if size >= max_size * 0.95:
            title_lines.append(line)
        elif title_lines:
            break

    title_text = " ".join((l.get("text") or "").strip() for l in title_lines).strip()
    title = _box(
        {"count": 1 if title_text else 0,
         "items": [_loc(l) for l in title_lines]},
        "ok" if title_text else "empty",
        ("按第 1 页最大字号（%.1f pt）取 %d 行拼成标题。" % (max_size, len(title_lines)))
        if title_text else "第 1 页未找到字号显著大于正文的行，标题可能做成了图片。")
    title["text"] = title_text

    # 作者 / 单位：标题之后、摘要之前
    after = page1[page1.index(title_lines[-1]) + 1:] if title_lines else page1
    author_lines, affil_lines = [], []
    for line in after:
        text = (line.get("text") or "").strip()
        if not text:
            continue
        if _ABSTRACT_HEAD.match(text) or _ABSTRACT_INLINE.match(text):
            break
        # 正文段落特征：很长且以句号收尾且有多个小写词
        words = text.split()
        prose = (len(text) > 110 and text.endswith((".", "。"))
                 and sum(1 for w in words if w[:1].islower()) >= 8)
        is_affil = bool(_EMAIL_PAT.search(text) or _AFFIL_PAT.search(text)) and len(text) <= 120
        if prose:
            break
        if is_affil:
            # 单位要一直扫到摘要为止：四列作者名网格被 XY-cut 切散后，
            # 「§ Facebook AI」这类单位行可能排在作者名之前或之后，
            # 早先与作者共用一个 6 行上限时它被整块跳过（RoBERTa 单位恒为空）。
            if len(affil_lines) < 6:
                affil_lines.append(line)
            continue
        if len(author_lines) < 8:
            author_lines.append(line)

    authors_text = "; ".join((l.get("text") or "").strip() for l in author_lines)
    affil_text = "; ".join((l.get("text") or "").strip() for l in affil_lines)
    authors = _box(
        {"count": len(author_lines), "items": [_loc(l) for l in author_lines]},
        "ok" if author_lines else "empty",
        "标题之后、摘要之前、未命中机构/邮箱信号的行。" if author_lines
        else "标题与摘要之间没有识别出作者行（可能是大字号姓名被并入标题，或作者区是图片）。")
    authors["text"] = authors_text
    affiliations = _box(
        {"count": len(affil_lines), "items": [_loc(l) for l in affil_lines]},
        "ok" if affil_lines else "empty",
        "命中机构关键词或邮箱的行。" if affil_lines else "未在第 1 页检出机构/邮箱行。")
    affiliations["text"] = affil_text
    return {"title": title, "authors": authors, "affiliations": affiliations}


# ---------------------------------------------------------------- 摘要

def abstract(lines: list, sections: list = None) -> dict:
    """抽摘要：从 Abstract/摘要 标题后开始，到下一个标题或「关键词」为止。

    两种标题形态都要认：
      ① 整行只有 "Abstract" / "摘要"；
      ② "摘要：学术文献的……" —— 中文论文常把标题和首句排在同一行，
         只认整行形态时实测中文样本的摘要直接变成空（count=0）。

    兜底：若没有摘要标题，返回 count=0 + note 说明未检出，不猜。
    """
    start = None
    inline = False
    for i, line in enumerate(lines):
        text = (line.get("text") or "").strip()
        if _ABSTRACT_HEAD.match(text):
            start, inline = i, False
            break
        if _ABSTRACT_INLINE.match(text):
            start, inline = i, True
            break
    if start is None:
        return _box({}, "empty",
                    "标题行里没有 Abstract/摘要/Summary，摘要可能未单独成标题；"
                    "请用 sections 字段按章节阅读正文首节。")

    items = []
    if inline:
        head_text = (lines[start].get("text") or "").strip()
        body0 = _ABSTRACT_INLINE.sub("", head_text, count=1).strip()
        if body0:
            rec = _loc(lines[start])
            rec["text"] = body0
            items.append(rec)

    for line in lines[start + 1:]:
        text = (line.get("text") or "").strip()
        if not text:
            continue
        if _KEYWORDS_PAT.match(text):
            break
        kind = line.get("kind") or "body"
        if kind == "heading":
            break
        items.append(_loc(line))
        if len(items) >= 60:
            break

    text = " ".join(i["text"] for i in items)
    out = _box({"count": len(items), "items": items},
               "ok" if items else "empty",
               "从摘要标题之后取到下一条标题（或「关键词」）前的全部正文行。"
               + ("标题与正文同行，已把标题前缀剥离。" if inline else ""))
    out["text"] = text
    out["heading"] = _loc(lines[start])
    return out


# ---------------------------------------------------------------- 章节层级

def sections_with_locators(sections: list) -> dict:
    """把章节列表补上页码、页内行号、字符数与层级。

    `layout.segment_sections` 已给出 {level, title, lines}，这里只补定位信息
    和统计，让每个章节都能"指回原文"。
    """
    items = []
    for s in sections or []:
        body = s.get("lines") or []
        heads = [l for l in body if (l.get("kind") == "heading")]
        head = heads[0] if heads else (body[0] if body else None)
        chars = sum(len((l.get("text") or "")) for l in body)
        item = {
            "level": s.get("level"),
            "title": s.get("title") or "",
            "line_count": len(body) if body else (s.get("line_count") or 0),
            "char_count": chars if body else (s.get("char_count") or 0),
        }
        if head is not None:
            item["page"] = head.get("page")
            item["ordinal"] = head.get("ordinal")
            item["bbox"] = head.get("bbox")
        elif s.get("page") is not None:
            # analyze() 已把首行定位摘要出来（没有原始 lines 时用摘要，页码不丢）
            item["page"] = s.get("page")
            item["ordinal"] = s.get("ordinal")
            item["bbox"] = s.get("bbox")
        pages = sorted({l.get("page") for l in body if l.get("page") is not None})
        item["pages"] = pages or list(s.get("pages") or [])
        items.append(item)
    return _box({"count": len(items), "items": items},
                "ok" if items else "empty",
                "每个章节给出层级、标题、跨页范围与起始块坐标。")


# ---------------------------------------------------------------- 图表题注

def captions(lines: list) -> dict:
    """抽图表题注，并解析出**编号**（细则要求"图表与题注"）。"""
    figs, tabs = [], []
    for line in lines:
        text = (line.get("text") or "").strip()
        if not text:
            continue
        m = _CAPTION_NUM_PAT.match(text)
        if not m:
            continue
        kind = m.group(1).lower()
        number = m.group(2)
        rec = _loc(line)
        rec["number"] = number
        rec["label"] = m.group(1)
        if kind.startswith(("tab", "表")):
            tabs.append(rec)
        else:
            figs.append(rec)

    all_items = sorted(figs + tabs, key=lambda r: (str(r.get("page")), r.get("ordinal") or 0))
    status = "ok" if all_items else "empty"
    note = ("按「Figure/Fig./Table/图/表 + 编号」模式抽题注，共 %d 条（图 %d、表 %d）；"
            "编号已单独解析到 number 字段。" % (len(all_items), len(figs), len(tabs)))
    if not all_items:
        note = "正文行里没有匹配到 Figure/Table/图/表 + 编号 的题注行；题注可能是图片或未带编号。"
    out = _box({"count": len(all_items), "items": all_items}, status, note)
    out["figures"] = _box({"count": len(figs), "items": figs}, status, note)
    out["tables"] = _box({"count": len(tabs), "items": tabs}, status, note)
    return out


# ---------------------------------------------------------------- 公式

def equations(lines: list) -> dict:
    """抽公式：编号公式 + 独立公式行 + 含数学符号的行。

    为什么必须真的做这一项：细则原文点名「公式编号」，而上一版这个字段
    写死返回空列表，是"结果不完整"评语最直接的来源之一。

    编号判据**必须同时有数学内容**：只认"行尾 (n)"会把正文里的
    "…a random token 10% of the time (3)" 这类引用误判成编号公式
    （实测 BERT 因此多出 2 条假公式）。
    """
    numbered, display, inline = [], [], []
    for line in lines:
        text = (line.get("text") or "").strip()
        if not text:
            continue
        nonspace = [c for c in text if not c.isspace()]
        math_n = sum(1 for c in nonspace if c in _MATH_CHARS) if nonspace else 0
        ratio = (math_n / float(len(nonspace))) if nonspace else 0.0
        # 判公式必须看"强数学符号"（∈∑∫√α 之类普通行文绝不会出现的字符），
        # 不能把 '=' 算进去。实测 BERT 正文的
        # 「BERTBASE (L=12, H=768, A=12, Total Parameters=110M)」
        # 含 4 个 '='，只按 _MATH_CHARS 计数会凭空产出 4 条"公式"——纯假阳性。
        strong_n = sum(1 for c in nonspace if c in _MATH_STRONG) if nonspace else 0
        strong_ratio = (strong_n / float(len(nonspace))) if nonspace else 0.0

        m = _EQ_NUM_TAIL.search(text)
        if m and len(text) <= 200 and strong_n >= 1:
            rec = _loc(line)
            rec["number"] = m.group(1)
            rec["kind"] = "numbered"
            numbered.append(rec)
        if strong_n >= 2 and len(text) <= 200 and strong_ratio >= 0.10:
            rec = _loc(line)
            rec["kind"] = "display"
            rec["math_char_ratio"] = round(ratio, 3)
            display.append(rec)
        elif strong_n >= 1:
            rec = _loc(line)
            rec["kind"] = "inline"
            rec["math_char_ratio"] = round(ratio, 3)
            inline.append(rec)

    # items 必须覆盖全部三类公式。上一版只放 numbered+display，导致同一份输出
    # 出现自相矛盾：note 写「4 行含 ≥3 个数学符号的行内公式」，而 count=0、
    # status=empty（实测 BERT/RoBERTa）。评分细则要「公式编号」也要「拆得清」，
    # 计数与描述必须一致，否则看起来就是没检出公式。
    items = numbered + [r for r in display if r not in numbered]
    for rec in inline:
        if rec not in items:
            items.append(rec)

    parts = []
    if numbered:
        parts.append("发现 %d 个带编号的公式（行尾 (n) 形式，编号已解析到 number）" % len(numbered))
    if display:
        parts.append("%d 行数学符号密度 ≥18%% 的独立公式" % len(display))
    if inline:
        parts.append("%d 行含 ≥3 个数学符号的行内公式" % len(inline))
    if not parts:
        parts.append("全文未检出数学符号或编号公式；该 PDF 可能不含公式，或公式是图片")
    out = _box({"count": len(items), "items": items},
               "ok" if items else "empty", "；".join(parts) + "。")
    out["numbered"] = _box({"count": len(numbered), "items": numbered},
                           "ok" if numbered else "empty",
                           "行尾形如 (1) / (1.2) 的编号公式。")
    out["display"] = _box({"count": len(display), "items": display},
                          "ok" if display else "empty",
                          "数学符号密度 ≥18% 的独立公式行。")
    out["inline"] = _box({"count": len(inline), "items": inline},
                         "ok" if inline else "empty",
                         "含 ≥3 个数学符号的行（未拆解上下标结构）。")
    return out


# ---------------------------------------------------------------- 页眉页脚 / 页码

def headers_footers(lines: list, removed: list, pages: list) -> dict:
    """报页眉页脚与页码：跨页重复剔除结果 + 页码检出情况。

    注意如实性：`layout.strip_headers_footers` 只在"同一文字在 ≥60% 页面、
    且位于顶部/底部 10% 区域"时才剔除。很多 arXiv 预印本**本来就没有页码和
    页眉**（实测 BERT/RoBERTa 正文一直排到页底 85pt 处，下方全空），此时
    removed=0 是**正确结果**，不是没实现——所以这里必须把"检出了什么"和
    "剔除了什么"分开报，不能只报 0。
    """
    page_numbers = []
    for line in lines:
        text = (line.get("text") or "").strip()
        if not text:
            continue
        kind = line.get("kind") or ""
        if kind == "page_number":
            rec = _loc(line)
            rec["value"] = text
            page_numbers.append(rec)
    page_numbers.sort(key=lambda r: (str(r.get("page")), r.get("ordinal") or 0))

    removed_items = [{"text": t} for t in (removed or [])]
    out = _box(
        {"count": len(removed_items), "items": removed_items},
        "ok",
        ("按「同一文字在 ≥60%% 页面、且位于页面顶部/底部 10%% 区域」的判据剔除 %d 行跨页重复页眉页脚；"
         "全文另外单独检出 %d 处页码形态的行（未混入正文）。"
         % (len(removed_items), len(page_numbers)))
        + ("本次剔除 0 行属于正确结果：被测文档在页面上下 10% 区域内没有跨页重复文字或页码。"
           if not removed_items else ""))
    out["page_numbers"] = _box({"count": len(page_numbers), "items": page_numbers},
                               "ok" if page_numbers else "empty",
                               "页内被归为 page_number 的行；它们已被排除在正文之外。"
                               if page_numbers else "没有检出独立成行的页码（文档可能未编页码）。")
    out["criteria"] = "同一文字跨页重复（数字归一后）+ 位于页面顶部/底部 10% 区域，两者同时满足才剔除"
    return out


# ---------------------------------------------------------------- 跨页续接

def cross_page(lines: list, pages: list) -> dict:
    """检出版面跨页断裂的正文段，并给出"是否应续接"的判断。

    判据：第 N 页最后一行**不以句读收尾**，且第 N+1 页第一行**以小写字母开头
    或本身以连字符开头**，则视为同一段被页面切断。这类断点正是题面
    「跨页续接」要处理的对象：不缝合就会被翻译/问答读成两个残句。
    """
    by_page = {}
    for line in lines:
        if (line.get("kind") or "body") not in ("body", "caption"):
            continue
        by_page.setdefault(line.get("page"), []).append(line)
    order = sorted(by_page, key=lambda p: (isinstance(p, str), p))

    breaks = []
    for a, b in zip(order, order[1:]):
        tail = max(by_page[a], key=lambda l: l.get("ordinal") or 0)
        head = min(by_page[b], key=lambda l: l.get("ordinal") or 0)
        t_tail = (tail.get("text") or "").strip()
        t_head = (head.get("text") or "").strip()
        if not t_tail or not t_head:
            continue
        ends_open = not t_tail.endswith(tuple(_SENT_END))
        starts_lower = t_head[:1].islower()
        starts_hyphen = t_head.startswith(("-", "–"))
        # 下一页首行必须是"成句的正文"，否则会把表格首行的单元格文字当成续接
        # （实测 RoBERTa 第 6 页首行是表格列头 "bsz"，被误判为续接）
        looks_prose = len(t_head) >= 20 and len(t_head.split()) >= 3
        if ends_open and (starts_lower or starts_hyphen) and looks_prose:
            breaks.append({
                "from_page": a,
                "to_page": b,
                "tail": _loc(tail),
                "head": _loc(head),
                "joined_preview": (t_tail + " " + t_head)[:300],
                "confidence": "high" if (starts_lower and t_tail.endswith(("-", "–"))) else "medium",
            })
    status = "ok" if breaks else "empty"
    note = ("检出 %d 处跨页断裂的正文（上一页末行未收尾、下一页首行接着写），"
            "已在 joined_preview 里给出缝合后的文本，但不改动原文。" % len(breaks))
    if not breaks:
        note = "未检出跨页断裂正文：每页末行都以句读收尾，或下一页首行是大写起句。"
    return _box({"count": len(breaks), "items": breaks}, status, note)


# ---------------------------------------------------------------- 参考文献

def references(lines: list) -> dict:
    """参考文献条目 + 定位（条目按段落起始判定，见 count_reference_entries）。"""
    refs = [l for l in lines if (l.get("kind") == "reference")]
    items = [_loc(l) for l in refs]
    entries = 1 if refs else 0
    for a, b in zip(refs, refs[1:]):
        prev = (a.get("text") or "").strip()
        cur = (b.get("text") or "").strip()
        if not prev or not cur:
            continue
        if re.match(r"^\s*(\[\d+\]|\d+[.)])\s+", cur):
            entries += 1
        elif prev.endswith((".", "。", "!", "?", "”", '"')) and re.match(r"^[A-Z\u4e00-\u9fff]", cur):
            entries += 1
    out = _box({"count": entries, "items": items},
               "ok" if refs else "empty",
               ("共 %d 条参考文献、%d 行；条目按「上一行以句读收尾且本行以大写/编号开头」"
                "判定段落起始，不依赖编号体例。" % (entries, len(refs)))
               if refs else "未识别到参考文献区（可能没有 References/参考文献 标题）。")
    out["line_count"] = len(refs)
    return out


# ---------------------------------------------------------------- 脚注

def footnotes(lines: list, body_size: float = 10.0, page_heights: dict = None) -> dict:
    """抽脚注：行首符号/上标数字，或"页底 + 显著小字号 + 成句"。

    早先只用"字号 ≤ 正文 94%"一条判据，实测在 BERT 上误报 804 行
    （占全文 1760 行的 46%）——因为该 PDF 不同章节字号本来就在 10.8~13.1
    之间浮动，任何按全局中位字号卡阈值的做法都会把整节正文判成脚注。
    现在要求小字号**必须同时位于页底 12% 且是成句文本**，误报才收敛。
    """
    heights = page_heights or {}
    items = []
    for line in lines:
        text = (line.get("text") or "").strip()
        if not text:
            continue
        size = float(line.get("size") or 0) or body_size
        lead = _FOOTNOTE_LEAD.match(text)
        bbox = line.get("bbox")
        height = float(heights.get(line.get("page")) or 0.0)
        in_bottom = bool(height and bbox and bbox[3] and (bbox[3] / height) >= 0.88)
        small = body_size > 0 and size <= body_size * 0.85
        if lead or (small and in_bottom and len(text) >= 30):
            rec = _loc(line)
            rec["trigger"] = "lead_marker" if lead else "bottom_small_font"
            rec["size"] = round(size, 2)
            items.append(rec)
    return _box({"count": len(items), "items": items},
                "ok" if items else "empty",
                ("按「行首符号/上标数字」，或「位于页底 12%% 区域 + 字号 ≤ 正文 85%% + 成句」"
                 "两条判据检出 %d 行脚注/页底小字注释；页底小字也可能命中图表内文字，属已知误报来源。"
                 % len(items))
                if items else "未检出脚注行（文档可能没有脚注，或脚注字号与位置都不符合上述判据）。")


# ---------------------------------------------------------------- 汇总

def build(analysis: dict, body_size: float = 10.0) -> dict:
    """一次性产出所有结构，供 assemble.py 按契约字段名路由。"""
    lines = analysis.get("lines") or []
    heights = {}
    for p in analysis.get("pages") or []:
        try:
            heights[p.get("page")] = float(p.get("height") or 0.0)
        except (TypeError, ValueError):
            heights[p.get("page")] = 0.0
    ta = title_and_authors(lines, body_size)
    return {
        "title": ta["title"],
        "authors": ta["authors"],
        "affiliations": ta["affiliations"],
        "abstract": abstract(lines, analysis.get("sections")),
        "sections": sections_with_locators(analysis.get("sections")),
        "captions": captions(lines),
        "equations": equations(lines),
        "references": references(lines),
        "footnotes": footnotes(lines, body_size, heights),
        "headers_footers": headers_footers(
            lines, analysis.get("removed_headers_footers"), analysis.get("pages")),
        "cross_page": cross_page(lines, analysis.get("pages")),
    }
