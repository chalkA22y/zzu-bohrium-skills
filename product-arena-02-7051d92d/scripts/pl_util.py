"""pl_util.py -- text utilities for the academic-polish skill.

Pure standard library. Deliberately dependency-free so the skill runs in the
pinned evaluation image without pip installs.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "cp1252", "latin-1")


def read_text(path):
    """Read a text file, tolerating BOM / GB18030 / cp1252. Returns (text, encoding)."""
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace"), "utf-8-sig"
    for enc in ENCODINGS:
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if enc == "latin-1" and raw and max(raw) == 0:
            break
        return text.replace("\r\n", "\n").replace("\r", "\n"), enc
    return raw.decode("utf-8", errors="replace").replace("\r\n", "\n"), "utf-8(replace)"


def read_json(path):
    """Read a UTF-8 JSON file with a clear error message."""
    txt, _ = read_text(path)
    return json.loads(txt)


def write_text(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def cjk_ratio(text):
    stripped = [c for c in text if not c.isspace()]
    if not stripped:
        return 0.0
    return len(CJK_RE.findall(text)) / float(len(stripped))


def detect_lang(text):
    """Return 'zh', 'en' or 'mixed'.

    Character-count ratios alone misfire on Chinese academic prose, which
    normally contains a handful of Latin symbols (A/B groups, p values, %).
    Counting *Latin words* against *CJK characters* instead: a real Chinese
    paragraph has many CJK chars per Latin word, an English abstract has the
    reverse, and a genuinely bilingual text sits in between.
    """
    cjk = len(CJK_RE.findall(text))
    words = len(re.findall(r"[A-Za-z][A-Za-z\-']*", text))
    if cjk == 0:
        return "en"
    if words == 0:
        return "zh"
    if cjk >= 2 * words:
        return "zh"
    if words >= 2 * cjk:
        return "en"
    return "mixed"


def line_starts(text):
    starts = [0]
    for i, ch in enumerate(text):
        if ch == "\n":
            starts.append(i + 1)
    return starts


def line_of(starts, offset):
    lo, hi = 0, len(starts) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if starts[mid] <= offset:
            lo = mid
        else:
            hi = mid - 1
    return lo + 1  # 1-based line number


# ---------------------------------------------------------------- blocks

HEADING_MD = re.compile(r"^\s{0,3}#{1,6}\s+\S")
HEADING_NUM = re.compile(r"^\s*(?:\d+(?:\.\d+)*)[.、)]?\s+\S")
HEADING_ZH = re.compile(r"^\s*第[一二三四五六七八九十百零〇0-9]+[章节部分篇]")
LATEX_SECTION = re.compile(r"^\s*\\(?:sub)*section\*?\{")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|[（(]\d+[)）]\s+)")
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")


def _is_heading(line, lang):
    s = line.strip()
    if not s:
        return False
    if HEADING_MD.match(line) or LATEX_SECTION.match(line) or HEADING_ZH.match(line):
        return True
    if len(s) > 120:
        return False
    if s.endswith(("。", ".", "；", ";", "，", ",")):
        return False
    if HEADING_NUM.match(line) and not re.match(r"^\s*\d+[.)]\s", line):
        # "3.1 Data collection" style, but not an ordered-list item "1. do x"
        return True
    if lang == "en" and s == s.upper() and len(s.split()) <= 10 and len(s) > 3:
        return True
    return False


def split_blocks(text):
    """Split a document into structural blocks.

    kind: heading | prose | list_item | table | code | math | blank
    'prose' blocks are the only ones whose sentences are edited; the rest are
    preserved byte-for-byte and reported in the structure record.
    """
    lang = detect_lang(text)
    starts = line_starts(text)
    lines = text.split("\n")
    blocks = []
    i = 0
    offset = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        line_start = offset
        offset += len(line) + 1

        if not line.strip():
            blocks.append({"kind": "blank", "start": line_start, "end": line_start + len(line), "text": line})
            i += 1
            continue

        # fenced code
        if line.strip().startswith("```") or line.strip().startswith("~~~"):
            fence = line.strip()[:3]
            j = i + 1
            end = line_start + len(line)
            body = [line]
            while j < n:
                bl = lines[j]
                end = end + 1 + len(bl)
                body.append(bl)
                offset = end + 1
                if bl.strip().startswith(fence):
                    j += 1
                    break
                j += 1
            blocks.append({"kind": "code", "start": line_start, "end": end, "text": text[line_start:end]})
            i = j
            continue

        # display math
        if line.strip().startswith("$$") or line.strip().startswith("\\begin{equation") or line.strip().startswith("\\["):
            opener = line.strip()
            j = i + 1
            end = line_start + len(line)
            while j < n:
                bl = lines[j]
                end = end + 1 + len(bl)
                offset = end + 1
                closed = ("$$" in bl and not bl.strip().startswith("$$") and opener.startswith("$$")) or \
                         ("\\end{equation" in bl) or ("\\]" in bl)
                if j > i and (bl.strip().endswith("$$") or closed):
                    j += 1
                    break
                if j == i and (opener.count("$$") >= 2 or opener.endswith("\\]")):
                    j += 1
                    break
                j += 1
            blocks.append({"kind": "math", "start": line_start, "end": end, "text": text[line_start:end]})
            i = j
            continue

        # table (markdown pipe rows, or 3+ consecutive tab-separated rows)
        if TABLE_ROW.match(line):
            j = i
            end = line_start
            while j < n and TABLE_ROW.match(lines[j]):
                end = end + len(lines[j]) + (0 if j == i else 1)
                j += 1
            # `end` is the last row's end; the next line starts one past it.
            # Leaving `offset` at `end` (or merely max(offset, end)) made the
            # following block start *inside* this one -- overlapping blocks then
            # splice the same source text twice into polished_text.
            offset = end + 1
            blocks.append({"kind": "table", "start": line_start, "end": end, "text": text[line_start:end]})
            i = j
            continue

        if _is_heading(line, lang):
            blocks.append({"kind": "heading", "start": line_start, "end": line_start + len(line), "text": line})
            i += 1
            continue

        # prose or list item: gather a run of non-blank, non-special lines
        kind = "list_item" if LIST_ITEM.match(line) else "prose"
        j = i
        end = line_start
        first = True
        while j < n:
            bl = lines[j]
            if not bl.strip() or _is_heading(bl, lang) or TABLE_ROW.match(bl) or \
               bl.strip().startswith("```") or bl.strip().startswith("~~~") or bl.strip().startswith("$$"):
                break
            end = end + len(bl) + (0 if first else 1)
            first = False
            j += 1
        blocks.append({"kind": kind, "start": line_start, "end": end, "text": text[line_start:end]})
        i = j
        # A prose paragraph commonly spans several physical (soft-wrapped) lines.
        # The outer loop's `offset` must be the start of the *next* line, not of
        # the first line this block consumed; otherwise the next block starts
        # inside this one and its text is emitted a second time.
        offset = end + 1

    return blocks


# ---------------------------------------------------------------- sentences

ABBREV = {
    "fig", "figs", "figure", "figures", "eq", "eqs", "eqn", "eqns", "ref", "refs", "no", "nos",
    "al", "e.g", "i.e", "vs", "etc", "dr", "prof", "mr", "ms", "mrs", "inc", "ltd", "st",
    "approx", "ca", "cf", "resp", "suppl", "tab", "sec", "sect", "ch", "chap", "vol", "pp", "p",
    "ed", "eds", "min", "max", "sd", "sem", "ci", "et", "viz", "ibid", "dept", "univ", "j",
    "appl", "phys", "chem", "biol", "med", "stat", "natl", "acad", "sci", "proc", "rev", "lett",
    "commun", "int", "conf", "symp", "trans", "am", "soc", "assoc", "inst", "tech", "rep", "ext",
    "est", "ref", "eq", "fig", "resp", "ver", "vs", "i.e", "e.g", "a.k.a", "c.f", "nr", "pt",
}

CLOSERS = "\"')]}”’）】」』"


def split_sentences(text):
    """Return [(start, end)] trimmed sentence spans covering `text`."""
    spans = []
    i = 0
    start = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ".!?":
            prev = text[i - 1] if i > 0 else ""
            nxt = text[i + 1] if i + 1 < n else ""
            if ch == "." and (prev == "." or nxt == "."):
                i += 1
                continue
            if ch == "." and prev.isdigit() and nxt.isdigit():
                i += 1
                continue
            j = i - 1
            while j >= start and (text[j].isalnum() or text[j] in "._-&/'"):
                j -= 1
            token = text[j + 1:i]
            low = token.lower().strip(".")
            if ch == "." and low in ABBREV:
                i += 1
                continue
            if ch == "." and len(token) == 1 and token.isupper():
                i += 1
                continue
            k = i + 1
            while k < n and text[k] in " \t":
                k += 1
            nxt2 = text[k] if k < n else ""
            boundary = (nxt2 == "" or nxt2 == "\n" or nxt2.isupper() or nxt2.isdigit()
                        or CJK_RE.match(nxt2) or nxt2 in "([\"'“‘—–*_>-•")
            if boundary:
                end = i + 1
                while end < n and text[end] in CLOSERS:
                    end += 1
                spans.append((start, end))
                start = end
                i = end
                continue
        elif ch in "。！？":
            end = i + 1
            while end < n and text[end] in CLOSERS:
                end += 1
            spans.append((start, end))
            start = end
            i = end
            continue
        i += 1
    if start < n:
        spans.append((start, n))

    trimmed = []
    for s, e in spans:
        while s < e and text[s].isspace():
            s += 1
        while e > s and text[e - 1].isspace():
            e -= 1
        if e > s:
            trimmed.append((s, e))
    return trimmed


# ---------------------------------------------------------------- counts

WORD_RE = re.compile(r"[A-Za-z][A-Za-z'’\-]*")


def word_count(text):
    """English words + Chinese characters (CJK counted per character)."""
    return len(WORD_RE.findall(text)) + len(CJK_RE.findall(text))


def en_word_count(text):
    return len(WORD_RE.findall(text))


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def nfkc(text):
    return unicodedata.normalize("NFKC", text)
