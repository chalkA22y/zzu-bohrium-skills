"""Build a locatable index of the source material.

The index lets every slide-level claim be traced back to a page/block/line
locator (the "evidence mapping" the task demands). It records:
  * sections  : (heading, page, char_start, char_end)
  * figures   : (id "fig:N", caption, page)
  * tables    : (id "tab:N", caption, page)
  * sentences : (text, page, char_start, char_end)
  * numbers   : (literal, page)   # for the "no fabricated numbers" check
"""
import re

from . import common


_SECTION_HEADS = re.compile(
    r'^\s*((?:\d{1,2}(?:\.\d{1,2}){0,3})?\s*(?:Abstract|Introduction|Background|'
    r'Related Work|Related Works|Method|Methods|Methodology|Approach|Experiment|'
    r'Experiments|Experimental Setup|Evaluation|Results|Result|Analysis|Discussion|'
    r'Conclusion|Conclusions|Conclusion and Future Work|Limitations?|Limitation|'
    r'Future Work|References|Bibliography|Acknowledg|Appendix|Appendices|Summary|'
    r'Overview|Dataset|Data|Setup|Baselines?|Ablation|Case Study|Case Studies)'
    r'[\s:\.\u4e00-\u9fff]*)\s*$',
    re.IGNORECASE)

_NUMERIC_HEAD = re.compile(r'^\s*(\d{1,2}(?:\.\d{1,2}){0,3})\s+[A-Z\u4e00-\u9fff]')

_FIG_RE = re.compile(r'\b(?:Figure|Fig\.?)\s*(\d+)\b', re.IGNORECASE)
_TAB_RE = re.compile(r'\b(?:Table|Tab\.?)\s*(\d+)\b', re.IGNORECASE)

_SENT_SPLIT = re.compile(r'(?<=[.!?;\u3002\uff01\uff1f\uff1b])\s+')


def _pages_of(doc):
    return doc.get("pages") or []


def _strip_figrefs(s):
    # remove leading "Figure 1." / "Fig. 1:" markers so captions dedupe cleanly
    return re.sub(r'^\s*(?:Figure|Fig\.?)\s*\d+[\.\:\s]*', '', s, flags=re.IGNORECASE)


