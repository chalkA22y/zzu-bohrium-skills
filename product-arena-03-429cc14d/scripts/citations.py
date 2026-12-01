"""Manuscript citation handling: resolve existing markers, insert citations at the
right sentence, then renumber globally so text and reference list stay in sync."""
import re

from textutil import (
    tokenize, overlap, jaccard, seq_ratio, normalize_title, find_years, has_cjk,
    find_dois, normalize_doi,
)
from styles import intext_marker, format_numeric_marker, _short_author
import xrefs

TOKEN = "\x00{}\x01"
REF_HEAD = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:[0-9]{1,2}[\.\s、]*)?"
    r"(参考\s*文献|references?|bibliography|文献目录|引用文献)"
    r"\s*(?:[（(][^）)]*[）)]|[:：])?\s*(?:references?|bibliography)?\s*$",
    re.I)
HEADING_LINE = re.compile(r"^\s*#{1,6}\s+")
REF_LINE = re.compile(r"^\s*\[\d+\]\s+\S|^\s*\d+[\.\)]\s+[A-Z\u4e00-\u9fff]")
NUM_RE = re.compile(r"\[\s*(\d{1,3}(?:\s*[-,，–]\s*\d{1,3})*)\s*\]")
FOOTNOTE_RE = re.compile(r"\[\^\s*(\d+)\s*\]")
AY_RE = re.compile(r"[\(（]\s*([^()（）]{1,80}?)\s*[,，]\s*((?:19|20)\d{2}[a-z]?)\s*[\)）]")

PH_PATTERNS = [
    re.compile(r"\[@([^\]]+)\]"),
    re.compile(r"\{\{\s*cite\s*:\s*([^}]+)\}\}", re.I),
    re.compile(r"\{cite\s*:\s*([^}]+)\}", re.I),
    re.compile(r"\[(?:CITE|cite)\s*:\s*([^\]]+)\]"),
    re.compile(r"\\cite\{([^}]+)\}"),
    re.compile(r"<ref\s+key=[\"']([^\"']+)[\"']\s*/?>", re.I),
]

CLAIM_WORDS = re.compile(
    r"表明|显示|发现|证明|提出|认为|指出|报道|揭示|证实|说明|推测|估计|指出|"
    r"significantly|demonstrat|suggest|indicat|propos|found|show|report|reveal|"
    r"observ|conclud|argue|imply|evidence|associated|increas|decreas|higher|lower",
    re.I)
STAT_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|％|倍|万|亿|million|billion)|\bp\s*[<=>]\s*0?\.\d+|r\s*=", re.I)

AUTO_MIN_SCORE = 0.26
AUTO_MIN_SHARED = 2
# below the auto-insert bar but above this floor a candidate exists: flag it for
# review instead of declaring the claim unsupported. needs_source_unmatched is
# reserved for claims with no plausible candidate at all.
WEAK_SOURCE_FLOOR = 0.12


def _resolve_key(key, alias, canonical_ids):
    k = key.strip().strip("@").strip()
    if not k:
        return None
    if k in alias:
        return alias[k]
    if k.lower() in alias:
        return alias[k.lower()]
    if k in canonical_ids:
        return k
    return None


def _split_keys(payload):
    parts = re.split(r"[;,，；]", payload)
    out = []
    for p in parts:
        p = p.strip().strip("@").strip()
        if p:
            out.append(p)
    return out


def _num_marker_ids(payload, index_alias, alias):
    nums = []
    for chunk in re.split(r"[,，]", payload):
        chunk = chunk.strip()
        m = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", chunk)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b and b - a <= 200:
                nums.extend(range(a, b + 1))
        elif chunk.isdigit():
            nums.append(int(chunk))
    ids, unresolved = [], []
    for n in nums:
        cid = index_alias.get(n - 1)
        if cid is None:
            cid = alias.get(str(n))
        if cid:
            ids.append(cid)
        else:
            unresolved.append(n)
    return list(dict.fromkeys(ids)), unresolved, nums


def _entry_text(entry):
    return " ".join([entry.get("title") or "", entry.get("abstract") or "",
                     " ".join(entry.get("keywords") or []),
                     entry.get("journal") or "", entry.get("booktitle") or ""])


