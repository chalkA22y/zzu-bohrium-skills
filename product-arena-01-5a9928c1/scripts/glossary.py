"""Glossary: load, auto-extract candidates, lock canonical targets, verify.

A *locked* glossary is the contract the deterministic verifier enforces: for
every occurrence of a source term, the same target substring must appear in the
translation of that paragraph.  This is what turns "asked the model to be
consistent" into "measured consistency".
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter, defaultdict

# A small seed lexicon of high-frequency scientific words.  Extend it freely;
# it only seeds *candidate* extraction, it never invents translations.
SEED_TERMS = [
    "gene expression", "protein", "mRNA", "receptor", "ligand", "enzyme",
    "in vitro", "in vivo", "wild-type", "knockout", "overexpression",
    "transcription factor", "signaling pathway", "cell line", "antibody",
    "Western blot", "PCR", "RNA-seq", "single-cell", "genome-wide",
    "open reading frame", "amino acid", "mutation", "variant", "allele",
    "phenotype", "genotype", "biomarker", "clinical trial", "placebo",
    "cohort", "odds ratio", "confidence interval", "hazard ratio",
    "statistical significance", "p-value", "sample size", "regression",
    "correlation", "inhibition", "activation", "expression level",
    "binding affinity", "structure", "diffraction", "wavelength",
    "nanoparticle", "polymer", "catalyst", "spectroscopy", "laser",
    "machine learning", "neural network", "deep learning", "training set",
    "test set", "baseline", "benchmark", "dataset", "algorithm",
    "reproducibility", "throughput", "signal-to-noise ratio", "resolution",
]

_ACRONYM = re.compile(r"\b[A-Z][A-Z0-9]{1,6}\b")
_CAP_PHRASE = re.compile(r"\b[A-Z][a-z]+(?:[- ][A-Z][a-z]+){0,4}\b")
_STOP_ACR = {
    "PDF", "DOI", "HTML", "URL", "FIG", "TABLE", "EQ", "REF",
    "BACKGROUND", "METHODS", "RESULTS", "DISCUSSION", "CONCLUSION",
}
_STOP_CAP = {"The", "This", "These", "Those", "However", "Therefore", "Figure",
             "Table", "Equation", "We", "Here", "In", "It", "Our", "Their"}


def load_glossary(path):
    """Load {source: target} from json / jsonl / tsv / csv."""
    if not path or not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        content = fh.read()
    content = content.lstrip("\ufeff")
    stripped = content.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        data = json.loads(content)
        return _coerce_mapping(data)
    mapping = {}
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = re.split(r"\t|,|\s\|\s|=>", line, maxsplit=1)
        if len(parts) == 2 and parts[0].strip() and parts[1].strip():
            mapping[parts[0].strip()] = parts[1].strip()
    return mapping


def _coerce_mapping(data):
    mapping = {}
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, dict):
                mapping[str(k)] = str(v.get("target") or v.get("zh") or v.get("译名") or "").strip()
            else:
                mapping[str(k)] = str(v).strip()
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                src = item.get("source") or item.get("en") or item.get("term")
                tgt = item.get("target") or item.get("zh") or item.get("译名")
                if src and tgt:
                    mapping[str(src).strip()] = str(tgt).strip()
    return {k: v for k, v in mapping.items() if k and v}


def extract_candidates(segments, seeds=None, max_candidates=120):
    """Heuristically propose source terms that appear repeatedly."""
    seeds = seeds if seeds is not None else SEED_TERMS
    full = "\n".join(s["text"] for s in segments)
    counts = Counter()
    for term in seeds:
        n = len(re.findall(r"(?<![A-Za-z])%s(?![A-Za-z])" % re.escape(term), full, re.I))
        if n:
            counts[term] = n
    for m in _CAP_PHRASE.finditer(full):
        t = m.group(0)
        if t in _STOP_CAP or len(t) < 4:
            continue
        counts[t] += 1
    for m in _ACRONYM.finditer(full):
        t = m.group(0)
        if t in _STOP_ACR:
            continue
        counts[t] += 1
    ranked = [(t, c) for t, c in counts.items() if c >= 2]
    ranked.sort(key=lambda x: (-x[1], x[0]))
    return [{"term": t, "count": c} for t, c in ranked[:max_candidates]]


def lock_terms(glossary, segments):
    """Attach occurrence stats and paragraph ids to each glossary entry."""
    locked = {}
    for src, tgt in glossary.items():
        pat = re.compile(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(src), re.I)
        pids = []
        kinds = set()
        total = 0
        for s in segments:
            n = len(pat.findall(s["text"]))
            if n:
                total += n
                pids.append(s["id"])
                kinds.add(s.get("kind", "paragraph"))
        locked[src] = {
            "target": tgt,
            "occurrences": total,
            "paragraphs": pids,
            "kinds": sorted(kinds),
        }
    return locked


def _targets(tgt):
    return [t.strip() for t in re.split(r"[|/；;]", tgt) if t.strip()]


def consistency_report(glossary, source_segments, translations):
    """For every paragraph containing a source term, require an accepted target."""
    per_term = defaultdict(lambda: {"checked": 0, "ok": 0, "violations": []})
    checked = 0
    ok = 0
    src_by_pid = {s["id"]: s["text"] for s in source_segments}
    for src, tgt in glossary.items():
        accepted = _targets(tgt)
        if not accepted:
            continue
        pat = re.compile(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(src), re.I)
        for pid, srctext in src_by_pid.items():
            if not pat.search(srctext):
                continue
            if pid not in translations or not translations[pid]:
                continue  # handled by completeness report
            checked += 1
            per_term[src]["checked"] += 1
            ttext = translations[pid]
            if any(t in ttext for t in accepted):
                ok += 1
                per_term[src]["ok"] += 1
            else:
                per_term[src]["violations"].append(pid)
    rate = round(ok / checked, 4) if checked else None
    return {
        "terms_locked": len([g for g in glossary.values() if _targets(g)]),
        "checks": checked,
        "consistent": ok,
        "consistency_rate": rate,
        "violations": {k: v for k, v in per_term.items() if v["violations"]},
    }
