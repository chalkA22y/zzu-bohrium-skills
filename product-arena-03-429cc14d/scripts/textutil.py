"""Text utilities: normalization, tokenization, similarity, sentence splitting.

Stdlib only. Deterministic: no randomness, no wall-clock in results.
"""
import re
import unicodedata
import difflib
import hashlib

_WS = re.compile(r"\s+")
_BRACKETS = re.compile(r"[\[\]{}<>()（）【】《》「」『』\"'“”‘’]")
_PUNCT = re.compile(r"[!-/:-@\[-`{-~，。；：、！？…—·•　]+")
_CJK = re.compile(r"[\u3400-\u9fff]")
_LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z0-9\-]+")
_CJK_RUN = re.compile(r"[\u3400-\u9fff]+")
_YEAR = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.I)

EN_STOP = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "been", "into", "than", "then", "they", "their",
    "there", "these", "those", "which", "while", "such", "also", "more", "most",
    "can", "may", "not", "but", "our", "its", "use", "used", "using", "based",
    "study", "results", "show", "shown", "between", "among", "within", "about",
    "we", "you", "it", "as", "in", "on", "of", "to", "by", "is", "be", "or",
}
ZH_STOP = set("的了和与及在是有为对从到等这那个们中上下也并可而被将就都还会能及其")


def sha256_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def fullwidth_to_halfwidth(s):
    out = []
    for ch in s:
        code = ord(ch)
        if code == 0x3000:
            out.append(" ")
        elif 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        else:
            out.append(ch)
    return "".join(out)


def norm_ws(s):
    return _WS.sub(" ", s or "").strip()


def normalize_title(s):
    s = fullwidth_to_halfwidth(s or "").lower()
    s = _BRACKETS.sub(" ", s)
    s = _PUNCT.sub(" ", s)
    s = _WS.sub(" ", s).strip()
    return s


def strip_punct(s):
    s = (s or "").strip()
    s = re.sub(r"^[\s\-–—*•\d\.\)\(\[\]（）、，,;；:：]+", "", s)
    return s.strip()


def normalize_doi(doi):
    if not doi:
        return ""
    d = doi.strip()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d, flags=re.I)
    d = re.sub(r"^doi:\s*", "", d, flags=re.I)
    return d.strip().strip(".").lower()


def doi_is_valid(doi):
    return bool(re.fullmatch(r"10\.\d{4,9}/\S+", normalize_doi(doi)))


BILINGUAL = {
    "蛋白质": "protein", "结构": "structure", "预测": "prediction",
    "深度学习": "deep learning", "机器学习": "machine learning",
    "神经网络": "neural network", "残差": "residual", "网络": "network",
    "注意力": "attention", "模型": "model", "图像": "image",
    "识别": "recognition", "气候": "climate", "折叠": "folding",
    "序列": "sequence", "基因": "gene", "表达": "expression",
    "算法": "algorithm", "训练": "training", "数据": "data",
    "分析": "analysis", "方法": "method", "结果": "result",
    "性能": "performance", "准确": "accuracy", "精度": "accuracy",
    "分子": "molecule", "细胞": "cell", "药物": "drug", "疾病": "disease",
    "温度": "temperature", "海洋": "ocean", "大气": "atmosphere",
    "实验": "experiment", "误差": "error", "优化": "optimization",
    "特征": "feature", "分类": "classification", "回归": "regression",
    "学习": "learning", "深度": "depth", "语言": "language",
    "自然": "natural", "处理": "processing", "机器": "machine",
    "强化": "reinforcement", "视觉": "vision", "文本": "text",
    "气候": "climate", "科学": "science", "研究": "research",
}


def tokenize(s):
    """Return a set of content tokens. CJK uses chars+bigrams, Latin uses words.

    A small bilingual glossary adds cross-language equivalents so Chinese claims
    can match English titles/abstracts (and vice versa) deterministically.
    """
    s = fullwidth_to_halfwidth(s or "").lower()
    toks = set()
    for w in _LATIN_WORD.findall(s):
        if len(w) >= 2 and w not in EN_STOP:
            toks.add(w)
    for run in _CJK_RUN.findall(s):
        chars = [c for c in run if c not in ZH_STOP]
        for c in chars:
            toks.add(c)
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg[0] not in ZH_STOP and bg[1] not in ZH_STOP:
                toks.add(bg)
    for zh, en in BILINGUAL.items():
        if zh in s:
            for w in en.split():
                if w not in EN_STOP:
                    toks.add(w)
    en_words = set(_LATIN_WORD.findall(s))
    for zh, en in BILINGUAL.items():
        if any(w in en_words for w in en.split()):
            for c in zh:
                if c not in ZH_STOP:
                    toks.add(c)
            for i in range(len(zh) - 1):
                bg = zh[i:i + 2]
                if bg[0] not in ZH_STOP and bg[1] not in ZH_STOP:
                    toks.add(bg)
    return toks


def overlap(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def seq_ratio(a, b):
    a = normalize_title(a)
    b = normalize_title(b)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def title_similarity(a, b):
    return seq_ratio(a, b)


def shared_terms(a_tokens, b_tokens, limit=8):
    common = sorted(a_tokens & b_tokens, key=lambda x: (-len(x), x))
    return common[:limit]


def has_cjk(s):
    return bool(_CJK.search(s or ""))


def cjk_ratio(s):
    s = s or ""
    if not s:
        return 0.0
    return len(_CJK.findall(s)) / max(1, len(s))


def find_years(s):
    return _YEAR.findall(s or "")


def find_dois(s):
    return [normalize_doi(d) for d in _DOI.findall(s or "")]


_TERM = re.compile(r"([.!?。！？]+[\"'”’）)\]]*)")
_ABBREV = {"e.g", "i.e", "et al", "vs", "fig", "figs", "no", "dr", "prof", "etc", "approx"}


def sentence_split(paragraph):
    """Split a paragraph into sentences, keeping terminal punctuation.

    Returns list of dicts {text, start, end, body}. Offsets are into paragraph.
    Handles CJK terminators and common English abbreviations defensively.
    """
    if not paragraph:
        return []
    spans = []
    start = 0
    for m in _TERM.finditer(paragraph):
        end = m.end()
        body = paragraph[start:m.start()].strip()
        tail_word = re.split(r"[\s(]", body.lower())[-1] if body else ""
        if tail_word in _ABBREV:
            continue
        chunk = paragraph[start:end]
        if chunk.strip():
            spans.append({"text": chunk, "start": start, "end": end,
                          "body": body})
        start = end
    if start < len(paragraph) and paragraph[start:].strip():
        spans.append({"text": paragraph[start:], "start": start,
                      "end": len(paragraph), "body": paragraph[start:].strip()})
    return spans
