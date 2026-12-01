"""Atomic-claim splitting, relation extraction and evidence binding.

The design goal is *verifiable granularity*: a claim is emitted only when it
maps to an exact substring of the source text, and the substring is stored with
character offsets and a page number.  When a coordinated sentence is split, the
inherited subject is recorded instead of silently inventing one.
"""

from __future__ import annotations

import re
from . import relations

# All scientific sections are eligible except bibliography-like back matter.
# A body section on page 1 is further trimmed to start at the abstract.
TARGET_SECTIONS = None
SKIP_SECTIONS = {
    "references", "bibliography", "acknowledgements", "acknowledgments",
    "author contributions", "data availability", "availability of data",
    "appendix", "supplementary",
}

ATTRIBUTION_RE = re.compile(
    r"^(?:here,?\s*)?(?:we|our (?:study|results?|data|findings?)|this (?:study|work|paper)|"
    r"these (?:results?|data|findings?)|the (?:results?|data|findings?))"
    r"\s+(?:report|show|shows|find|found|demonstrate|demonstrates|conclude|concludes|"
    r"observed?|present|presents|describe|describes|propose|proposes|introduce|introduces|"
    r"suggest|suggests|indicate|indicates)\s+(?:that\s+)?",
    re.I,
)
LEADIN_RE = re.compile(
    r"^(?:however|moreover|furthermore|in addition|thus|therefore|consequently|"
    r"in contrast|by contrast|overall|notably|importantly|interestingly|"
    r"in this study|in this work|in our study|taken together|collectively)[,:]?\s+",
    re.I,
)
NUMBER_RE = re.compile(
    r"(?<![\w.])(?:[<>≈~]?\s*\d+(?:[.,]\d+)?(?:\s*[×x]\s*10[-−]?\d+)?"
    r"\s*(?:%|mg|kg|g|ml|µl|μl|ul|mm|cm|µm|μm|nm|h|hr|hrs|hours?|min|mins|"
    r"days?|weeks?|months?|years?|fold|nM|µM|μM|mM|M|°C|mmol|l|L|IU|U)?"
    r"|p\s*[<>=]\s*0?\.\d+|n\s*=\s*\d+|95%\s*CI)",
    re.I,
)
QUALIFIER_TERMS = [
    "in vitro", "in vivo", "ex vivo", "in silico", "in humans", "in mice",
    "in rats", "in patients", "in cells", "in serum", "in plasma", "in tissue",
    "at baseline", "at 24 h", "at 48 h", "dose-dependent", "time-dependent",
]

SPLIT_RE = re.compile(
    r"\s*(?:;\s+|\s*,\s*(?:and|but|whereas|while|however|yet)\s+"
    r"|\s+(?:whereas|while|however)\s+)(?=\S)",
    re.I,
)