def _match_score(sentence, entry):
    st = tokenize(sentence)
    et = tokenize(_entry_text(entry))
    if not st or not et:
        return 0.0, {}
    ov = overlap(st, et)
    jac = jaccard(st, et)
    seq = seq_ratio(sentence, entry.get("title") or "")
    title_norm = normalize_title(entry.get("title"))
    body_norm = normalize_title(sentence)
    title_in = bool(title_norm and len(title_norm) >= 8 and title_norm in body_norm)
    sent_low = sentence.lower()
    kw_hits = []
    for k in entry.get("keywords") or []:
        k = (k or "").strip()
        if len(k) < 3:
            continue
        if k.lower() in sent_low or normalize_title(k) in body_norm:
            kw_hits.append(k)
    author_mention = False
    for a in entry.get("authors") or []:
        fam = (a.get("family") or "").strip()
        if len(fam) >= 2 and fam.lower() in sentence.lower():
            author_mention = True
            break
    year_match = bool(entry.get("year") and entry["year"] in find_years(sentence))
    score = 0.55 * ov + 0.20 * jac + 0.15 * seq
    if title_in:
        score += 0.35
    if author_mention:
        score += 0.20
    if year_match:
        score += 0.05
    if kw_hits:
        score += min(0.30, 0.10 * len(kw_hits))
    score = min(score, 1.0)
    basis = {
        "token_overlap": round(ov, 4),
        "jaccard": round(jac, 4),
        "title_seq_ratio": round(seq, 4),
        "title_in_sentence": title_in,
        "author_mentioned": author_mention,
        "year_match": year_match,
        "keyword_hits": kw_hits,
        "shared_terms": sorted(st & et, key=lambda x: (-len(x), x))[:8],
    }
    return score, basis


def _best_match(sentence, canonical):
    best, best_score, best_basis = None, 0.0, {}
    for e in canonical:
        s, b = _match_score(sentence, e)
        if s > best_score:
            best, best_score, best_basis = e, s, b
    return best, best_score, best_basis


def _looks_like_claim(body):
    if len(body) < 12:
        return False
    if HEADING_LINE.match(body.strip()):
        return False
    signal = bool(CLAIM_WORDS.search(body)) or bool(STAT_RE.search(body))
    return signal


def _terminal_split(work):
    m = re.search(r"([.!?。！？]+[\"'”’）)\]]*)(\s*)$", work)
    if m:
        return work[:m.start()], m.group(1) + m.group(2)
    return work, ""


def _author_year_candidates(match, canonical):
    name_part, year = match.group(1), match.group(2)
    y = re.match(r"((?:19|20)\d{2})", year).group(1)
    name_low = name_part.lower()
    cands = []
    for e in canonical:
        if (e.get("year") or "") != y:
            continue
        for a in e.get("authors") or []:
            fam = (a.get("family") or "").strip().lower()
            if fam and len(fam) >= 2 and fam in name_low:
                cands.append(e)
                break
    return cands


def _resolve_author_year(match, canonical):
    cands = _author_year_candidates(match, canonical)
    if len(cands) == 1:
        return cands[0]["id"]
    return None


def _source_keys(src):
    if isinstance(src, (list, tuple)):
        keys = []
        for x in src:
            keys.extend(_source_keys(x))
        return keys
    if src is None:
        return []
    return [k for k in (p.strip().strip("@").strip() for p in
                        re.split(r"[;,，；]", str(src))) if k]


def _build_claims_index(claims):
    idx = []
    for c in claims or []:
        sent = (c.get("text") or "").strip()
        if sent:
            idx.append({"text": sent, "source": c.get("source"),
                        "norm": normalize_title(sent)})
    return idx


