#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic, conservative candidate extraction: material description -> draft spec.

This is the S0 fallback backbone.  It does NOT understand biology; it only pulls
*verbatim tokens* out of the material so nothing it emits can be a fabrication:
every entity label is a substring of the source, and every relation verb is drawn
from a fixed semantic map.  The LLM is still expected to REFINE this draft
(types, direction, compartments, synonyms); when it cannot, this draft still
gives a traceable, editable diagram instead of an empty delivery.

Never call this the final answer — it is a candidate generator.
"""

from __future__ import annotations

import re

# relation verb -> type (EN + ZH).  Anything not listed => ignored here (the LLM
# may add it as type "unknown").
VERB_TO_TYPE = {
    # activation
    "activates": "activation", "activate": "activation", "stimulates": "activation",
    "promotes": "activation", "induces": "activation", "induce": "activation",
    "triggers": "activation", "upregulates": "activation", "recruits": "binding",
    "phosphorylates and activates": "activation",
    "激活": "activation", "促进": "activation", "诱导": "activation", "触发": "activation",
    # inhibition
    "inhibits": "inhibition", "inhibit": "inhibition", "suppresses": "inhibition",
    "represses": "inhibition", "blocks": "inhibition", "downregulates": "inhibition",
    "antagonizes": "inhibition", "dampens": "inhibition",
    "抑制": "inhibition", "阻断": "inhibition", "下调": "inhibition", "拮抗": "inhibition",
    # binding
    "binds": "binding", "bind": "binding", "interacts with": "binding",
    "associates with": "binding", "dimerizes": "binding", "结合": "binding",
    "相互作用": "binding",
    # modification
    "phosphorylates": "modification", "phosphorylate": "modification",
    "ubiquitinates": "modification", "acetylates": "modification",
    "methylates": "modification", "磷酸化": "modification", "泛素化": "modification",
    # transport
    "translocates": "transport", "translocate": "transport", "transported": "transport",
    "shuttles": "transport", "转运": "transport", "易位": "transport", "入核": "transport",
}

# common biology acronyms that are not themselves diagram entities
_STOPWORDS = {
    "DNA", "RNA", "MRNA", "ATP", "GTP", "GDP", "ADP", "UTP", "CTP", "NADPH", "NADH",
    "AMP", "CAMP", "CGMP", "GEF", "GAP", "SH2", "SH3", "PHD", "BRCT", "WW", "PDZ",
    "MAPK", "PI3K", "JAK", "STAT", "TGF", "RTK", "GPCR", "TCR", "BCR", "IL",
    "AA", "AC", "AD", "EC", "F", "G", "K", "M", "N", "P", "S", "T", "U", "V", "W", "X", "Y", "Z",
}

_LATIN = re.compile(r"\b[A-Z][A-Z0-9]{1,9}(?:-[0-9]+)?\b")
# entity-like word directly before a role word ("RAS", "the kinase RAF", "factor ELK-1")
_ROLE_HINT = re.compile(
    r"\b[A-Za-z][A-Za-z0-9\-]*\s+(?:receptor|kinase|factor|gene|protein|complex|gtpase|"
    r"受体|激酶|因子|基因|蛋白|复合物)\b", re.IGNORECASE)

_SENT_SPLIT = re.compile(r"[。.!?;；\n]+")

# role word -> entity type (word may appear immediately before the label)
_ROLE_MAP = [
    ("receptor", "receptor"), ("受体", "receptor"),
    ("kinase", "kinase"), ("激酶", "kinase"),
    ("transcription factor", "transcription_factor"), ("转录因子", "transcription_factor"),
    ("small gtpase", "gtpase"), ("small g protein", "gtpase"), ("gtpase", "gtpase"),
    ("adaptor complex", "complex"), ("complex", "complex"), ("复合物", "complex"),
    ("growth factor", "ligand"), ("ligand", "ligand"), ("生长因子", "ligand"),
    ("immediate-early gene", "gene"), ("gene", "gene"), ("基因", "gene"),
    ("protein", "protein"), ("蛋白", "protein"),
]


def _role_types(material: str, labels):
    """Infer a type for each label from 'roleword LABEL' context in the material."""
    out = {}
    low = material.lower()
    for lab in labels:
        ll = lab.lower()
        # find occurrences of the label and look backwards for a role word
        best = None
        for m in re.finditer(re.escape(lab), material):
            pre = material[max(0, m.start() - 42):m.start()].lower()
            for word, t in _ROLE_MAP:
                if word in pre:
                    best = t
                    break
            if best:
                break
        out[lab] = best
    return out


def extract_entities(material: str):
    seen = {}
    for sent in _SENT_SPLIT.split(material):
        for m in _LATIN.finditer(sent):
            tok = m.group(0)
            if tok in _STOPWORDS:
                continue
            if re.fullmatch(r"S\d+", tok):   # sentence-marker "S1:" noise
                continue
            if tok not in seen:
                seen[tok] = 0
            seen[tok] += 1
    labels = sorted(seen, key=lambda t: -seen[t])
    role_types = _role_types(material, labels)
    ents = []
    for tok in labels:
        ents.append({
            "label": tok,
            "type": role_types.get(tok) or _guess_type(tok),
            "compartment": _guess_compartment(tok),
        })
    return ents


def _guess_type(label: str) -> str:
    l = label.lower()
    if "receptor" in l or l.endswith("r") and "rece" in l:
        return "receptor"
    if "kinase" in l:
        return "kinase"
    if "factor" in l:
        return "transcription_factor"
    if l.endswith("ase") and l not in ("ras", "erk"):
        return "kinase"
    if l in ("ras", "rho", "rac", "cdc42", "rab", "arf", "ran"):
        return "gtpase"
    if ":" in label or "-" in label and any(s in l for s in ("complex", "sos", "grb")):
        return "complex"
    return "protein"


def _guess_compartment(label: str) -> str:
    l = label.lower()
    if "receptor" in l or l.endswith("r") and "rece" in l:
        return "membrane"
    if "factor" in l or "fos" in l or "jun" in l or "myc" in l or "elk" in l:
        return "nucleus"
    if l.startswith("egf") or l.startswith("il") or "ligand" in l:
        return "extracellular"
    return "cytoplasm"


def extract_relations(material: str, entities):
    labels = [e["label"] for e in entities]
    rels = []
    for si, sent in enumerate(_SENT_SPLIT.split(material)):
        # positions of entity labels in this sentence
        hit_verbs = []
        for verb, rtype in VERB_TO_TYPE.items():
            for m in re.finditer(re.escape(verb), sent, re.IGNORECASE):
                hit_verbs.append((m.start(), m.end(), verb, rtype))
        if not hit_verbs:
            continue
        # find entities in this sentence with their start positions
        ent_pos = []
        for lab in labels:
            for m in re.finditer(re.escape(lab), sent):
                ent_pos.append((m.start(), m.end(), lab))
        ent_pos.sort()
        for (vs, ve, verb, rtype) in hit_verbs:
            before = [e for e in ent_pos if e[1] <= vs]
            after = [e for e in ent_pos if e[0] >= ve]
            if not before or not after:
                continue
            subj = before[-1][2]
            obj = after[0][2]
            if subj == obj:
                continue
            rels.append({
                "from": subj, "to": obj, "type": rtype,
                "label": verb.strip().split()[0] if " " in verb else verb,
                "sources": [f"S{si + 1}"],
            })
    return rels


def draft_spec(material: str, title="") -> dict:
    m = (material or "").strip()
    ents = extract_entities(m)
    rels = extract_relations(m, ents)
    # dedupe relations (same from/to/type)
    dedup = {}
    for r in rels:
        key = (r["from"], r["to"], r["type"])
        dedup.setdefault(key, r)
    rels = list(dedup.values())

    title = title or (m.split("\n")[0].strip()[:80] if m else "Biological pathway (draft)")
    sources = []
    for i, sent in enumerate(_SENT_SPLIT.split(m)):
        sent = sent.strip()
        if sent:
            sources.append({"id": f"S{i + 1}", "text": sent[:300]})

    entities = [{"id": e["label"], "label": e["label"], "type": e["type"],
                 "compartment": e["compartment"], "sources": []} for e in ents]
    # attach a best-effort source to each entity/relation (sentence index)
    return {
        "title": title,
        "compartments": [
            {"id": "extracellular", "label": "Extracellular"},
            {"id": "membrane", "label": "Plasma membrane"},
            {"id": "cytoplasm", "label": "Cytoplasm"},
            {"id": "nucleus", "label": "Nucleus"},
        ],
        "entities": entities,
        "relations": rels,
        "sources": sources,
        "notes": ["Draft entity/relation extraction (deterministic, conservative); "
                  "review types, direction and compartments before treating as final."],
        "uncertain": ["Entity types and relation direction are auto-guessed; confirm "
                      "activation vs inhibition vs binding against the source."],
    }


if __name__ == "__main__":
    import json, sys
    txt = sys.stdin.read() if not sys.stdin.isatty() else \
        "EGF binds to EGFR. Ras activates Raf. Raf phosphorylates MEK. ERK inhibits SOS."
    print(json.dumps(draft_spec(txt, "demo"), ensure_ascii=False, indent=2))