def _trim_fragment(s: str) -> str:
    s = s.strip(" \t,;:-")
    s = re.sub(r"^(?:and|but|whereas|while|however|yet)\s+", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def _has_relation(text: str) -> bool:
    return relations.find_relation(text) is not None


def split_atomic(sentence: str):
    """Split a sentence into clauses at safe coordination boundaries.

    Returns list of dicts: {text, start, end, inherited, split_from}.
    Offsets are relative to the sentence.
    """
    cuts = []
    for m in SPLIT_RE.finditer(sentence):
        left = sentence[:m.start()]
        right = sentence[m.end():]
        if len(_trim_fragment(left)) < 18 or len(_trim_fragment(right)) < 12:
            continue
        if not (_has_relation(left) and (_has_relation(right) or len(right.split()) >= 5)):
            continue
        cuts.append((m.start(), m.end()))

    if not cuts:
        t = _trim_fragment(sentence)
        return [{"text": t, "start": 0, "end": len(sentence),
                 "inherited": None, "split_from": None}]

    pieces = []
    prev_end = 0
    for s, e in cuts:
        pieces.append((prev_end, s))
        prev_end = e
    pieces.append((prev_end, len(sentence)))

    base = None
    out = []
    for s, e in pieces:
        raw = sentence[s:e]
        text = _trim_fragment(raw)
        if not text:
            continue
        lead = raw.find(text[: max(1, min(10, len(text)))]) if text else 0
        start = s + max(0, lead)
        rel = relations.find_relation(text)
        inherited = None
        if rel:
            subj = _trim_fragment(text[:rel[1]])
            if len(subj.split()) < 2 or re.match(r"^(it|they|this|these|those|which|that)\b", text, re.I):
                if base:
                    inherited = base
        if base is None:
            r0 = relations.find_relation(text)
            if r0 and r0[1] > 4:
                base = _trim_fragment(text[:r0[1]])
        out.append({"text": text, "start": start, "end": start + len(text),
                    "inherited": inherited, "split_from": sentence})
    return out


def _qualifiers(text: str, sentence: str):
    quals = {}
    nums = [m.group(0).strip() for m in NUMBER_RE.finditer(text)]
    if nums:
        quals["measurements"] = nums[:8]
    for term in QUALIFIER_TERMS:
        if term.lower() in sentence.lower():
            quals.setdefault("conditions", [])
            if term not in quals["conditions"]:
                quals["conditions"].append(term)
    species = re.findall(r"\b(mice|rats|humans?|patients?|cells?|zebrafish|yeast|"
                         r"Arabidopsis|Drosophila|E\. coli|monkeys?|pigs?)\b", sentence, re.I)
    if species:
        quals["organisms"] = sorted({s.lower() for s in species})
    return quals


def _clean_subject(subj: str, full: str):
    if not subj:
        return ""
    subj = re.sub(r"^(?:in|among|for|with|by|at|after|before|during)\s+[^,]{0,60},\s*", "", subj, flags=re.I)
    subj = re.sub(r"^(?:however|moreover|furthermore|thus|therefore|consequently|in addition|"
                  r"overall|notably|importantly|interestingly|taken together|collectively)[,:]?\s+",
                  "", subj, flags=re.I)
    subj = re.sub(r"^(?:we|our (?:study|results?|data|findings?)|this (?:study|work|paper))\s+"
                  r"(?:report|show|shows|find|found|demonstrate|demonstrates|conclude|concludes|"
                  r"observed?|present|presents|describe|describes|suggest|suggests|indicate|indicates)"
                  r"\s+(?:that\s+)?", "", subj, flags=re.I)
    subj = re.sub(r"\s+(?:that|which|who|whom|whose)\s*$", "", subj, flags=re.I)
    subj = re.sub(r"\s+(?:as|of|in|on|at|by|for|with|from|to|and|or|is|are|was|were|has|have|had)\s+(?:a|an|the)?\s*$",
                  "", subj, flags=re.I)
    if "," in subj:
        subj = subj.rsplit(",", 1)[-1]
    if len(subj) > 110:
        subj = subj[-110:]
    return _trim_fragment(subj)


def _clean_object(obj: str):
    obj = re.sub(r"^(?:that|which|who)\s+", "", obj, flags=re.I)
    obj = re.sub(r"\s+(?:in|among|for)\s+(?:this|these|our)\s+.*$", "", obj, flags=re.I)
    if len(obj) > 160:
        obj = obj[:160].rsplit(" ", 1)[0]
    obj = re.sub(r"\s+(?:and|or|but|which|that|who)\s*$", "", obj, flags=re.I)
    return _trim_fragment(obj)


def extract_claims(doc: dict, max_claims: int = 400):
    claims = []
    abstract_starts = [s["start"] for s in doc["sentences"]
                       if (s.get("section") or "").lower() in ("abstract", "summary")]
    first_abstract = min(abstract_starts) if abstract_starts else -1
    for sent in doc["sentences"]:
        section = (sent.get("section") or "body").lower()
        if section in SKIP_SECTIONS:
            continue
        if TARGET_SECTIONS is not None and section not in TARGET_SECTIONS:
            continue
        if sent["page"] == 1 and first_abstract >= 0 and sent["start"] < first_abstract:
            continue
        text = sent["text"]
        if len(text) < 30:
            continue
        if re.match(r"^(?:figure|table|fig\.|tab\.)\s*[\dIVXLC]", text, re.I):
            continue
        if re.search(r"\bFig\.\s*\d", text) or re.search(r"\bTable\s+[IVXLC\d]", text):
            continue
        if re.search(r"@prefix|\b(?:sub|obo|xsd|rdfs|dcterms|pav|prov):", text):
            continue
        if text.startswith((".", ",", ";", ":", ")", "]", "}")):
            continue
        alpha = sum(c.isalpha() or c.isspace() for c in text)
        if len(text) > 20 and alpha / len(text) < 0.60:
            continue
        if text.lower().startswith(("references", "acknowledg")):
            continue
        for clause in split_atomic(text):
            ctext = clause["text"]
            if len(ctext) < 25 or len(ctext.split()) < 4:
                continue
            if ctext.startswith((".", ",", ";", ":", ")", "]", "}")):
                continue
            rel = relations.find_relation(ctext)
            if rel is None:
                continue
            rel_obj, rs, re_ = rel
            subject = _clean_subject(ctext[:rs], text)
            obj = _clean_object(ctext[re_:])
            if clause["inherited"]:
                subject = clause["inherited"]
            if not subject:
                found = relations.find_relation(text)
                subject = _clean_subject(text[:found[1]], text) if found else ""
            if len(subject.strip(" .;:")) < 2:
                continue
            if not obj and len(ctext.split()) < 4:
                continue
            report_attribution = bool(ATTRIBUTION_RE.match(text))
            quals = _qualifiers(ctext, text)
            nums = bool(NUMBER_RE.search(ctext))
            direct = bool(subject) and bool(obj) and not clause["inherited"]
            evidence_type = "direct" if (direct and (nums or rel_obj["category"] in
                                                      ("effect", "causal", "comparison", "measurement"))) else "indirect"
            if clause["inherited"]:
                evidence_type = "indirect"
            start = sent["start"] + clause["start"]
            end = sent["start"] + clause["end"]
            claims.append({
                "claim_raw": ctext,
                "subject_raw": subject,
                "relation": rel_obj,
                "object_raw": obj,
                "sentence": text,
                "sentence_id": sent["id"],
                "paragraph_id": sent["paragraph_id"],
                "section": sent.get("section") or "body",
                "page": sent["page"],
                "start": start,
                "end": end,
                "sentence_start": sent["start"],
                "sentence_end": sent["end"],
                "qualifiers": quals,
                "numbers": nums,
                "evidence_type": evidence_type,
                "inherited_subject": clause["inherited"],
                "report_attribution": report_attribution,
                "split_from_sentence": bool(clause["split_from"] and clause["split_from"] != ctext),
            })
        if len(claims) >= max_claims:
            break
    return claims
