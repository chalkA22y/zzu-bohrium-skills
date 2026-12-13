"""Claim and evidence extraction.

Every bullet that appears on a slide is derived deterministically from a
verbatim slice of the source text. `Claim` records the exact [start, end)
half-open char offsets into `doc.text`, so page-level evidence mapping can
quote the source without re-typing any number or fact.
"""
import re

_ABBREV = re.compile(
    r"(?:\b(?:e\.g|i\.e|et al|vol|vs|Fig|fig|Eq|eq|Tab|tab|No|no|pp|cf)\b|"
    r"[A-Z]\.(?=[A-Z0-9])|"
    r"\d+\.\d+)")

_SENT_SPLIT = re.compile(
    r"(?<=[.!?;])\s+(?=[A-Z0-9\u4e00-\u9fff\"'\(\[])|"
    r"(?<=[。！？；])\s*")


class Claim:
    __slots__ = ("role", "text", "start", "end", "section", "verbatim")

    def __init__(self, role, text, start, end, section, verbatim=True):
        self.role = role
        self.text = text
        self.start = start
        self.end = end
        self.section = section
        self.verbatim = verbatim

    def to_dict(self):
        return {
            "role": self.role,
            "text": self.text,
            "source_start": self.start,
            "source_end": self.end,
            "section": self.section,
            "verbatim": self.verbatim,
        }


_ROLE_PATTERNS = {
    "question": [
        r"\b(?:we (?:ask|address|aim|study|investigate|propose|seek)|"
        r"research question|objective|goal|to (?:understand|examine|investigate|"
        r"determine|answer|test|improve|characterize)|"
        r"we (?:seek|hypothesize|target)|here we (?:address|ask|study)|"
        r"remains (?:unclear|unknown|open)|little is known|"
        r"a fundamental (?:question|challenge|gap)|"
        r"how (?:do|does|can|to)|what (?:is|are)|whether)",
    ],
    "method": [
        r"\b(?:we (?:used?|employ|appl|develop|implement|design|train|model|"
        r"conduct|perform|collect|measure|compare|evaluate|leverage|introduce|"
        r"propose)|using|based on|via |by (?:means|applying|training)|"
        r"our (?:method|approach|model|framework|pipeline)|dataset|corpus|"
        r"we (?:fine-tune|fine-tuned|pre-train|pre-trained|optimize)|"
        r"architecture|backbone|objective function|loss|hyperparameter)",
    ],
    "result": [
        r"\b(?:we (?:find|found|show|showed|observe|observed|achieve|achieved|"
        r"obtain|obtained|report|demonstrate|confirm)|results? (?:show|demonstrate|"
        r"indicate|reveal)|performance (?:of|improves|improved|increases|increased|"
        r"gains?|reduces|reduced)|outperform|state-of-the-art|SOTA|"
        r"improves? (?:by|the)|up to|accuracy of|F1|BLEU|accuracy|MAP|"
        r"reduces? (?:the|by)|outperforms?)",
    ],
    "limitation": [
        r"\b(?:limitation|limited|future work|remains (?:open|to be|a challenge)|"
        r"we (?:acknowledge|cannot|did not)|fail(?:s|ed)? to|"
        r"(?:is|are) (?:limited|out of scope|not addressed)|"
        r"caution|drawback|shortcoming|out of the scope|does not (?:address|consider|"
        r"generalize)|further work|should be (?:interpreted|considered) with)",
    ],
    "claim": [
        r"\b(?:we (?:find|show|argue|claim|conclude|hypothesize|propose|believe)|"
        r"this (?:paper|work|study) (?:proposes|presents|introduces|shows|argues)|"
        r"in this (?:paper|work), we|our (?:contribution|result|finding|key)|"
        r"key (?:contribution|finding|insight)|contribution)",
    ],
}

_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)%?")


def split_sentences(text):
    """Split text into (start, end) sentence spans (end exclusive)."""
    i = 0
    n = len(text)
    spans = []
    for m in _SENT_SPLIT.finditer(text):
        st = m.start()
        j = st
        while j > i and text[j - 1] in " \t":
            j -= 1
        sent = text[i:j].strip()
        if sent:
            spans.append((i, j))
        i = m.end()
    tail = text[i:].strip()
    if tail:
        spans.append((i, n))
    return spans


