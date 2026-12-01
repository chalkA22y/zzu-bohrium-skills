"""Deterministic translation verification.

Given the source segments and the model's translations (both the sentinel-masked
form and the restored form) it produces a machine-checkable checklist:

* completeness     - every source segment has a non-empty translation;
* token / number   - numbers, units, citations preserved exactly;
* terminology      - glossary-locked terms used consistently;
* negation & hedge - negation and hedging/limitation cues not dropped;
* manual_review    - the explicit list of places a human must confirm.
"""

from __future__ import annotations

import re
import sys
import os
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import protect  # noqa: E402
import glossary as glossary_mod  # noqa: E402

_NUM_RE = re.compile(r"[-+\u2212]?\d[\d,]*(?:\.\d+)?(?:[eE][-+\u2212]?\d+)?")
_CIT_BRACKET = re.compile(r"\[\s*\d+(?:\s*[,\u2013-]\s*\d+)*\s*\]")
_CIT_AUTHOR = re.compile(r"\([A-Z][A-Za-z'\u2019-]+[^)]{0,60}?\d{4}[a-z]?\)")

_NEG_EN = ["not", "no", "never", "without", "unable", "fail", "failed",
           "cannot", "can't", "nor", "neither", "none", "non-", "lack",
           "insignificant", "no significant"]
_NEG_ZH = ["不", "无", "未", "没有", "非", "缺乏", "并未", "无法", "不能",
           "未见", "未显著", "不显著", "既不", "也不"]
_HEDGE_EN = ["may", "might", "could", "suggest", "suggests", "suggesting",
             "possibly", "likely", "appear", "seem", "potential", "perhaps",
             "approximately", "about", "~", "tend", "presumably", "probably"]
_HEDGE_ZH = ["可能", "或许", "也许", "提示", "表明", "似乎", "潜在", "约",
             "大概", "大约", "倾向于", "似乎", "推測", "推测", "或许"]
_CAUSE_EN = ["because", "therefore", "thus", "hence", "due to", "as a result",
             "consequently", "so that", "since"]
_CAUSE_ZH = ["因为", "因此", "所以", "由于", "从而", "因而", "导致",
             "由此可见", "结果是", "其结果是"]
_CONCESS_EN = ["although", "though", "however", "despite", "whereas",
               "nevertheless", "nonetheless", "even though", "in contrast",
               "on the other hand"]
_CONCESS_ZH = ["虽然", "尽管", "然而", "但是", "不过", "即使", "即便",
               "反之", "相比之下", "另一方面"]
# Chinese words that contain 不 but are not negation; strip before cue matching
# so "不同" is not mistaken for a preserved negation.
_FALSE_NEG_ZH = ["不同", "不断", "不仅", "不但", "不只", "不久", "不少", "不错",
                 "不过"]


def _normalize_number(n):
    return n.replace("\u2212", "-").replace(",", "").strip()


def extract_numbers(text):
    return Counter(_normalize_number(m.group(0)) for m in _NUM_RE.finditer(text or ""))


def extract_citations(text):
    c = Counter(m.group(0) for m in _CIT_BRACKET.finditer(text or ""))
    c.update(m.group(0) for m in _CIT_AUTHOR.finditer(text or ""))
    return c


def _cue_hits(text, cues):
    low = (text or "").lower()
    return [c for c in cues if c.lower() in low]