def _claim_source_for(sentence, claims_index, alias, canonical_ids):
    """Return (list_of_source_ids, match_ratio) for an explicit claim request."""
    if not claims_index:
        return [], 0.0
    sn = normalize_title(sentence)
    best, best_r = None, 0.0
    for c in claims_index:
        r = seq_ratio(sn, c["norm"])
        # tolerate re-wrapping / minor edits when the claim text is embedded
        if len(c["norm"]) >= 10 and (c["norm"] in sn or sn in c["norm"]):
            r = 1.0
        if r > best_r:
            best, best_r = c, r
    if best and best_r >= 0.75:
        cids = []
        for k in _source_keys(best.get("source")):
            cid = _resolve_key(k, alias, canonical_ids)
            if cid and cid not in cids:
                cids.append(cid)
        if cids:
            return cids, round(best_r, 3)
    return [], 0.0


def _safe_for_auto_match(e):
    """Do not auto-attach a claim to a record that already looks fabricated."""
    from textutil import doi_is_valid
    if e.get("doi") and not doi_is_valid(e["doi"]):
        return False
    if not e.get("authors") and not e.get("year"):
        return False
    return True


_NUMREF = re.compile(r"^\s*\[(\d+)\]\s+(.+)")
_NUMREF_DOT = re.compile(r"^\s*(\d{1,3})[\.\)]\s+(.+)")


def _manuscript_ref_index(ref_lines, canonical):
    """Map manuscript reference-list number -> canonical id.

    A numeric citation ``[n]`` normally indexes the manuscript's own reference
    list, which need not match the input bibliography order. When that list is
    present we match each numbered entry to a canonical record by DOI or title;
    unresolved numbers fall back to the input-index mapping.
    """
    mapping = {}
    for line in ref_lines:
        m = _NUMREF.match(line) or _NUMREF_DOT.match(line)
        if not m:
            continue
        n = int(m.group(1))
        text = m.group(2).strip()
        nt = normalize_title(text)
        dois = set(find_dois(text))
        hit = None
        for e in canonical:
            ed = normalize_doi(e.get("doi"))
            if ed and ed in dois:
                hit = e
                break
        if hit is None:
            for e in canonical:
                tn = normalize_title(e.get("title"))
                if tn and len(tn) >= 8 and tn in nt:
                    hit = e
                    break
        if hit is not None:
            mapping[n] = hit["id"]
    return mapping