def _role_match(sentence):
    low = sentence.lower()
    scores = {}
    for role, pats in _ROLE_PATTERNS.items():
        for p in pats:
            if re.search(p, low):
                scores[role] = scores.get(role, 0) + 1
    has_num = bool(_NUM_RE.search(sentence))
    # priority among overlapping roles
    order = ("question", "method", "result", "limitation", "claim")
    best = None
    best_score = 0
    for role in order:
        s = scores.get(role, 0)
        if s > best_score:
            best, best_score = role, s
    if best is None:
        return "claim" if has_num else None
    return best


def extract_claims(doc, max_per_role=6, max_len=220):
    """Return {role: [Claim,...]} with verbatim slices.
    Figure/table captions and numeric table blocks are excluded here (they
    become chart/evidence references, not slide claims)."""
    roles = {"question": [], "method": [], "result": [], "limitation": [],
             "claim": []}
    # exclude table regions from claim extraction
    table_spans = [(t["start"], t["end"]) for t in detect_tables(doc)]
    for start, end in split_sentences(doc.text):
        if _overlaps_any_span(start, end, table_spans):
            continue
        sent = doc.text[start:end].strip()
        if len(sent) < 8 or len(sent) > 900:
            continue
        if _is_caption(sent):
            continue
        if _looks_tabular(sent):
            continue
        role = _role_match(sent)
        if role is None:
            continue
        section = doc.section_for(start)
        roles[role].append(Claim(role, sent, start, end, section))
    for role, lst in roles.items():
        lst.sort(key=lambda c: -_rank(c))
        roles[role] = lst[:max_per_role]
    return roles


def _in_any_span(pos, spans):
    for s, e in spans:
        if s <= pos < e:
            return True
    return False


def _overlaps_any_span(start, end, spans):
    if not spans:
        return False
    mid = (start + end) // 2
    if _in_any_span(mid, spans):
        return True
    # sentences that swallow a whole table (span boundaries misaligned) must
    # also be excluded: check whether any table lies inside [start,end).
    for s, e in spans:
        if start <= s and e <= end:
            return True
        if s < start < e or s < end < e:
            return True
    return False


def _looks_tabular(s):
    """A claim containing multiple '|'-delimited numeric lines is table text."""
    lines = [l for l in s.split("\n") if "|" in l]
    num_lines = [l for l in lines if len(_NUM_RE.findall(l)) >= 2]
    return len(num_lines) >= 1


def _is_caption(s):
    return bool(re.match(r"^(?:Figure|Fig\.?|Table)\s*\d+", s.strip(),
                         re.I))


def abstract_bullets(doc, n=3):
    """First n sentences of the abstract (verbatim) for the overview slide."""
    abst = doc.text[0:512]
    out = []
    for start, end in split_sentences(abst):
        s = doc.text[start:end].strip()
        if len(s) >= 20 and not _is_caption(s):
            out.append(Claim("claim", s, start, end, doc.section_for(start)))
        if len(out) >= n:
            break
    return out


def _rank(c):
    num = len(_NUM_RE.findall(c.text))
    kw = 0
    for pats in _ROLE_PATTERNS.get(c.role, []):
        kw += len(re.findall(pats, c.text.lower()))
    return num + 2 * kw


def compress_claim(claim, max_len=200):
    """Trim a verbose sentence to a slideshow-length bullet while keeping it a
    verbatim slice (head + tail join), preserving exact wording."""
    t = claim.text
    if len(t) <= max_len:
        return t, (claim.start, claim.end)
    head = t[: int(max_len * 0.65)]
    tail = t[-int(max_len * 0.3):]
    # find a cut at word boundary
    cut = max_len - len(" ... ") - len(tail)
    while cut > 0 and head[cut] not in " \t":
        cut -= 1
    head = head[:cut].rstrip()
    text = head + " ... " + tail
    # evidence span is approximate (two slices), record as list
    return text, None  # caller handles evidence


def _is_number(tok):
    try:
        float(tok.replace(",", "").replace("%", "").replace("±", ""))
        return True
    except ValueError:
        return False
    return _NUM_RE.search(tok) is not None