def verify(source_segments, translations_masked, translations_restored,
           locked_glossary=None, masked_sources=None):
    ids = [s["id"] for s in source_segments]
    missing = [pid for pid in ids if not (translations_restored.get(pid) or "").strip()]
    stray = [pid for pid in translations_restored if pid not in set(ids)]

    # sentinel preservation on the masked form
    total_tok = kept_tok = miss_tok = inv_tok = 0
    token_violations = []
    for s in source_segments:
        pid = s["id"]
        mt = translations_masked.get(pid)
        if not mt:
            continue
        masked_src = (masked_sources or {}).get(pid)
        if masked_src is None:
            masked_src, _, _ = protect.protect(s["text"])
        rep = protect.verify_sentinels(masked_src, mt)
        total_tok += rep["total"]
        kept_tok += rep["kept"]
        miss_tok += len(rep["missing"])
        inv_tok += len(rep["invented"])
        if rep["missing"] or rep["invented"]:
            token_violations.append({
                "id": pid,
                "missing": rep["missing"],
                "invented": rep["invented"],
            })

    # number preservation, computed per paragraph so a number moved to another
    # paragraph is not silently counted as kept
    src_nums, tgt_nums = Counter(), Counter()
    per_num_missing = {}
    num_total = num_kept = 0
    for s in source_segments:
        sn = extract_numbers(s["text"])
        tn = extract_numbers(translations_restored.get(s["id"], ""))
        src_nums.update(sn)
        tgt_nums.update(tn)
        num_total += sum(sn.values())
        num_kept += sum(min(sn[k], tn.get(k, 0)) for k in sn)
        miss = sn - tn
        if miss:
            per_num_missing[s["id"]] = dict(miss)
    num_missing = src_nums - tgt_nums
    num_extra = tgt_nums - src_nums

    # citation preservation, also per paragraph
    src_cit, tgt_cit = Counter(), Counter()
    per_cit_missing = {}
    cit_total = cit_kept = 0
    for s in source_segments:
        sc = extract_citations(s["text"])
        tc = extract_citations(translations_restored.get(s["id"], ""))
        src_cit.update(sc)
        tgt_cit.update(tc)
        cit_total += sum(sc.values())
        cit_kept += sum(min(sc[k], tc.get(k, 0)) for k in sc)
        cmiss = sc - tc
        if cmiss:
            per_cit_missing[s["id"]] = dict(cmiss)
    cit_missing = src_cit - tgt_cit

    # negation, hedge, causal and concessive relations
    neg_src = neg_miss = 0
    hedge_src = hedge_miss = 0
    cause_src = cause_miss = 0
    concess_src = concess_miss = 0
    relation_violations = []

    def _neg_text(t):
        for w in _FALSE_NEG_ZH:
            t = t.replace(w, "")
        return t

    for s in source_segments:
        pid = s["id"]
        tt = translations_restored.get(pid, "")
        if not tt:
            continue
        if _cue_hits(s["text"], _NEG_EN):
            neg_src += 1
            if not _cue_hits(_neg_text(tt), _NEG_ZH):
                neg_miss += 1
                relation_violations.append({"id": pid, "type": "negation_dropped"})
        if _cue_hits(s["text"], _HEDGE_EN):
            hedge_src += 1
            if not _cue_hits(tt, _HEDGE_ZH):
                hedge_miss += 1
                relation_violations.append({"id": pid, "type": "hedge_dropped"})
        if _cue_hits(s["text"], _CAUSE_EN):
            cause_src += 1
            if not _cue_hits(tt, _CAUSE_ZH):
                cause_miss += 1
                relation_violations.append({"id": pid, "type": "causal_dropped"})
        if _cue_hits(s["text"], _CONCESS_EN):
            concess_src += 1
            if not _cue_hits(tt, _CONCESS_ZH):
                concess_miss += 1
                relation_violations.append({"id": pid, "type": "concession_dropped"})

    # terminology
    term_rep = {"terms_locked": 0, "checks": 0, "consistent": 0,
                "consistency_rate": None, "violations": {}}
    if locked_glossary:
        plain = {k: v["target"] for k, v in locked_glossary.items()}
        term_rep = glossary_mod.consistency_report(plain, source_segments, translations_restored)

    def rate(kept, total):
        return round(kept / total, 4) if total else None

    # captions / headings coverage, per kind (proves non-prose elements covered)
    kind_counts = Counter(s["kind"] for s in source_segments)
    kind_translated = Counter(s["kind"] for s in source_segments
                              if (translations_restored.get(s["id"]) or "").strip())
    kind_coverage = {
        k: {"total": kind_counts[k], "translated": kind_translated.get(k, 0)}
        for k in sorted(kind_counts)
    }

    completeness = {
        "source_segments": len(ids),
        "translated_segments": len(ids) - len(missing),
        "missing": missing,
        "stray_ids": stray,
        "completeness_rate": rate(len(ids) - len(missing), len(ids)),
        "segment_kinds": dict(kind_counts),
        "kind_coverage": kind_coverage,
    }
    numbers = {
        "total": num_total,
        "kept": num_kept,
        "preservation_rate": rate(num_kept, num_total),
        "missing": dict(num_missing),
        "per_paragraph_missing": per_num_missing,
        "extra": dict(num_extra),
    }
    citations = {
        "total": cit_total,
        "kept": cit_kept,
        "preservation_rate": rate(cit_kept, cit_total),
        "missing": dict(cit_missing),
        "per_paragraph_missing": per_cit_missing,
    }
    relations = {
        "negation_paragraphs": neg_src,
        "negation_dropped": neg_miss,
        "hedge_paragraphs": hedge_src,
        "hedge_dropped": hedge_miss,
        "causal_paragraphs": cause_src,
        "causal_dropped": cause_miss,
        "concession_paragraphs": concess_src,
        "concession_dropped": concess_miss,
        "violations": relation_violations,
        "preservation_rate": rate(
            (neg_src + hedge_src + cause_src + concess_src)
            - (neg_miss + hedge_miss + cause_miss + concess_miss),
            neg_src + hedge_src + cause_src + concess_src
        ),
    }
    tokens = {
        "total": total_tok,
        "kept": kept_tok,
        "preservation_rate": rate(kept_tok, total_tok),
        "violations": token_violations,
    }

    manual_review = []
    untranslated_marked = []
    for pid in missing:
        manual_review.append({"id": pid, "reason": "missing_translation"})
    for pid in stray:
        manual_review.append({"id": pid, "reason": "stray_id"})
    for s in source_segments:
        pid = s["id"]
        rt = translations_restored.get(pid, "") or ""
        if rt and ("[UNTRANSLATED]" in rt.upper() or "[未译]" in rt
                   or protect.SENTINEL_RE.search(rt)):
            untranslated_marked.append(pid)
            manual_review.append({"id": pid, "reason": "untranslated_marked"})
    for v in token_violations:
        manual_review.append({"id": v["id"], "reason": "sentinel_changed",
                              "missing": v["missing"], "invented": v["invented"]})
    for t, tv in term_rep.get("violations", {}).items():
        for pid in tv["violations"]:
            manual_review.append({"id": pid, "reason": "term_inconsistent", "term": t})
    for v in relation_violations:
        manual_review.append(v)
    for pid, miss in per_num_missing.items():
        for n, c in miss.items():
            manual_review.append({"id": pid, "reason": "number_missing",
                                  "value": n, "count": c})
    for pid, miss in per_cit_missing.items():
        for cit, c in miss.items():
            manual_review.append({"id": pid, "reason": "citation_missing",
                                  "value": cit, "count": c})

    overall_inputs = [completeness["completeness_rate"], numbers["preservation_rate"],
                      citations["preservation_rate"]]
    vals = [x for x in overall_inputs if x is not None]
    overall = round(sum(vals) / len(vals), 4) if vals else None

    return {
        "completeness": completeness,
        "tokens": tokens,
        "numbers": numbers,
        "citations": citations,
        "terminology": term_rep,
        "relations": relations,
        "untranslated_marked": untranslated_marked,
        "manual_review": manual_review,
        "manual_review_count": len(manual_review),
        "overall_pass_rate": overall,
    }
