"""Controlled relation vocabulary (v1.0.0).

Each entry has an id, human label, category, direction and cue patterns.
Ordering is significant: multi-word and negation cues are matched before the
generic single-word cues.  The vocabulary is deliberately small and explicit so
that downstream consumers can map assertions onto a stable schema.
"""

from __future__ import annotations

import re

VERSION = "1.0.0"

RELATIONS = [
    {"id": "NO_CHANGE", "label": "no significant change / no effect", "category": "effect", "direction": "none",
     "cues": [r"no (?:significant )?(?:difference|change|effect|increase|decrease)",
              r"not (?:significantly )?(?:different|changed|affected)",
              r"did not (?:differ|change|increase|decrease)",
              r"unchanged", r"comparable to"]},
    {"id": "CAUSES", "label": "causes / leads to", "category": "causal", "direction": "forward",
     "cues": [r"result(?:s|ed)? (?:in|from)", r"lead(?:s|ing)? to", r"led to", r"due to",
              r"driven by", r"drives?", r"attributable to", r"caus(?:e|es|ed|ing)",
              r"induc(?:e|es|ed|ing)", r"contribut(?:e|es|ed|ing) to"]},
    {"id": "PREDICTS", "label": "predicts / prognostic", "category": "predictive", "direction": "forward",
     "cues": [r"predict(?:s|ed|ive|or)?", r"prognostic", r"biomarker", r"indicator of",
              r"associated with (?:a )?(?:higher|lower|increased|decreased) risk"]},
    {"id": "INHIBITS", "label": "inhibits / suppresses", "category": "mechanism", "direction": "negative",
     "cues": [r"inhibit(?:s|ed|ing|ion)?", r"suppress(?:es|ed|ing)?", r"antagoniz(?:e|es|ed)",
              r"block(?:s|ed|ing)?", r"silenc(?:e|es|ed|ing)", r"knock(?:ed)? ?down"]},
    {"id": "ACTIVATES", "label": "activates / promotes", "category": "mechanism", "direction": "positive",
     "cues": [r"activat(?:e|es|ed|ion)", r"stimulat(?:e|es|ed|ion)", r"promot(?:e|es|ed|ion)",
              r"enhanc(?:e|es|ed|ement)", r"upregulat(?:e|es|ed|ion)"]},
    {"id": "BINDS", "label": "binds / interacts with", "category": "molecular", "direction": "bidirectional",
     "cues": [r"bind(?:s|ing|ed)?", r"interact(?:s|ed|ion)? with", r"target(?:s|ed|ing)?",
              r"ligand (?:of|for)"]},
    {"id": "EXPRESSES", "label": "expressed / encoded", "category": "molecular", "direction": "forward",
     "cues": [r"express(?:es|ed|ion)?", r"encod(?:e|es|ed)", r"transcrib(?:e|es|ed)",
              r"translat(?:e|es|ed)"]},
    {"id": "TREATS", "label": "treats / ameliorates", "category": "clinical", "direction": "positive",
     "cues": [r"treat(?:s|ed|ing)?", r"treatments? (?:of|with|for)",
              r"therap(?:y|ies|eutic)", r"ameliorat(?:e|es|ed)",
              r"rescu(?:e|es|ed)", r"protect(?:s|ed|ive)? against"]},
    {"id": "ASSOCIATED_WITH", "label": "associated / correlated", "category": "association", "direction": "bidirectional",
     "cues": [r"associat(?:e|es|ed|ion)? with", r"correlat(?:e|es|ed|ion)? with",
              r"relat(?:e|es|ed|ion)? to", r"link(?:s|ed)? to", r"relationship between",
              r"co-?occur(?:s|red|rence)? with"]},
    {"id": "COMPARES_HIGHER", "label": "higher / greater than", "category": "comparison", "direction": "positive",
     "cues": [r"(?:higher|greater|larger|more) than", r"exceed(?:s|ed)?", r"above (?:the )?(?:level|threshold)"]},
    {"id": "COMPARES_LOWER", "label": "lower / fewer than", "category": "comparison", "direction": "negative",
     "cues": [r"(?:lower|less|fewer|smaller) than", r"below (?:the )?(?:level|threshold)"]},
    {"id": "INCREASES", "label": "increases / elevated", "category": "effect", "direction": "positive",
     "cues": [r"increas(?:e|es|ed|ing)", r"elevat(?:e|es|ed|ion)", r"higher", r"greater",
              r"rise|rose|risen", r"growth|gain", r"improv(?:e|es|ed|ement)", r"boost(?:s|ed)?",
              r"enhanc(?:e|es|ed|ement)", r"upregulat(?:e|es|ed|ion)"]},
    {"id": "DECREASES", "label": "decreases / reduced", "category": "effect", "direction": "negative",
     "cues": [r"decreas(?:e|es|ed|ing)", r"reduc(?:e|es|ed|tion)", r"lower(?:s|ed|ing)?",
              r"diminish(?:es|ed)?", r"declin(?:e|es|ed)", r"fall|fell|fallen",
              r"loss of", r"impair(?:s|ed|ment)?", r"downregulat(?:e|es|ed|ion)"]},
    {"id": "MEASURES", "label": "measured / quantified", "category": "measurement", "direction": "forward",
     "cues": [r"measur(?:e|es|ed|ement)", r"quantif(?:y|ies|ied)", r"detect(?:s|ed|ion)?",
              r"observ(?:e|es|ed|ation)", r"found at", r"concentration of", r"levels? of"]},
    {"id": "REPORTS", "label": "reports / shows", "category": "reporting", "direction": "forward",
     "cues": [r"we (?:report|show|find|found|demonstrate|conclude|observed?)",
              r"(?:results?|data|findings?) (?:show|shows|indicate|indicates|suggest|suggests)",
              r"this (?:study|work|paper) (?:shows|demonstrates|reports|presents|describes)",
              r"here we", r"we (?:present|describe|propose|introduce)"]},
    {"id": "SUPPORTS", "label": "supports / consistent with", "category": "evidence", "direction": "forward",
     "cues": [r"support(?:s|ed)?", r"consistent with", r"in line with", r"confirm(?:s|ed)?",
              r"agree(?:s|ment)? with"]},
    {"id": "CONTRADICTS", "label": "contradicts / inconsistent", "category": "evidence", "direction": "negative",
     "cues": [r"contradict(?:s|ed)?", r"inconsistent with", r"in contrast", r"unlike",
              r"contrary to", r"differ(?:s|ed)? from"]},
    {"id": "HAS_VALUE", "label": "has measured value", "category": "measurement", "direction": "forward",
     "cues": [r"(?:is|are|was|were|reached|reaches|totals?|comprised|accounted for)\s+(?=[^.]{0,90}\d)",
              r"(?:has|have|had)\s+(?:a |an )?(?:total|average|mean|median|value)"]},
    {"id": "ENABLES", "label": "enables / allows", "category": "capability", "direction": "positive",
     "cues": [r"enabl(?:e|es|ed|ing)", r"allow(?:s|ed|ing)?", r"permit(?:s|ted)?",
              r"facilitat(?:e|es|ed)", r"make(?:s)? (?:it )?possible"]},
    {"id": "PROVIDES", "label": "provides / yields", "category": "capability", "direction": "forward",
     "cues": [r"provid(?:e|es|ed|ing)", r"offer(?:s|ed)?", r"yield(?:s|ed)?", r"giv(?:e|es|en)"]},
    {"id": "INCLUDES", "label": "includes / contains", "category": "description", "direction": "forward",
     "cues": [r"includ(?:e|es|ed|ing)", r"cover(?:s|ed|ing)?", r"embrac(?:e|es|ed)"]},
    {"id": "DEVELOPS", "label": "developed / built", "category": "method", "direction": "forward",
     "cues": [r"develop(?:s|ed|ing|ment)?", r"built|build(?:s|ing)?", r"creat(?:e|es|ed|ion)",
              r"implement(?:s|ed|ation)?", r"design(?:s|ed)?", r"construct(?:s|ed|ion)?"]},
    {"id": "OCCURS", "label": "occurs / takes place", "category": "description", "direction": "forward",
     "cues": [r"occur(?:s|red|rence)?", r"take(?:s)? place", r"took place", r"happen(?:s|ed)?"]},
    {"id": "REQUIRES", "label": "requires / depends on", "category": "dependency", "direction": "forward",
     "cues": [r"requir(?:e|es|ed|ement)", r"depend(?:s|ed)? on", r"rely|relies|relied on",
              r"necessitat(?:e|es|ed)"]},
    {"id": "USES", "label": "uses / based on", "category": "method", "direction": "forward",
     "cues": [r"us(?:e|es|ed|ing)", r"based on", r"employ(?:s|ed)?", r"appl(?:y|ies|ied)",
              r"leverag(?:e|es|ed)"]},
    {"id": "HAS_PROPERTY", "label": "has property / contains", "category": "description", "direction": "forward",
     "cues": [r"contain(?:s|ed)?", r"consist(?:s|ed)? of", r"compris(?:e|es|ed)",
              r"characteri[sz]ed by", r"feature(?:s|d)?", r"exhibit(?:s|ed)?",
              r"has|have|had"]},
    {"id": "IS_A", "label": "is a / defined as", "category": "definition", "direction": "forward",
     "cues": [r"is an?", r"are an?", r"refers? to", r"defined as", r"known as",
              r"represents?", r"constitutes?"]},
]

_COMPILED = []
for rel in RELATIONS:
    for cue in rel["cues"]:
        _COMPILED.append((re.compile(r"\b(?:" + cue + r")\b", re.I), rel))


def find_relation(text: str):
    """Return (relation_dict, match_start, match_end) for the best cue."""
    if not text:
        return None
    best = None
    for rx, rel in _COMPILED:
        m = rx.search(text)
        if not m:
            continue
        # Prefer the longest cue (most specific), then the earliest occurrence.
        key = (-(m.end() - m.start()), m.start())
        if best is None or key < best[0]:
            best = (key, rel, m.start(), m.end())
    if best is None:
        return None
    return best[1], best[2], best[3]


def relation_ids():
    return [r["id"] for r in RELATIONS]