def build_index(material):
    """material is the result of ingest.extract_material."""
    docs = material["documents"]
    sections = []
    figures = []
    tables = []
    sentences = []
    numbers = []

    full_norm = common.norm(material["full_text"])
    # per-page normalized offsets for locator mapping
    page_offsets = []  # list of (doc_idx, page_idx, global_start_norm, global_end_norm)
    running = 0
    for di, d in enumerate(docs):
        pages = _pages_of(d)
        for pi, ptxt in enumerate(pages):
            pn = common.norm(ptxt)
            page_offsets.append((di, pi, running, running + len(pn)))
            running += len(pn) + 1  # +1 for the join newline

    def loc_for(global_norm_start):
        for di, pi, s, e in page_offsets:
            if s <= global_norm_start < e:
                return {"document": docs[di].get("path", ""),
                        "page": pi + 1, "char_start": global_norm_start - s}
        return {"document": "", "page": None, "char_start": 0}

    # ---- iterate pages to locate sections / figures / tables / sentences ----
    # `gpos` is a global running char offset over the normalized text; sections
    # and sentences that share a single "page" (e.g. inline/txt material) can
    # thus be ordered correctly in the skeleton.
    gpos = 0
    for di, d in enumerate(docs):
        pages = _pages_of(d)
        for pi, ptxt in enumerate(pages):
            pn = common.norm(ptxt)
            base = gpos
            lines = ptxt.splitlines()

            # figure/table captions: a line starting with the marker
            line_join = " ".join(lines)
            for m in _FIG_RE.finditer(line_join):
                caption = _strip_figrefs(line_join[m.end():m.end() + 160].strip())
                moff = pn.find(common.norm(m.group(0)))
                figures.append({
                    "id": "fig:%s" % m.group(1), "number": m.group(1),
                    "caption": caption[:200], "page": pi + 1,
                    "document": d.get("path", ""),
                    "gpos": base + (moff if moff >= 0 else 0),
                })
            for m in _TAB_RE.finditer(line_join):
                caption = _strip_figrefs(line_join[m.end():m.end() + 160].strip())
                moff = pn.find(common.norm(m.group(0)))
                tables.append({
                    "id": "tab:%s" % m.group(1), "number": m.group(1),
                    "caption": caption[:200], "page": pi + 1,
                    "document": d.get("path", ""),
                    "gpos": base + (moff if moff >= 0 else 0),
                })

            # sections (with global position)
            for ln in lines:
                s = ln.strip()
                if not s or len(s) > 90:
                    continue
                if _SECTION_HEADS.match(s) or (
                        _NUMERIC_HEAD.match(s) and len(s) < 90 and
                        not s.endswith(('.', ',', ';'))):
                    off = pn.find(common.norm(s))
                    sections.append({"heading": s, "page": pi + 1,
                                     "document": d.get("path", ""),
                                     "gpos": base + (off if off >= 0 else 0)})

            # sentences (with global position)
            cursor = 0
            for sen in _SENT_SPLIT.split(ptxt):
                sen = sen.strip()
                if 5 < len(sen) < 2000:
                    off = pn.find(common.norm(sen), cursor if cursor < len(pn) else 0)
                    if off < 0:
                        off = pn.find(common.norm(sen))
                    sentences.append({"text": sen, "page": pi + 1,
                                      "document": d.get("path", ""),
                                      "gpos": base + (off if off >= 0 else 0)})
                    if off >= 0:
                        cursor = off + len(common.norm(sen))

            gpos += len(pn) + 1

    # ---- numbers (metric-like only, to avoid noise from years/small ints) ----
    num_re = re.compile(
        r'(?<![\w])(\d{1,3}(?:,\d{3})*(?:\.\d+)?)\s*%'
        r'|(?<![\w])(\d+\.\d{2,})(?![\w])'
        r'|(?<![\w])(\d+(?:\.\d+)?)\s*[x\u00d7\u00d7]\b'
    )
    for m in num_re.finditer(material["full_text"]):
        g = next((g for g in m.groups() if g is not None), None)
        if g:
            numbers.append({"value": g, "literal": m.group(0),
                            "locator": loc_for(m.start())})

    return {
        "sections": sections,
        "figures": figures,
        "tables": tables,
        "sentences": sentences,
        "numbers": numbers,
        "page_count": max((len(_pages_of(d)) for d in docs), default=0),
    }


def find_quote(quote, material):
    """Locate a normalized quote in the material. Returns locator dict or None."""
    q = common.norm(quote)
    if not q:
        return None
    docs = material["documents"]
    for di, d in enumerate(docs):
        pages = _pages_of(d)
        for pi, ptxt in enumerate(pages):
            pn = common.norm(ptxt)
            idx = pn.find(q)
            if idx >= 0:
                return {"document": d.get("path", ""), "page": pi + 1,
                        "char_start": idx, "quote": quote, "match": "verbatim"}
    # fallback: full text
    fn = common.norm(material["full_text"])
    idx = fn.find(q)
    if idx >= 0:
        return {"document": "(full text)", "page": None,
                "char_start": idx, "quote": quote, "match": "verbatim"}
    return None


def fuzzy_find(quote, index, threshold=0.85):
    """Return best matching sentence + ratio for a quote that is not verbatim.

    Used to downgrade (not reject) a quote that is close-but-not-verbatim, so
    paraphrase is flagged honestly instead of silently accepted.
    """
    from difflib import SequenceMatcher
    q = common.norm(quote)
    if not q:
        return None, 0.0
    best = None
    best_r = 0.0
    for sen in index.get("sentences", []):
        r = SequenceMatcher(None, q, common.norm(sen["text"])).ratio()
        if r > best_r:
            best_r = r
            best = sen
    if best is not None and best_r >= threshold:
        return {"document": best.get("document", ""),
                "page": best.get("page"), "char_start": 0,
                "quote": quote, "match": "fuzzy-sentence/%.2f" % best_r}, best_r
    return best, best_r