def process_manuscript(text, canonical, alias, index_alias, style, claims=None):
    canonical_ids = {e["id"] for e in canonical}
    by_id = {e["id"]: e for e in canonical}
    match_pool = [e for e in canonical if _safe_for_auto_match(e)] or canonical
    claims_index = _build_claims_index(claims)

    lines = text.split("\n")
    ref_start = None
    for i, ln in enumerate(lines):
        if REF_HEAD.match(ln):
            ref_start = i
            break
    # Find where the reference list ends. Any trailing section (e.g. an
    # appendix placed after the references) must be preserved, not discarded.
    ref_end = None
    if ref_start is not None:
        for j in range(ref_start + 1, len(lines)):
            if HEADING_LINE.match(lines[j]) and not REF_HEAD.match(lines[j]):
                ref_end = j
                break
    body_lines = lines[:ref_start] if ref_start is not None else lines
    ref_heading = lines[ref_start].strip() if ref_start is not None else None
    tail_lines = lines[ref_end:] if ref_end is not None else []
    ref_section_lines = (lines[ref_start + 1:ref_end]
                         if ref_start is not None else [])
    # numeric citations index the manuscript's own list when one is present
    num_index_alias = dict(index_alias)
    ms_ref_map = {}
    if ref_start is not None:
        ms_ref_map = _manuscript_ref_index(ref_section_lines, canonical)
        for n, cid in ms_ref_map.items():
            num_index_alias[n - 1] = cid

    sentences = []   # records with tokens
    flags = []
    cit_records = []
    tok_counter = [0]

    def make_tok(ids, origin, meta):
        idx = tok_counter[0]
        tok_counter[0] += 1
        return idx, ids, origin, meta

    for p_idx, line in enumerate(body_lines):
        if not line.strip():
            sentences.append({"para": p_idx, "kind": "blank", "work": line, "tokens": {}})
            continue
        # A REF_LINE-looking line is only treated as a reference entry when the
        # manuscript has no explicit reference heading (otherwise reference
        # entries live after ref_start and a body paragraph may legitimately
        # begin with "[n]" or "1. ..."; such a line must not be dropped).
        ref_like = ref_start is None and bool(REF_LINE.match(line))
        is_heading = (REF_HEAD.match(line) or HEADING_LINE.match(line)
                      or ref_like or xrefs.is_label_only(line))
        if is_heading:
            # section headings, labels and reference-list lines are preserved
            # verbatim and never cited.
            sentences.append({"para": p_idx, "kind": "heading", "work": line, "tokens": {}})
            continue
        # Figure/table/equation captions are processed for EXISTING citation
        # markers (so [n] inside a caption is renumbered with the rest) but are
        # never auto-cited: no source is inserted into a caption.
        is_caption = xrefs.is_definition_line(line)
        work = line
        tokens = {}
        # placeholders
        for pat in PH_PATTERNS:
            def repl_ph(m):
                keys = _split_keys(m.group(1))
                ids = [cid for cid in (_resolve_key(k, alias, canonical_ids) for k in keys) if cid]
                unresolved = [k for k in keys if not _resolve_key(k, alias, canonical_ids)]
                if not ids:
                    flags.append({"type": "unresolved_placeholder",
                                  "keys": keys, "para": p_idx, "context": line[:120]})
                    return m.group(0)
                idx, _, origin, meta = make_tok(ids, "existing_placeholder",
                                                {"keys": keys, "unresolved_keys": unresolved})
                tokens[idx] = (ids, origin, meta)
                return TOKEN.format(idx)
            work = pat.sub(repl_ph, work)
        # numeric citations
        def repl_num(m):
            ids, unresolved, nums = _num_marker_ids(m.group(1), num_index_alias, alias)
            if not ids:
                # every number is unresolvable (out of range or no alias):
                # a numbering conflict / dangling citation must be flagged, not
                # silently left in the text.
                if nums:
                    flags.append({"type": "dangling_numeric_citation",
                                  "numbers": nums, "para": p_idx, "context": line[:120]})
                return m.group(0)
            if unresolved:
                # some numbers resolved, some did not (e.g. [1,9]): flag the rest
                flags.append({"type": "dangling_numeric_citation",
                              "numbers": unresolved, "para": p_idx, "context": line[:120]})
            idx, _, origin, meta = make_tok(ids, "existing_numeric",
                                            {"numbers": nums, "unresolved_numbers": unresolved})
            tokens[idx] = (ids, origin, meta)
            return TOKEN.format(idx)
        if style == "footnote":
            # normalize existing footnote markers to numeric so the shared
            # resolver can map them, then render them back as [^n].
            work = FOOTNOTE_RE.sub(lambda mm: "[" + mm.group(1) + "]", work)
        work = NUM_RE.sub(repl_num, work)
        # author-year existing citations
        def repl_ay(m):
            cands = _author_year_candidates(m, canonical)
            if len(cands) > 1:
                # ambiguity must be surfaced, not guessed or silently dropped
                flags.append({"type": "ambiguous_author_year",
                              "matched": m.group(0), "para": p_idx,
                              "candidates": [e["id"] for e in cands]})
                return m.group(0)
            if not cands:
                return m.group(0)
            cid = cands[0]["id"]
            idx, _, origin, meta = make_tok([cid], "existing_author_year",
                                            {"matched": m.group(0)})
            tokens[idx] = ([cid], origin, meta)
            return TOKEN.format(idx)
        work = AY_RE.sub(repl_ay, work)

        # split into sentences (on original punctuation; tokens contain no terminals)
        from textutil import sentence_split
        spans = sentence_split(work) or [{"text": work, "body": work, "start": 0, "end": len(work)}]
        # sentence_split on work is fine because tokens have no sentence punctuation
        for s_idx, sp in enumerate(spans):
            sent_text = sp["text"]
            body = re.sub(r"\x00\d+\x01", "", sp.get("body", sent_text))
            existing = re.findall(r"\x00(\d+)\x01", sent_text)
            has_existing = bool(existing)
            is_claim = _looks_like_claim(body) and not is_caption
            substantive = (len(body.strip()) >= 12 and not HEADING_LINE.match(body.strip())
                           and not is_caption)
            auto_ids, auto_score, auto_basis, auto_origin = [], 0.0, {}, None
            claim_cids, claim_conf = _claim_source_for(body, claims_index, alias, canonical_ids)
            if claim_cids and not has_existing and not is_caption:
                auto_ids, auto_score, auto_origin = claim_cids, claim_conf, "explicit_claim"
                auto_basis = {"claim_match_ratio": claim_conf}
            elif not has_existing and substantive:
                best, score, basis = _best_match(body, match_pool)
                strong = score >= AUTO_MIN_SCORE and (
                    len(basis.get("shared_terms", [])) >= AUTO_MIN_SHARED
                    or basis.get("title_in_sentence") or basis.get("author_mentioned")
                    or (is_claim and score >= AUTO_MIN_SCORE * 1.3))
                if best and strong:
                    auto_ids, auto_score, auto_basis = [best["id"]], score, basis
                    auto_origin = "auto_match"
                elif is_claim:
                    # Only call a claim "unmatched" when there is no plausible
                    # candidate at all. When a plausible but sub-threshold
                    # candidate exists, record it for review (the work was done,
                    # it is not being deferred to an escape hatch).
                    flag = {"para": p_idx, "sentence": s_idx, "text": body[:160],
                            "best_candidate": best["id"] if best else None,
                            "best_score": round(score, 3)}
                    if best and score >= WEAK_SOURCE_FLOOR:
                        flag["type"] = "needs_source_review"
                        flag["candidate_basis"] = basis
                    else:
                        flag["type"] = "needs_source_unmatched"
                    flags.append(flag)
            need_cite_unmatched = (is_claim and not has_existing and not auto_ids)
            if auto_ids:
                base, tail = _terminal_split(sent_text)
                joiner = "" if has_cjk(base[-1:]) or not base else " "
                tok_idx, _, origin, meta = make_tok(auto_ids, auto_origin,
                                                    {"score": round(auto_score, 3),
                                                     "basis": auto_basis})
                tokens[tok_idx] = (auto_ids, origin, meta)
                marker = (joiner if style in ("apa", "author_year") else "") + TOKEN.format(tok_idx)
                sent_text = base + marker + tail
            sentences.append({"para": p_idx, "kind": "sentence", "work": sent_text,
                              "tokens": tokens, "body": body,
                              "needs_source": is_claim,
                              "needs_source_unmatched": need_cite_unmatched,
                              "sentence_index": s_idx})

    # collect occurrences in document order
    occurrences = []
    for s in sentences:
        if s["kind"] != "sentence":
            continue
        for m in re.finditer(r"\x00(\d+)\x01", s["work"]):
            idx = int(m.group(1))
            ids, origin, meta = s["tokens"][idx]
            occurrences.append({"idx": idx, "ids": ids, "origin": origin,
                                "meta": meta, "para": s["para"],
                                "sentence": s["sentence_index"],
                                "sentence_text": s["body"]})

    # global numbering by first appearance
    order = []
    for occ in occurrences:
        for cid in occ["ids"]:
            if cid not in order:
                order.append(cid)
    cited = set(order)
    uncited = [e["id"] for e in canonical if e["id"] not in cited]
    if style in ("apa", "author_year"):
        numeric_order = sorted(canonical, key=lambda e: (
            (e.get("authors") or [{}])[0].get("family", "").lower(), e.get("year", "")))
        number_of = {e["id"]: i + 1 for i, e in enumerate(numeric_order)}
        ref_order = [e["id"] for e in numeric_order]
    else:
        ref_order = order + uncited
        number_of = {cid: i + 1 for i, cid in enumerate(ref_order)}

    # render tokens
    for s in sentences:
        if s["kind"] != "sentence":
            continue
        work = s["work"]
        def repl_tok(m):
            idx = int(m.group(1))
            ids, origin, meta = s["tokens"][idx]
            if style in ("apa", "author_year"):
                return "; ".join(intext_marker(by_id[cid], style, number_of.get(cid, 0))
                                 for cid in ids)
            nums = [number_of.get(cid) for cid in ids if number_of.get(cid)]
            if style == "footnote":
                return "".join(f"[^{n}]" for n in sorted(set(nums)))
            return format_numeric_marker(nums)
        s["rendered"] = re.sub(r"\x00(\d+)\x01", repl_tok, work)

    # evidence records with final markers
    for occ in occurrences:
        if style in ("apa", "author_year"):
            marker = "; ".join(intext_marker(by_id[cid], style, number_of.get(cid, 0))
                               for cid in occ["ids"])
        elif style == "footnote":
            marker = "".join(f"[^{n}]" for n in sorted(set(
                number_of.get(c) for c in occ["ids"] if number_of.get(c))))
        else:
            marker = format_numeric_marker([number_of.get(c) for c in occ["ids"]
                                            if number_of.get(c)])
        cit_records.append({
            "paragraph": occ["para"],
            "sentence_index": occ["sentence"],
            "sentence": occ["sentence_text"][:240],
            "quote": occ["sentence_text"],
            "source_ids": occ["ids"],
            "numbers": [number_of.get(c) for c in occ["ids"]],
            "inserted_marker": marker,
            "origin": occ["origin"],
            "confidence": (occ["meta"].get("score") if occ["origin"] in
                           ("auto_match", "explicit_claim") else
                           {"existing_placeholder": 0.99, "existing_numeric": 0.90,
                            "existing_author_year": 0.85}.get(occ["origin"], 0.5)),
            "match_basis": occ["meta"].get("basis") or occ["meta"],
            "evidence_location": f"paragraph {occ['para'] + 1}, sentence {occ['sentence'] + 1}",
        })

    out_lines, buf, cur_para = [], [], None
    for s in sentences:
        if s["kind"] == "sentence":
            if cur_para == s["para"]:
                buf.append(s.get("rendered", s["work"]))
            else:
                if buf:
                    out_lines.append("".join(buf))
                buf = [s.get("rendered", s["work"])]
                cur_para = s["para"]
        else:
            if buf:
                out_lines.append("".join(buf))
                buf, cur_para = [], None
            out_lines.append(s["work"])
    if buf:
        out_lines.append("".join(buf))
    new_body = "\n".join(out_lines)
    xref = xrefs.resolve_cross_references(new_body)
    new_body = xref["text"]
    for lab in xref["undefined_labels"]:
        flags.append({"type": "unresolved_cross_reference", "label": lab})
    marker_style = xrefs.check_marker_style(new_body)
    if not marker_style["consistent"]:
        flags.append({"type": "inconsistent_citation_style",
                      "styles": marker_style["styles"]})
    refs_formatted = []
    for n, cid in enumerate(ref_order, start=1):
        e = by_id[cid]
        from styles import format_reference
        refs_formatted.append({"id": cid, "number": (number_of.get(cid) if style not in
                                                     ("apa", "author_year") else None),
                               "text": format_reference(e, style,
                                                        number_of.get(cid) if style not in
                                                        ("apa", "author_year") else None),
                               "cited": cid in cited})

    heading = ref_heading or ("参考文献" if style in ("gb7714", "footnote") or has_cjk(new_body) else "References")
    if style == "footnote":
        ref_block = heading + "\n\n" + "\n".join(
            (f"[^{r['number']}]: {r['text']}" if r["number"] else r["text"])
            for r in refs_formatted)
    else:
        ref_block = heading + "\n\n" + "\n".join(
            (f"[{r['number']}] {r['text']}" if r["number"] else r["text"])
            for r in refs_formatted)
    edited = new_body.rstrip() + "\n\n" + ref_block
    if tail_lines and "\n".join(tail_lines).strip():
        edited += "\n\n" + "\n".join(tail_lines).strip()
    edited += "\n"

    return {
        "edited_text": edited,
        "reference_list": refs_formatted,
        "ref_order": ref_order,
        "number_of": number_of,
        "citations": cit_records,
        "citations_by_origin": _count_by(occurrences, "origin"),
        "uncited_reference_ids": uncited,
        "flags": flags,
        "cross_references": {k: v for k, v in xref.items() if k != "text"},
        "manuscript_ref_map": ms_ref_map,
        "marker_style": marker_style,
        "reference_section_replaced": ref_start is not None,
    }


def _count_by(items, key):
    out = {}
    for it in items:
        out[it[key]] = out.get(it[key], 0) + 1
    return out
