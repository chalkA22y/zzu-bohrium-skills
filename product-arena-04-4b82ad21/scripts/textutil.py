"""Text utilities for the intro-related-work skill.

Pure standard library. All functions are deterministic.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Dict, Iterable, List, Sequence, Tuple

STOPWORDS = set(
    """a an and are as at be been being but by can could did do does doing for from had has have
    having he her here hers him his how i if in into is it its itself may me might more most must my
    no nor not of off on once only or other our ours out over own same she should so some such than
    that the their theirs them then there these they this those through to too under until up very
    was we were what when where which while who whom why will with would you your yours also using
    used use based approach method methods result results paper study propose proposed show shows
    however therefore thus moreover furthermore including include includes given via within across
    between among during each both few many much several such per et al eq fig figure table section
    """.split()
)

CJK_RE = re.compile(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]")
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_\-']+|\d+(?:\.\d+)?")
SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z0-9\u3400-\u9fff])|\n{2,}")


def is_cjk(text: str) -> bool:
    if not text:
        return False
    cjk = len(CJK_RE.findall(text))
    letters = len(re.findall(r"[A-Za-z]", text))
    return cjk > max(2, letters * 0.15)


def normalize_ws(text: str) -> str:
    if text is None:
        return ""
    text = str(text).replace("\u00ad", "").replace("\u200b", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    return text.strip()


def tokens(text: str) -> List[str]:
    if not text:
        return []
    out = []
    for tok in TOKEN_RE.findall(text.lower()):
        tok = tok.strip("'-")
        if len(tok) < 2 and not tok.isdigit():
            continue
        if tok in STOPWORDS:
            continue
        out.append(tok)
    if is_cjk(text):
        out.extend(list(CJK_RE.findall(text)))
    return out


def stem(tok: str) -> str:
    # very light, deterministic suffix stripping
    for suf in ("ization", "ational", "fulness", "ousness", "iveness", "ations", "ation",
                "ments", "ment", "ingly", "edly", "ies", "ing", "ers", "er", "ed", "es", "s"):
        if len(tok) > len(suf) + 3 and tok.endswith(suf):
            return tok[: -len(suf)]
    return tok


def key_tokens(text: str) -> List[str]:
    return [stem(t) for t in tokens(text)]


def split_sentences(text: str, max_len: int = 600) -> List[str]:
    text = normalize_ws(text)
    if not text:
        return []
    raw = [s.strip() for s in SENT_SPLIT_RE.split(text) if s and s.strip()]
    out: List[str] = []
    for s in raw:
        if len(s) <= max_len:
            out.append(s)
        else:
            # split overly long sentences on ; and ,
            parts = re.split(r"(?<=[;；,，])\s+", s)
            buf = ""
            for p in parts:
                if len(buf) + len(p) + 1 <= max_len:
                    buf = (buf + " " + p).strip()
                else:
                    if buf:
                        out.append(buf)
                    buf = p
            if buf:
                out.append(buf)
    return out


def words_lower(text: str) -> List[str]:
    return [t for t in TOKEN_RE.findall((text or "").lower())]


def jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def cosine_sets(a: Iterable[str], b: Iterable[str]) -> float:
    ca, cb = Counter(a), Counter(b)
    if not ca or not cb:
        return 0.0
    common = set(ca) & set(cb)
    num = sum(ca[k] * cb[k] for k in common)
    na = math.sqrt(sum(v * v for v in ca.values()))
    nb = math.sqrt(sum(v * v for v in cb.values()))
    return num / (na * nb) if na and nb else 0.0


def similarity(a: str, b: str) -> float:
    ta, tb = key_tokens(a), key_tokens(b)
    if not ta or not tb:
        return 0.0
    return max(jaccard(ta, tb), 0.6 * cosine_sets(ta, tb))


def top_keywords(texts: Sequence[str], limit: int = 10) -> List[Tuple[str, int]]:
    counter: Counter = Counter()
    for t in texts:
        counter.update(key_tokens(t))
    return counter.most_common(limit)


def first_informative_sentence(text: str, min_len: int = 40) -> str:
    for s in split_sentences(text):
        if len(s) >= min_len:
            return s
    ss = split_sentences(text)
    return ss[0] if ss else ""


def shorten(text: str, limit: int = 320) -> str:
    text = normalize_ws(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:") + " ..."


LIMITATION_MARKERS = [
    "limitation", "limited", "only", "cannot", "can not", "fail", "fails", "failing",
    "lack", "lacks", "lacking", "absent", "no ", "not ", "however", "but ", "yet ",
    "remains", "unresolved", "restrict", "constrain", "shortcoming", "drawback",
    "future work", "further", "insufficient", "unclear", "unknown", "expensive",
    "问题", "不足", "局限", "挑战", "尚未", "无法", "缺乏", "难以", "有待", "瓶颈",
]

PROBLEM_MARKERS = [
    "challenge", "problem", "difficult", "critical", "need", "requires", "demand",
    "bottleneck", "gap", "open question", "risk", "cost", "scale", "accurate",
    "robust", "efficient", "interpret", "generaliz", "sparse", "noise", "scarce",
    "问题", "挑战", "需求", "困难", "瓶颈", "关键", "准确", "鲁棒", "泛化", "稀缺", "噪声",
]

CONTRIBUTION_MARKERS = [
    "we propose", "we present", "we introduce", "we develop", "we design", "we show",
    "we demonstrate", "we contribute", "our contribution", "this paper", "this work",
    "we build", "we formulate", "we release", "we provide", "本文", "我们", "提出", "贡献",
    "设计了", "构建了", "证明了", "验证了",
]


def has_any(text: str, markers: Sequence[str]) -> bool:
    low = (text or "").lower()
    return any(m in low for m in markers)


def sentence_score(sentence: str, task_terms: Sequence[str], position: int, total: int) -> float:
    low = sentence.lower()
    score = 0.0
    if has_any(low, PROBLEM_MARKERS):
        score += 2.0
    if has_any(low, LIMITATION_MARKERS):
        score += 1.0
    for term in task_terms:
        if term and term in low:
            score += 0.6
    if position < max(2, total // 4):
        score += 0.8
    length = len(sentence)
    if 60 <= length <= 320:
        score += 0.5
    elif length < 30:
        score -= 0.7
    if re.search(r"\[[0-9,\-\s]+\]|\([A-Z][A-Za-z]+.*?,\s*(19|20)\d{2}\)", sentence):
        score += 0.4
    return score


def dedupe_keep_order(items: Sequence[str]) -> List[str]:
    seen = set()
    out = []
    for it in items:
        k = normalize_ws(it).lower()
        if k and k not in seen:
            seen.add(k)
            out.append(it)
    return out


def safe_str(x) -> str:
    if x is None:
        return ""
    if isinstance(x, str):
        return x
    if isinstance(x, (list, tuple)):
        return "; ".join(safe_str(i) for i in x if i is not None)
    if isinstance(x, dict):
        return "; ".join(f"{k}: {safe_str(v)}" for k, v in x.items() if v is not None)
    return str(x)
