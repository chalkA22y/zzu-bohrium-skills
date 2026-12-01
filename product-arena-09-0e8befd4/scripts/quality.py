"""Reusable quality checks and transparent confidence scoring.

Every check emits a rule id, severity and a deterministic criterion so a reader
can reproduce why a claim was flagged.  Checks never delete claims silently:
they annotate them, and hard schema problems are reported in the run status.
"""

from __future__ import annotations

import re

BROAD_RE = re.compile(r"\b(all|always|never|every|each|any|none|no)\b", re.I)
HEDGE_RE = re.compile(r"\b(may|might|could|suggest|suggests|suggested|possibly|"
                      r"likely|potential|appears?|seems?|putative)\b", re.I)
NEGATION_RE = re.compile(r"\b(no|not|none|never|without|cannot|can't|didn't|doesn't)\b", re.I)


def normalize_triple(claim: dict) -> str:
    subj = re.sub(r"[^a-z0-9 ]", "", claim["subject_raw"].lower())
    obj = re.sub(r"[^a-z0-9 ]", "", claim["object_raw"].lower())
    subj = " ".join(subj.split()[:8])
    obj = " ".join(obj.split()[:8])
    return f'{claim["relation"]["id"]}|{subj}|{obj}'


def confidence(claim: dict):
    score = 0.45
    factors = []
    if claim["evidence_type"] == "direct":
        score += 0.15
        factors.append("+0.15 direct evidence span contains subject, relation and object")
    else:
        score += 0.0
        factors.append("+0.00 evidence needs inherited context (indirect)")
    if claim["numbers"]:
        score += 0.12
        factors.append("+0.12 quantitative value in evidence span")
    if claim["section"].lower() in ("results", "result"):
        score += 0.08
        factors.append("+0.08 claim located in results section")
    elif claim["section"].lower() in ("abstract", "summary"):
        score += 0.05
        factors.append("+0.05 claim located in abstract")
    cat = claim["relation"]["category"]
    if cat in ("effect", "causal", "comparison", "measurement"):
        score += 0.06
        factors.append(f"+0.06 relation category '{cat}' has explicit cue")
    if claim["report_attribution"]:
        score += 0.04
        factors.append("+0.04 sentence explicitly attributes the finding to the study")
    if HEDGE_RE.search(claim["claim_raw"]):
        score -= 0.08
        factors.append("-0.08 hedged language (may/might/suggest)")
    if not claim["subject_raw"] or not claim["object_raw"]:
        score -= 0.10
        factors.append("-0.10 missing subject or object")
    score = max(0.20, min(0.95, round(score, 3)))
    return score, "; ".join(factors)


def run_checks(claims: list[dict], doc_text: str):
    diagnostics = []
    seen = {}
    for claim in claims:
        cid = claim["id"]
        text = claim["claim_raw"]
        quote = claim["evidence"]["quote"]
        if quote not in doc_text:
            diagnostics.append(_d(cid, "QC_EVIDENCE_NOT_FOUND", "error",
                                  "evidence quote is not a verbatim substring of the canonical document text"))
        if not claim["subject_raw"]:
            diagnostics.append(_d(cid, "QC_MISSING_SUBJECT", "warning",
                                  "no subject could be extracted before the relation cue"))
        if not claim["object_raw"]:
            diagnostics.append(_d(cid, "QC_MISSING_OBJECT", "warning",
                                  "no object could be extracted after the relation cue"))
        if BROAD_RE.search(text) and not any(w in text.lower() for w in ("no ", "not ")):
            diagnostics.append(_d(cid, "QC_OVERBROAD", "warning",
                                  "universal quantifier without an explicit scope qualifier"))
        if len(quote) > 320:
            diagnostics.append(_d(cid, "QC_LONG_EVIDENCE", "warning",
                                  "evidence span longer than 320 chars; split into a smaller sufficient span"))
        if len(quote) < 12:
            diagnostics.append(_d(cid, "QC_SHORT_EVIDENCE", "warning",
                                  "evidence span shorter than 12 chars"))
        if claim["relation"]["id"] == "CAUSES" and claim["evidence_type"] != "direct":
            diagnostics.append(_d(cid, "QC_CAUSAL_INDIRECT", "info",
                                  "causal relation bound only through inherited/indirect context"))
        if NEGATION_RE.search(text) and claim["relation"]["direction"] == "positive":
            diagnostics.append(_d(cid, "QC_POLARITY_REVIEW", "info",
                                  "negation cue coexists with a positive-direction relation; verify polarity"))
        key = normalize_triple(claim)
        if key in seen:
            diagnostics.append(_d(cid, "QC_DUPLICATE", "warning",
                                  f"same normalised triple as {seen[key]}; evidence should be merged"))
        else:
            seen[key] = cid
    return diagnostics


def _d(cid, rule, severity, message):
    return {"claim_id": cid, "rule_id": rule, "severity": severity, "message": message}


def dedupe(claims: list[dict]):
    """Merge exact normalised duplicates, keeping the strongest evidence."""
    out = {}
    order = []
    for c in claims:
        key = normalize_triple(c)
        if key not in out:
            out[key] = c
            order.append(key)
        else:
            keep = out[key]
            if c.get("confidence_score", 0) > keep.get("confidence_score", 0):
                c["merged_from"] = [keep["id"]]
                out[key] = c
            else:
                keep.setdefault("merged_from", []).append(c["id"])
    return [out[k] for k in order]