def detect_tables(doc, min_numbers=2, min_rows=2):
    """Find numeric table blocks (whitespace or markdown aligned). Returns
    list of {start,end,rows,section} where rows are list[str].

    A numeric run is >=min_rows consecutive lines each holding
    >=min_numbers numbers; the run backtracks one preceding header/caption
    line (e.g. "Method Latency F1") so the chart header is not lost."""
    tables = []
    lines = doc.text.split("\n")
    pos = 0
    i = 0
    run = []
    run_pos = []
    def flush():
        nonlocal run, run_pos
        if len(run) >= 2:
            table_collector(tables, doc)(run, run_pos)
        run, run_pos = [], []
    while i < len(lines):
        line = lines[i]
        nnum = len(_NUM_RE.findall(line))
        has_sep = bool(re.match(r"^\s*[\|\s]+-{2,}", line))
        if has_sep or nnum >= min_numbers:
            run.append(line)
            run_pos.append(pos)
        else:
            # A non-numeric line directly followed by a numeric start is a
            # header/caption: keep one line of pending header.
            if not run and _looks_like_header(line):
                run.append(line)
                run_pos.append(pos)
            else:
                flush()
        pos += len(line) + 1
        i += 1
    flush()
    return tables


def _looks_like_header(line):
    s = line.strip()
    if not s:
        return False
    if "|" in s:
        # markdown table header (no numbers yet, but pipes signal a table)
        return True
    # short line, not ending with sentence punctuation, few numbers
    if s[-1] in ".!?;":
        return False
    if len(s) > 90:
        return False
    if len(_NUM_RE.findall(s)) == 0:
        return True
    return False


def table_collector(tables, doc):
    def _collect(run, run_pos):
        # drop pure separator lines
        body = [(l, p) for l, p in zip(run, run_pos)
                if not re.match(r"^\s*[\|\s]+-{2,}", l)]
        if len(body) < 2:
            return
        # numeric density: at least one line with 2+ numbers among non-first
        density = sum(1 for l, _p in body
                      if len(_NUM_RE.findall(l)) >= 2)
        if density < 1:
            return
        start = body[0][1]
        end = body[-1][1] + len(body[-1][0])
        tables.append({
            "start": start, "end": end,
            "rows": [l for l, _p in body],
            "section": doc.section_for(start)})
    return _collect


def parse_table_rows(table):
    """Normalize a raw line block into header + numeric rows for charting.
    Returns (header:list, rows:list[list[str]]) or (None, None)."""
    raw = table["rows"]
    # drop separator lines
    lines = [l for l in raw if not re.match(r"^\s*[\|\s]+-{2,}", l)]
    if not lines:
        return None, None
    split_by = None
    for l in lines:
        if "|" in l and l.count("|") >= 2:
            split_by = "|"
            break
    parsed = []
    for l in lines:
        if split_by == "|":
            cells = [c.strip() for c in l.strip("|").split("|")]
        else:
            cells = re.split(r"\s{2,}", l.strip())
        parsed.append(cells)
    widths = [len(c) for c in parsed]
    if width_candidate := _mode(widths):
        parsed = [c for c in parsed if len(c) == width_candidate]
    if len(parsed) < 2:
        return None, None
    header = parsed[0]
    body = parsed[1:]
    # every body row must have at least one number
    ok_rows = []
    for row in body:
        if any(_is_number(c) for c in row):
            ok_rows.append(row)
    if not ok_rows:
        return None, None
    return header, ok_rows


def _mode(lst):
    from collections import Counter
    c = Counter(lst)
    top, cnt = c.most_common(1)[0]
    return top if cnt >= 2 else None


def extract_figure_captions(doc):
    """Find 'Figure N' / 'Fig. N' captions and 'Table N' captions for
    reference tracking (we never generate fake images)."""
    figs = []
    for m in re.finditer(
            r"(?im)^\s*(?:Figure|Fig\.?)\s*(\d+)[\.:]?\s*(.{0,160})",
            doc.text):
        figs.append({"kind": "figure", "number": m.group(1),
                     "caption": m.group(2).strip(),
                     "start": m.start(), "end": m.end()})
    for m in re.finditer(
            r"(?im)^\s*Table\s*(\d+)[\.:]?\s*(.{0,160})", doc.text):
        figs.append({"kind": "table", "number": m.group(1),
                     "caption": m.group(2).strip(),
                     "start": m.start(), "end": m.end()})
    return figs


def extract_speaker_notes(doc, headings):
    """Return verbatim abstract-like paragraphs as a talk skeleton, each
    carrying its source offsets so notes never fabricate numbers."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", doc.text) if p.strip()]
    notes = []
    seen = 0
    for p in paras:
        if len(p) > 140 and seen < 3:
            idx = doc.text.find(p)
            notes.append({"text": p[:500], "source_start": idx,
                          "source_end": idx + min(len(p), 500)})
            seen += 1
    return notes