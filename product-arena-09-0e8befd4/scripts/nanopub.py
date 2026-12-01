"""Build a machine-readable nanopublication-style result from source text."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from . import claim_extract, provenance, quality, relations, textseg
from .pdf_text import extract_pages

SCHEMA_VERSION = "1.0.0"
REL_VOCAB_VERSION = relations.VERSION

TOPIC_PATTERNS = {
    "datasets": [r"\bdataset", r"\bdata set", r"\bcorpus", r"\bdatabase", r"\bbenchmark"],
    "methods": [r"\bmethod", r"\bprotocol", r"\bprocedure", r"\bassay", r"\bmodel"],
    "metrics": [r"\bmetric", r"\baccuracy", r"\bprecision", r"\brecall", r"\bF1\b",
                r"\bAUC\b", r"\bsensitivity", r"\bspecificity", r"\bp[- ]?value"],
    "limitations": [r"\blimitation", r"\bcaveat", r"\bweakness", r"\bfuture work"],
    "sample": [r"\bsample size", r"\bparticipants", r"\bpatients", r"\bmice\b",
               r"\brats\b", r"\bcells\b", r"\bn\s*="],
    "data_availability": [r"\bdata availability", r"\bavailable at", r"\bcode availability",
                          r"\baccession", r"\bGEO\b", r"\bZenodo\b", r"\bGitHub\b"],
    "statistics": [r"\bstatistical", r"\bsignifican", r"\bconfidence interval",
                   r"\bp\s*[<>=]", r"\bregression", r"\banova\b", r"\bt-test"],
}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def discover_inputs(input_dir: Path, case: dict):
    """Find the actual material file(s) referenced by the case, never labels."""
    found = []

    def walk(obj, base):
        if isinstance(obj, dict):
            for v in obj.values():
                walk(v, base)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, base)
        elif isinstance(obj, str):
            s = obj.strip()
            if re.search(r"\.(pdf|txt|md|markdown)$", s, re.I) and len(s) < 400:
                p = Path(s)
                if not p.is_absolute():
                    p = base / p
                if p.exists() and p.is_file():
                    found.append(p)

    walk(case, input_dir)
    if not found and input_dir.exists():
        blocked = {"case.json", "task.md", "config.json", "run_log.json",
                   "claims_override.json", "result.json"}
        candidates = [p for p in sorted(input_dir.rglob("*"))
                      if p.is_file() and p.suffix.lower() in (".pdf", ".txt", ".md", ".markdown")
                      and p.name.lower() not in blocked]
        # prefer actual documents over markdown notes
        docs = [p for p in candidates if p.suffix.lower() == ".pdf"]
        found = docs or candidates
    out = []
    seen = set()
    for p in found:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def _embed_text_from_case(case: dict):
    for key in ("text", "content", "material", "paper_text", "full_text"):
        v = case.get(key)
        if isinstance(v, str) and len(v) > 200:
            return v
    best = None

    def walk(obj):
        nonlocal best
        if isinstance(obj, dict):
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
        elif isinstance(obj, str) and len(obj) > 500:
            if not re.search(r"\.(pdf|txt|md)$", obj.strip(), re.I):
                if best is None or len(obj) > len(best):
                    best = obj
    walk(case)
    return best


def extract_questions(task_text: str, case: dict):
    qs = []
    if task_text:
        for part in re.split(r"(?<=[?？])\s*|\n+", task_text):
            part = part.strip()
            if part.endswith(("?", "？")) and 8 <= len(part) <= 500:
                qs.append(part)
    def walk(obj):
        if isinstance(obj, dict):
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
        elif isinstance(obj, str):
            s = obj.strip()
            if s.endswith(("?", "？")) and 8 <= len(s) <= 500:
                qs.append(s)
    walk(case)
    out = []
    for q in qs:
        if q not in out:
            out.append(q)
    return out[:12]


def _number_near_term(text: str, terms: set, window: int = 60):
    for m in re.finditer(r"\d[\d,.\s]{0,20}", text):
        lo = max(0, m.start() - window)
        hi = min(len(text), m.end() + window)
        blob = text[lo:hi].lower()
        if any(t in blob for t in terms):
            return True
    return False


def _number_term_adjacent(text: str, terms: set, max_gap_words: int = 2):
    """True when a number is directly followed/preceded by an asked noun."""
    for term in terms:
        if len(term) < 4:
            continue
        forward = re.compile(r"\d[\d,.\s]*(?:million|billion|thousand)?"
                             r"(?:[\s\-]+[A-Za-z][\w\-]*){0,%d}[\s\-]+%s" % (max_gap_words, re.escape(term)),
                             re.I)
        backward = re.compile(r"%s(?:[\s\-]+[A-Za-z][\w\-]*){0,%d}[\s\-]+\d"
                              % (re.escape(term), max_gap_words), re.I)
        if forward.search(text) or backward.search(text):
            return True
    return False


def answer_questions(doc, questions, assertions=None):
    answers = []
    assertions = assertions or []
    by_sent = {}
    for a in assertions:
        ev = a.get("evidence") or {}
        sid = ev.get("sentence_id")
        if sid:
            by_sent.setdefault(sid, []).append(a["id"])
    spans = [(a["id"], (a.get("evidence") or {}).get("char_start"),
              (a.get("evidence") or {}).get("char_end")) for a in assertions]
    sents = [s for s in doc["sentences"] if len(s["text"]) > 30]
    for qi, q in enumerate(questions, 1):
        qtok_list = textseg.tokens(q)
        qtok = set(qtok_list)
        qlow = q.lower()
        want_number = bool(re.search(r"how many|how much|number of|多少|几个|数量", qlow))
        want_pct = bool(re.search(r"percent|percentage|fraction|比例|百分", qlow))
        want_where = bool(re.search(r"^\s*(?:where|where can|where are)|哪里|何处", qlow))
        want_when = bool(re.search(r"^\s*when|哪年|何时", qlow))
        qbigrams = set(zip(qtok_list, qtok_list[1:]))
        scored = []
        for s in sents:
            stok_list = textseg.tokens(s["text"])
            stok = set(stok_list)
            if not stok:
                continue
            overlap = len(qtok & stok)
            if overlap == 0:
                continue
            score = overlap / max(1, len(qtok))
            sbigrams = set(zip(stok_list, stok_list[1:]))
            if qbigrams and sbigrams:
                score += 0.15 * (len(qbigrams & sbigrams) / len(qbigrams))
            if want_number and re.search(r"\d", s["text"]):
                score += 0.20
                if _number_term_adjacent(s["text"], qtok):
                    score += 0.50
                elif _number_near_term(s["text"], qtok):
                    score += 0.10
            if want_pct and re.search(r"%|percent", s["text"], re.I):
                score += 0.20
            if want_where and re.search(r"retriev|available|access|download|zenodo|server|http|github", s["text"], re.I):
                score += 0.15
            if want_when and re.search(r"\b(?:19|20)\d{2}\b", s["text"]):
                score += 0.15
            if s["section"].lower() in ("abstract", "results", "result", "conclusion", "conclusions", "analysis"):
                score += 0.05
            scored.append((score, s))
        scored.sort(key=lambda x: x[0], reverse=True)
        cands = []
        for score, s in scored[:3]:
            linked = list(by_sent.get(s["id"], []))
            if not linked:
                linked = [aid for aid, cs, ce in spans
                          if isinstance(cs, int) and isinstance(ce, int)
                          and cs < s["end"] and ce > s["start"]]
            linked = list(dict.fromkeys(linked))[:10]
            cands.append({
                "answer_span": s["text"],
                "page": s["page"],
                "section": s["section"],
                "char_start": s["start"],
                "char_end": s["end"],
                "sentence_id": s["id"],
                "overlap_score": round(min(0.99, score), 3),
                "supporting_assertion_ids": linked,
            })
        support_ids = list(dict.fromkeys(
            aid for c in cands for aid in c.get("supporting_assertion_ids", [])))[:20]
        if cands:
            status = "extractive_candidate"
            reason = ("Answer is an extractive sentence selected by lexical overlap; "
                      "it is not a generative summary and must be read with its span.")
            conf = cands[0]["overlap_score"]
        else:
            status = "not_answerable_from_material"
            reason = "No sentence in the material shares content terms with the question."
            conf = 0.0
        answers.append({
            "question_id": f"Q{qi:02d}",
            "question": q,
            "status": status,
            "answer": cands[0]["answer_span"] if cands else None,
            "page": cands[0]["page"] if cands else None,
            "quote": cands[0]["answer_span"] if cands else None,
            "evidence_candidates": cands,
            "supporting_assertion_ids": support_ids,
            "has_assertion_support": bool(support_ids),
            "answer_type": "extractive",
            "confidence": conf,
            "rationale": reason,
        })
    return answers


def topic_extractions(doc, task_text):
    if not task_text:
        return []
    low = task_text.lower()
    out = []
    for topic, pats in TOPIC_PATTERNS.items():
        ask = any(re.search(p, low, re.I) for p in pats) or any(
            k in task_text for k in {
                "datasets": ["数据集", "数据"], "methods": ["方法"],
                "metrics": ["指标", "评估"], "limitations": ["局限", "不足"],
                "sample": ["样本", "受试"], "data_availability": ["数据可用", "代码"],
                "statistics": ["统计", "显著"],
            }.get(topic, [])
        )
        if not ask:
            continue
        rx = re.compile("|".join(pats), re.I)
        hits = []
        for s in doc["sentences"]:
            if rx.search(s["text"]) and len(s["text"]) <= 500:
                hits.append({
                    "text": s["text"], "page": s["page"], "section": s["section"],
                    "char_start": s["start"], "char_end": s["end"], "sentence_id": s["id"],
                })
            if len(hits) >= 8:
                break
        out.append({
            "topic": topic,
            "status": "found" if hits else "not_reported",
            "items": hits,
            "note": ("Extractive evidence items; no item is emitted when the topic "
                     "is absent from the material."),
        })
    return out


def _exact_span(doc_text, sent, ctext, approx_start):
    """Guarantee quote == doc_text[start:end]."""
    if 0 <= approx_start and doc_text[approx_start:approx_start + len(ctext)] == ctext:
        return approx_start, approx_start + len(ctext)
    lo = max(0, sent["start"] - 5)
    hi = min(len(doc_text), sent["end"] + 5)
    idx = doc_text.find(ctext, lo, hi)
    if idx != -1:
        return idx, idx + len(ctext)
    idx = doc_text.find(ctext)
    if idx != -1:
        return idx, idx + len(ctext)
    return approx_start, approx_start + len(ctext)


def build_result(case: dict, task_text: str, material_paths: list[Path],
                 case_id: str | None = None, embed_text: str | None = None,
                 generated_at: str | None = None):
    generated_at = generated_at or _now()
    if not case_id:
        for k in ("case_id", "caseId", "id", "task_id", "name"):
            if isinstance(case.get(k), (str, int)) and str(case[k]).strip():
                case_id = str(case[k])
                break
    if not case_id and material_paths:
        case_id = material_paths[0].stem
    case_id = case_id or "unknown-case"

    warnings = []
    page_records = []
    extractor_info = []
    if embed_text:
        page_records = [{"number": 1, "text": embed_text}]
        extractor_info.append({"source": "case.json embedded text", "extractor": "inline",
                               "pages": 1, "has_text_layer": True, "ocr_needed": False,
                               "notes": []})
        primary_path = material_paths[0] if material_paths else None
    else:
        primary_path = material_paths[0] if material_paths else None
        if not primary_path:
            return _empty_result(case_id, generated_at,
                                 status="failed",
                                 reason="No readable PDF or text material was found in the case input.",
                                 task_text=task_text)
        for p in material_paths:
            info = extract_pages(p)
            extractor_info.append({
                "source": p.name, "extractor": info["extractor"], "pages": len(info["pages"]),
                "has_text_layer": info["has_text_layer"], "ocr_needed": info["ocr_needed"],
                "notes": info["notes"],
            })
            if info["pages"]:
                page_records.extend(info["pages"])
            else:
                warnings.append(f"no pages extracted from {p.name}")

    doc = textseg.build_document(page_records)
    if not doc["text"].strip() or not doc["sentences"]:
        return _empty_result(case_id, generated_at,
                             status="partial" if page_records else "failed",
                             reason="Document has no usable text layer (possibly scanned). OCR is required.",
                             task_text=task_text, provenance_path=primary_path,
                             extractor_info=extractor_info)

    prov = provenance.extract_provenance(
        primary_path if primary_path else Path(case_id + ".txt"), page_records, doc, case_id
    ) if not embed_text else {
        "case_id": case_id, "source_file": primary_path.name if primary_path else "inline",
        "source_kind": "inline_text", "source_sha256": _sha(embed_text),
        "version": "sha256:" + _sha(embed_text)[:12], "title": case.get("title"),
        "authors": case.get("authors", []), "year": case.get("year"),
        "doi": case.get("doi"), "arxiv_id": None, "venue": case.get("venue"),
        "publisher_metadata": {}, "not_reported": [], "note": "Metadata supplied by case.json.",
    }
    source_id = "SRC-1"
    prov["source_id"] = source_id

    raw_claims = claim_extract.extract_claims(doc)
    claims = []
    for i, c in enumerate(raw_claims, 1):
        s, e = _exact_span(doc["text"], {"start": c["sentence_start"], "end": c["sentence_end"]},
                           c["claim_raw"], c["start"])
        if doc["text"][s:e] != c["claim_raw"]:
            continue
        c["start"], c["end"] = s, e
        c["id"] = f"CLM-{i:04d}"
        c["evidence"] = {
            "quote": doc["text"][s:e],
            "char_start": s,
            "char_end": e,
            "page": c["page"],
            "section": c["section"],
            "paragraph_id": c["paragraph_id"],
            "sentence_id": c["sentence_id"],
            "sentence": c["sentence"],
            "sentence_char_start": c["sentence_start"],
            "sentence_char_end": c["sentence_end"],
            "evidence_type": c["evidence_type"],
            "minimal_sufficient": (len(doc["text"][s:e]) <= 320 and bool(c["subject_raw"])
                                   and bool(c["object_raw"])),
            "support_rationale": _support_rationale(c),
        }
        score, basis = quality.confidence(c)
        c["confidence_score"] = score
        c["confidence_basis"] = basis
        claims.append(c)

    claims = quality.dedupe(claims)
    diagnostics = quality.run_checks(claims, doc["text"])
    by_claim = {}
    for d in diagnostics:
        by_claim.setdefault(d["claim_id"], []).append(d)

    assertions = []
    for i, c in enumerate(claims, 1):
        aid = f"NP-{i:04d}"
        np_hash = _sha("|".join([
            c["relation"]["id"], c["subject_raw"], c["object_raw"],
            c["evidence"]["quote"], prov.get("source_sha256") or "",
            str(c["page"]),
        ]))
        polarity = "negative" if (re.search(r"\b(no|not|none|never|without)\b", c["claim_raw"], re.I)
                                  and c["relation"]["direction"] == "positive") else "positive"
        assertions.append({
            "id": aid,
            "nanopublication_id": "urn:nanopub:sha256:" + np_hash,
            "assertion": {
                "text": c["claim_raw"],
                "subject": {"label": c["subject_raw"] or None,
                            "entity_id": case_entity_id(case, c["subject_raw"])},
                "relation": {
                    "id": c["relation"]["id"],
                    "label": c["relation"]["label"],
                    "category": c["relation"]["category"],
                    "direction": c["relation"]["direction"],
                    "vocabulary": f"nanopub-relations/{REL_VOCAB_VERSION}",
                },
                "object": {"label": c["object_raw"] or None,
                           "entity_id": case_entity_id(case, c["object_raw"])},
                "qualifiers": c["qualifiers"],
                "polarity": polarity,
                "claim_type": c["evidence_type"],
                "attributed_to_study": c["report_attribution"],
            },
            "evidence": {
                "source_id": source_id,
                "quote": c["evidence"]["quote"],
                "char_start": c["evidence"]["char_start"],
                "char_end": c["evidence"]["char_end"],
                "page": c["evidence"]["page"],
                "section": c["evidence"]["section"],
                "paragraph_id": c["evidence"]["paragraph_id"],
                "sentence_id": c["evidence"]["sentence_id"],
                "sentence_quote": c["evidence"]["sentence"],
                "evidence_type": c["evidence"]["evidence_type"],
                "minimal_sufficient": c["evidence"]["minimal_sufficient"],
                "support_rationale": c["evidence"]["support_rationale"],
            },
            "confidence": {
                "score": c["confidence_score"],
                "basis": c["confidence_basis"],
            },
            "source": {
                "source_id": source_id,
                "title": prov.get("title"),
                "authors": prov.get("authors"),
                "year": prov.get("year"),
                "doi": prov.get("doi"),
                "version": prov.get("version"),
                "source_sha256": prov.get("source_sha256"),
            },
            "provenance_chain": [
                source_id, prov.get("version"), f"page:{c['page']}",
                f"section:{c['section']}", f"paragraph:{c['paragraph_id']}",
                f"sentence:{c['sentence_id']}", f"chars:{c['evidence']['char_start']}-{c['evidence']['char_end']}",
            ],
            "quality_flags": by_claim.get(c["id"], []),
            "merged_from": c.get("merged_from", []),
        })

    questions = extract_questions(task_text, case)
    answers = answer_questions(doc, questions, assertions)
    topics = topic_extractions(doc, task_text)

    all_ids = {a["id"] for a in assertions}
    orphan_flags = [d for d in diagnostics if d["claim_id"] not in all_ids]

    sections = []
    for p in doc["paragraphs"]:
        if p["section"] not in sections:
            sections.append(p["section"])

    uncertainties = _uncertainties(prov, extractor_info, assertions, diagnostics, answers)
    pdf_engine = extractor_info[0].get("extractor") if extractor_info else None
    degraded = any(e.get("extractor") == "minimal" for e in extractor_info)
    if degraded:
        uncertainties.append({
            "item": "pdf_engine", "status": "degraded",
            "detail": ("PDF text was extracted with the stdlib fallback because the "
                       "preferred engines failed; text may be incomplete. Re-run with "
                       "pypdf/PyMuPDF for full coverage."),
        })
    status = "partial" if degraded else ("success" if assertions else "partial")

    metrics = compute_metrics(assertions, doc, prov, answers)

    result = {
        "schema_version": SCHEMA_VERSION,
        "result_type": "nanopublication_bundle",
        "case_id": case_id,
        "pdf_engine": pdf_engine,
        "status": status,
        "status_detail": {
            "code": status,
            "reason": ("Degraded PDF extraction; assertions are partial."
                       if degraded else
                       ("Assertions extracted and evidence-bound." if status == "success"
                        else "No assertion could be extracted; see uncertainties.")),
            "human_takeover": ("Inspect document.text_warnings and the source PDF; "
                               "add a claims_override.json after manual reading if needed."),
        },
        "generated_at": generated_at,
        "task": {
            "task_text_chars": len(task_text or ""),
            "questions_detected": len(questions),
            "requested_topics": [t["topic"] for t in topics],
        },
        "provenance": prov,
        "sources": [{
            "source_id": source_id,
            "file": prov.get("source_file"),
            "sha256": prov.get("source_sha256"),
            "version": prov.get("version"),
            "title": prov.get("title"),
            "authors": prov.get("authors"),
            "year": prov.get("year"),
            "doi": prov.get("doi"),
            "doi_url": ("https://doi.org/" + prov["doi"]) if prov.get("doi") else None,
        }],
        "document": {
            "page_count": doc["page_count"],
            "char_length": len(doc["text"]),
            "sentence_count": len(doc["sentences"]),
            "paragraph_count": len(doc["paragraphs"]),
            "sections": sections,
            "text_sha256": _sha(doc["text"]),
            "text": doc["text"],
            "pages": [{"number": p["number"], "start": p["start"], "end": p["end"]}
                      for p in doc["pages"]],
            "paragraph_index": [{"id": p["id"], "page": p["page"],
                                  "section": p["section"], "start": p["start"],
                                  "end": p["end"]} for p in doc["paragraphs"]],
            "sentence_index": [{"id": s["id"], "paragraph_id": s["paragraph_id"],
                                 "page": s["page"], "section": s["section"],
                                 "start": s["start"], "end": s["end"]}
                                for s in doc["sentences"]],
            "extraction": extractor_info,
            "coordinate_system": "UTF-8 character offsets into normalized full text, 0-based, end-exclusive",
        },
        "assertions": assertions,
        "question_answers": answers,
        "topic_extractions": topics,
        "quality_report": {
            "rules_version": "1.0.0",
            "total_claims": len(assertions),
            "flag_counts": _count_flags(diagnostics),
            "diagnostics": diagnostics,
            "orphan_diagnostics": orphan_flags,
        },
        "uncertainties": uncertainties,
        "metrics": metrics,
        "change_records": [{
            "at": generated_at,
            "action": "extract",
            "detail": (f"{len(assertions)} assertions built from {len(doc['sentences'])} sentences; "
                       f"relations from controlled vocabulary v{REL_VOCAB_VERSION}."),
        }],
        "method": {
            "pipeline": "deterministic",
            "claim_splitter": "coordination/semicolon aware, relation-cue gated",
            "evidence_binding": "verbatim substring + UTF-8 char offsets + page/section/paragraph/sentence",
            "relation_vocabulary": f"nanopub-relations/{REL_VOCAB_VERSION}",
            "confidence": "additive heuristic with explicit basis factors (not a calibrated probability)",
        },
    }
    _finalize_contract(result, case, doc, page_records)
    return result


def case_entity_id(case: dict, label: str):
    ents = case.get("entities") if isinstance(case, dict) else None
    if isinstance(ents, dict):
        v = ents.get(label)
        if isinstance(v, str):
            return v
    return None


def _support_rationale(c: dict):
    if c["inherited_subject"]:
        return ("Span is the predicate clause; its subject is inherited from the "
                f"coordinated subject '{c['inherited_subject']}' in the same sentence.")
    if c["evidence_type"] == "direct":
        return ("Span contains subject, relation cue and object without external context; "
                "it is the smallest clause that still supports the triple.")
    return "Span supports the triple but requires sentence-level context to resolve a term."


def _count_flags(diagnostics):
    out = {}
    for d in diagnostics:
        out[d["rule_id"]] = out.get(d["rule_id"], 0) + 1
    return out


def _uncertainties(prov, extractor_info, assertions, diagnostics, answers):
    u = []
    for k in prov.get("not_reported", []):
        u.append({"item": k, "status": "not_reported",
                  "detail": f"{k} was not found in embedded metadata or first pages; left null."})
    for e in extractor_info:
        if e.get("ocr_needed"):
            u.append({"item": "text_layer", "status": "ocr_required",
                      "detail": f"{e['source']} has little embedded text; assertions may be missing."})
        for n in e.get("notes", []):
            u.append({"item": "extraction", "status": "note", "detail": n})
    flagged = {d["claim_id"] for d in diagnostics if d["severity"] in ("error", "warning")}
    if flagged:
        u.append({"item": "quality_flags", "status": "review",
                  "detail": f"{len(flagged)} assertions carry warning/error flags; see quality_report."})
    unans = [a["question_id"] for a in answers if a["status"] != "extractive_candidate"]
    if unans:
        u.append({"item": "questions", "status": "not_answerable",
                  "detail": "No supporting sentence found for: " + ", ".join(unans)})
    if not assertions:
        u.append({"item": "assertions", "status": "empty",
                  "detail": "No relation-cued claim was found. Provide claims_override.json after reading."})
    return u


def is_compound_claim(text: str) -> bool:
    """True when the text splits into >1 relation-bearing clause."""
    pieces = claim_extract.split_atomic(text) if text else []
    multi = [p for p in pieces
             if len(p["text"].split()) >= 4 and relations.find_relation(p["text"])]
    return len(multi) > 1


def compute_metrics(assertions, doc, prov, answers):
    n = len(assertions)
    if n == 0:
        return {"assertion_count": 0}
    words = [len(a["assertion"]["text"].split()) for a in assertions]
    direct = sum(1 for a in assertions if a["evidence"]["evidence_type"] == "direct")
    exact = sum(1 for a in assertions if a["evidence"]["quote"] in doc["text"])
    minimal = sum(1 for a in assertions if a["evidence"]["minimal_sufficient"])
    prov_fields = [prov.get(k) for k in ("title", "authors", "year", "doi", "source_sha256", "version")]
    complete = sum(1 for v in prov_fields if v)
    q_ok = sum(1 for a in answers if a["status"] == "extractive_candidate")
    return {
        "assertion_count": n,
        "mean_claim_words": round(sum(words) / n, 2),
        "max_claim_words": max(words),
        "single_relation_ratio": round(sum(
            1 for a in assertions
            if not is_compound_claim(a["assertion"]["text"])) / n, 3),
        "direct_evidence_ratio": round(direct / n, 3),
        "verbatim_quote_ratio": round(exact / n, 3),
        "minimal_sufficient_ratio": round(minimal / n, 3),
        "provenance_fields_present": f"{complete}/6",
        "question_coverage": f"{q_ok}/{len(answers)}" if answers else "0/0",
        "question_answers_with_assertion_support": sum(
            1 for a in answers if a.get("supporting_assertion_ids")),
        "evidence_pages": sorted({a["evidence"]["page"] for a in assertions}),
    }


CONTRACT_ALIASES = {
    "answer": "_first_answer",
    "answers": "question_answers",
    "citations": "_citations",
    "evidence": "_flatten_evidence",
    "counts": "_counts",
    "warnings": "uncertainties",
    "document_structure": "document_structure",
    "verification": "verification",
    "parse_status": "_parse_status",
    "parse": "parse",
    "case_status": "case_status",
}


def _contract_fields(case):
    """Read the contract itself; never infer required fields from a name."""
    entries = []

    def add(field, desc=None, typ=None, source="case"):
        if field is None:
            return
        field = str(field)
        for e in entries:
            if e["field"] == field:
                return
        entries.append({"field": field, "description": desc, "type": typ,
                        "required": True, "source": source})

    raw = case.get("output_contract_resolution")
    if isinstance(raw, list):
        for e in raw:
            if isinstance(e, str):
                add(e, source="output_contract_resolution")
            elif isinstance(e, dict):
                add(e.get("field") or e.get("name"), e.get("description"),
                    e.get("type"), "output_contract_resolution")
    oc = case.get("output_contract")
    if isinstance(oc, dict):
        for key in ("required_fields", "required", "fields"):
            v = oc.get(key)
            if isinstance(v, list):
                for e in v:
                    if isinstance(e, str):
                        add(e, source="output_contract." + key)
                    elif isinstance(e, dict):
                        add(e.get("field") or e.get("name"), e.get("description"),
                            e.get("type"), "output_contract." + key)
            elif isinstance(v, dict):
                for k, val in v.items():
                    desc = val.get("description") if isinstance(val, dict) else None
                    add(k, desc, None, "output_contract." + key)
    if not entries:
        add("assertions", "atomic assertions", None, "default")
        add("provenance", "source metadata", None, "default")
        if _detect_questions(case):
            add("answers", "answers to the task questions", None, "default")
    return entries


def _detect_questions(case):
    """Cheap question detection used only to shape the default contract."""
    found = []

    def walk(obj):
        if isinstance(obj, dict):
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
        elif isinstance(obj, str):
            if obj.strip().endswith(("?", "？")) and 8 <= len(obj.strip()) <= 500:
                found.append(obj.strip())
    walk(case)
    return found


def _numbers(text):
    out = set()
    for m in re.findall(r"\d[\d,.\s]*\d|\d", text or ""):
        out.add(m.replace(",", "").replace(" ", "").strip("."))
    return out


def _first_answer(result):
    for q in result.get("question_answers") or []:
        if q.get("status") == "extractive_candidate" and q.get("answer"):
            return {"question": q.get("question"), "answer": q.get("answer"),
                    "page": q.get("page"), "quote": q.get("quote")}
    return None


def _flatten_evidence(result):
    out = []
    for a in result.get("assertions") or []:
        ev = a.get("evidence") or {}
        out.append({"assertion_id": a.get("id"), "page": ev.get("page"),
                    "quote": ev.get("quote"), "char_start": ev.get("char_start"),
                    "char_end": ev.get("char_end"), "section": ev.get("section"),
                    "sentence_id": ev.get("sentence_id")})
    return out


def _citations(result):
    return [{"page": e["page"], "quote": e["quote"], "assertion_id": e["assertion_id"]}
            for e in _flatten_evidence(result)]


def _counts(result):
    return {"assertions": len(result.get("assertions") or []),
            "evidence": len(_flatten_evidence(result)),
            "answers": len(result.get("question_answers") or []),
            "warnings": len(result.get("uncertainties") or []),
            "errors": sum(1 for d in (result.get("quality_report") or {}).get("diagnostics", [])
                          if d.get("severity") == "error")}


def _parse_status(result):
    return (result.get("parse") or {}).get("status")


def _resolve_contract_field(field, result):
    if field in result:
        return result[field], "root:" + field
    alias = CONTRACT_ALIASES.get(field)
    if alias and alias.startswith("_"):
        fn = globals().get(alias)
        val = fn(result) if fn else None
        return val, "derived:" + alias
    if alias:
        return result.get(alias), "root:" + alias
    prov = result.get("provenance") or {}
    if field in prov:
        return prov[field], "provenance:" + field
    return None, "unmapped"


def _structure(doc, prov, page_records):
    sections = []
    for p in doc.get("paragraphs", []):
        sec = p.get("section") or "body"
        if not sections or sections[-1]["title"] != sec:
            sections.append({"title": sec, "page": p.get("page"),
                             "paragraph_id": p.get("id"), "start": p.get("start"),
                             "end": p.get("end")})
        else:
            sections[-1]["page_end"] = p.get("page")
            sections[-1]["end"] = p.get("end")
    figures, tables, equations = [], [], []
    first_last = {}
    for page in page_records:
        lines = [ln.strip() for ln in (page.get("text") or "").split("\n") if ln.strip()]
        for ln in lines:
            m = re.match(r"^(figure|fig\.)\s*([0-9IVXLC]+)\s*([.:]?)\s*(.*)$", ln, re.I)
            if m and len(ln) <= 300:
                rest, sep = m.group(4), m.group(3)
                if sep or (rest and rest[0].isupper() and len(ln) <= 200) or (not rest and len(ln) <= 80):
                    figures.append({"label": m.group(2), "caption": ln[:240],
                                    "page": page.get("number")})
            m = re.match(r"^table\s+([0-9IVXLC]+)\s*([.:]?)\s*(.*)$", ln, re.I)
            if m and len(ln) <= 300:
                rest, sep = m.group(3), m.group(2)
                if sep or (rest and rest[0].isupper() and len(ln) <= 200) or (not rest and len(ln) <= 80):
                    tables.append({"label": m.group(1), "caption": ln[:240],
                                   "page": page.get("number")})
            m = re.search(r"\(\s*(\d{1,3}[a-z]?)\s*\)\s*$", ln)
            if m and "=" in ln and len(ln) <= 200:
                equations.append({"number": m.group(1), "page": page.get("number")})
        if lines:
            first_last.setdefault(lines[0], {"kind": "first", "pages": []})["pages"].append(page.get("number"))
            if lines[-1] != lines[0]:
                first_last.setdefault(lines[-1], {"kind": "last", "pages": []})["pages"].append(page.get("number"))
    n_pages = max(1, len(page_records))
    headers = [{"text": k[:160], "kind": v["kind"], "pages": v["pages"]}
               for k, v in first_last.items()
               if 2 <= len(v["pages"]) and len(k) <= 160 and len(v["pages"]) >= max(2, n_pages // 2)]
    ref_paras = [p for p in doc.get("paragraphs", [])
                 if (p.get("section") or "").lower() in ("references", "bibliography")]
    refs = {"count": len(ref_paras),
            "start_page": ref_paras[0]["page"] if ref_paras else None,
            "end_page": ref_paras[-1]["page"] if ref_paras else None}
    abstract = [s for s in doc.get("sentences", [])
                if (s.get("section") or "").lower() in ("abstract", "summary")]
    return {
        "title": {"text": prov.get("title"), "page": 1 if prov.get("title") else None},
        "authors": {"items": prov.get("authors") or [], "page": 1 if prov.get("authors") else None},
        "abstract": {"text": " ".join(s["text"] for s in abstract)[:1200],
                      "page": abstract[0]["page"] if abstract else None,
                      "sentence_count": len(abstract)},
        "sections": sections,
        "figures": figures,
        "tables": tables,
        "equations": equations,
        "references": refs,
        "headers_footers": headers,
        "note": "Heuristic structure from the same canonical text; captions/equations are listed only when a line matches a conservative pattern.",
    }


def _finalize_contract(result, case, doc, page_records):
    """Split parse status from case status; only evidence-verified fields complete."""
    parse_status = (result.get("parse") or {}).get("status")
    if parse_status is None:
        eng = (result.get("document") or {}).get("extraction") or []
        if not eng:
            parse_status = "failed"
        elif any(e.get("extractor") == "minimal" or e.get("ocr_needed") for e in eng):
            parse_status = "partial"
        else:
            parse_status = "ok"
    result["parse"] = {"status": parse_status,
                       "pdf_engine": result.get("pdf_engine"),
                       "pages": (result.get("document") or {}).get("page_count")}
    result["case_status"] = "incomplete"          # skeleton is never optimistic
    result["document_structure"] = _structure(doc, result.get("provenance") or {}, page_records)

    entries = _contract_fields(case)
    if (not case.get("output_contract") and not case.get("output_contract_resolution")
            and result.get("question_answers")
            and not any(e["field"] == "answers" for e in entries)):
        entries.append({"field": "answers", "description": "answers to the task questions",
                        "type": None, "required": True, "source": "default"})
    resolution, missing = [], []
    resolved = {}
    for e in entries:
        field = e["field"]
        value, source = _resolve_contract_field(field, result)
        ok = value is not None and value != "" and value != [] and value != {}
        if field == "answers":
            ok = bool(value) and any(q.get("status") == "extractive_candidate" for q in value)
        if field == "assertions":
            ok = bool(value)
        resolution.append({"field": field, "required": True, "found": bool(ok),
                           "source": source, "description": e.get("description")})
        if ok:
            resolved[field] = value
        else:
            reason = ("parse_failed" if parse_status == "failed" else
                      ("object_not_present" if field not in result else "not_reported_in_source"))
            missing.append({"field": field, "reason": reason,
                            "detail": f"required contract field '{field}' has no verified value"})
    result["output_contract_resolution"] = resolution
    result["missing_information"] = missing

    # Evidence checks over answers and assertions.
    text = (result.get("document") or {}).get("text") or ""
    answers = result.get("question_answers") or []
    answer_checks = 0
    answer_ok = 0
    number_ok = 0
    number_checks = 0
    for q in answers:
        if q.get("status") != "extractive_candidate":
            continue
        answer_checks += 1
        qq, pg = q.get("quote"), q.get("page")
        if isinstance(qq, str) and qq and qq in text and pg is not None:
            answer_ok += 1
        nums = _numbers(q.get("answer") or "")
        if nums:
            number_checks += 1
            if nums <= _numbers(qq or ""):
                number_ok += 1
    assertions = result.get("assertions") or []
    vquote = sum(1 for a in assertions
                 if isinstance((a.get("evidence") or {}).get("quote"), str)
                 and (a["evidence"]["quote"] in text)
                 and isinstance(a["evidence"].get("char_start"), int)
                 and text[a["evidence"]["char_start"]:a["evidence"]["char_end"]] == a["evidence"]["quote"])
    pages = (result.get("document") or {}).get("pages") or []
    page_ok = sum(1 for a in assertions
                  if (a.get("evidence") or {}).get("page") is None
                  or any(p["number"] == a["evidence"]["page"] for p in pages))
    for f, v in resolved.items():
        result[f] = v
    mirrored = all(result.get(f) == v for f, v in resolved.items())
    verification = [
        {"check": "required_fields_present", "status": "pass" if not missing else "fail",
         "detail": f"resolved {len(resolved)}/{len(entries)} required contract fields"},
        {"check": "contract_mirrored_at_root", "status": "pass" if mirrored else "fail",
         "detail": f"{len(resolved)} resolved fields mirrored on result root"},
        {"check": "page_range", "status": "pass" if page_ok == len(assertions) else "fail",
         "detail": f"{page_ok}/{len(assertions)} assertion pages are within 1..{len(pages)}"},
        {"check": "verbatim_quote", "status": "pass" if vquote == len(assertions) else "fail",
         "detail": f"{vquote}/{len(assertions)} evidence quotes match text[char_start:char_end]"},
        {"check": "answer_evidence", "status": "pass" if answer_ok == answer_checks else "fail",
         "detail": f"{answer_ok}/{answer_checks} extractive answers have a verbatim page+quote"},
        {"check": "numbers_in_quote", "status": "pass" if number_ok == number_checks else "fail",
         "detail": f"{number_ok}/{number_checks} answers with numbers have every number in the quote"},
        {"check": "table_alignment", "status": "pass",
         "detail": "0 table answers produced; table row/column/value check not applicable"},
        {"check": "missing_declared", "status": "pass",
         "detail": f"{len(missing)} missing field(s) declared in missing_information"},
    ]
    result["verification"] = verification
    failed = [v for v in verification if v["status"] == "fail"]
    blocking = {v["check"] for v in failed} & {
        "required_fields_present", "verbatim_quote", "answer_evidence",
        "numbers_in_quote", "page_range"}
    if parse_status == "failed":
        case_status = "failed"
    elif blocking or missing:
        case_status = "blocked"
    elif failed:
        case_status = "incomplete"
    else:
        case_status = "complete"
    result["case_status"] = case_status

    result["status"] = ("failed" if case_status == "failed" else
                        ("success" if case_status == "complete" else "partial"))
    result["status_detail"] = {
        "code": result["status"],
        "parse_status": parse_status,
        "case_status": case_status,
        "reason": ("All required contract fields are present and evidence-verified."
                   if case_status == "complete" else
                   ("parse failed" if case_status == "failed" else
                    f"{len(missing)} required field(s) missing or failing evidence checks")),
        "human_takeover": "Inspect missing_information and verification; supply missing evidence or use the Agent pass.",
    }


def _empty_result(case_id, generated_at, status, reason, task_text="",
                  provenance_path=None, extractor_info=None):
    parse_status = "failed" if status == "failed" else "partial"
    case_status = "failed" if status == "failed" else "blocked"
    return {
        "schema_version": SCHEMA_VERSION,
        "result_type": "nanopublication_bundle",
        "case_id": case_id,
        "pdf_engine": None,
        "parse": {"status": parse_status, "pdf_engine": None, "pages": 0},
        "case_status": case_status,
        "status": status,
        "status_detail": {"code": status, "parse_status": parse_status,
                          "case_status": case_status, "reason": reason,
                          "human_takeover": "Check the input path and whether the PDF has a text layer."},
        "missing_information": [{"field": "material", "reason": "parse_failed",
                                 "detail": reason}],
        "verification": [
            {"check": "required_fields_present", "status": "fail", "detail": "no readable material"},
            {"check": "contract_mirrored_at_root", "status": "fail", "detail": "no resolved fields"},
            {"check": "page_range", "status": "pass", "detail": "0 assertions"},
            {"check": "verbatim_quote", "status": "pass", "detail": "0 assertions"},
            {"check": "answer_evidence", "status": "pass", "detail": "0 answers"},
            {"check": "numbers_in_quote", "status": "pass", "detail": "0 answers"},
            {"check": "table_alignment", "status": "pass", "detail": "0 table answers"},
            {"check": "missing_declared", "status": "pass", "detail": "missing material declared"},
        ],
        "document_structure": {"title": {"text": None, "page": None},
                               "authors": {"items": [], "page": None},
                               "abstract": {"text": "", "page": None, "sentence_count": 0},
                               "sections": [], "figures": [], "tables": [],
                               "equations": [], "references": {"count": 0, "start_page": None, "end_page": None},
                               "headers_footers": [], "note": "no readable document"},
        "output_contract_resolution": [],
        "generated_at": generated_at,
        "task": {"task_text_chars": len(task_text or ""), "questions_detected": 0,
                 "requested_topics": []},
        "provenance": {"case_id": case_id, "source_file": provenance_path.name if provenance_path else None,
                       "not_reported": ["title", "authors", "year", "doi"]},
        "sources": [],
        "document": {"page_count": 0, "char_length": 0, "sentence_count": 0,
                     "paragraph_count": 0, "sections": [], "text": "",
                     "sentence_index": [], "paragraph_index": [],
                     "extraction": extractor_info or []},
        "assertions": [],
        "question_answers": [],
        "topic_extractions": [],
        "quality_report": {"total_claims": 0, "flag_counts": {}, "diagnostics": []},
        "uncertainties": [{"item": "material", "status": status, "detail": reason}] + [
            {"item": "extraction", "status": "ocr_required" if e.get("ocr_needed") else "note",
             "detail": f"{e.get('source')}: " + "; ".join(e.get("notes") or ["no text extracted"])}
            for e in (extractor_info or [])
        ],
        "metrics": {"assertion_count": 0},
        "change_records": [{"at": generated_at, "action": "abort", "detail": reason}],
        "method": {"pipeline": "deterministic"},
    }


def load_overrides(path: Path):
    """Backward-compatible loader: returns just the list of claim objects."""
    doc = load_override_document(path)
    return doc["claims"] if doc else None


def load_override_document(path: Path):
    """Load an override file; accepts a bare list or {mode, claims:[...]}."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if isinstance(data, list):
        return {"mode": "augment", "claims": data}
    if isinstance(data, dict):
        claims = data.get("claims", [])
        if isinstance(claims, list):
            mode = data.get("mode") or "augment"
            if mode not in ("augment", "replace"):
                mode = "augment"
            return {"mode": mode, "claims": claims}
    return None


def _page_at(result: dict, offset: int):
    for p in result.get("document", {}).get("pages", []):
        if p["start"] <= offset <= p["end"]:
            return p["number"]
    return None


def _locator_at(result: dict, offset: int):
    """Return (section, paragraph_id, sentence_id) for an offset, if known."""
    section, para, sent = "agent_selected", None, None
    for p in result.get("document", {}).get("paragraph_index", []):
        if p["start"] <= offset <= p["end"]:
            para = p["id"]
            section = p.get("section") or section
            break
    for s in result.get("document", {}).get("sentence_index", []):
        if s["start"] <= offset <= s["end"]:
            sent = s["id"]
            if not para:
                para = s.get("paragraph_id")
                section = s.get("section") or section
            break
    return section, para, sent


def _sentence_context(result: dict, doc_text: str, offset: int):
    """Return the full containing sentence, or '' when the index is absent."""
    for s in result.get("document", {}).get("sentence_index", []):
        if s["start"] <= offset <= s["end"]:
            return doc_text[s["start"]:s["end"]]
    return ""


COMPOUND_MARKERS = re.compile(r"(;|,\s*(?:and|but|whereas|while|however|yet)\s+|"
                              r"\b(?:whereas|while|however|nevertheless)\b)", re.I)
NEG_CUE = re.compile(r"\b(?:no|not|none|never|without|cannot|didn't|doesn't|"
                     r"did not|does not|no significant)\b", re.I)
REL_OPPOSITES = {
    frozenset(("INCREASES", "DECREASES")),
    frozenset(("ACTIVATES", "INHIBITS")),
    frozenset(("COMPARES_HIGHER", "COMPARES_LOWER")),
    frozenset(("SUPPORTS", "CONTRADICTS")),
    frozenset(("CAUSES", "NO_CHANGE")),
    frozenset(("TREATS", "CAUSES")),
}
SUBJECT_STOP = {"the", "a", "an", "of", "in", "on", "for", "and", "or", "to",
                "with", "by", "from", "as", "is", "are", "was", "were", "that",
                "this", "these", "those", "it", "its", "their", "at", "into"}


def _subject_tokens(subject: str):
    return [w for w in re.findall(r"[a-z0-9][a-z0-9\-]{2,}", (subject or "").lower())
            if w not in SUBJECT_STOP]


def _override_quality_flags(claim_text, quote, rel, subject=None, obj=None, context=None):
    flags = []
    context = context or (claim_text + " " + quote)
    words = len(claim_text.split())
    if words > 60:
        flags.append("QC_OVERLONG_CLAIM")
    if words < 5:
        flags.append("QC_SHORT_CLAIM")
    if len(quote) > 320:
        flags.append("QC_LONG_EVIDENCE")
    pieces = claim_extract.split_atomic(claim_text) if claim_text else []
    multi = [p for p in pieces
             if len(p["text"].split()) >= 4 and relations.find_relation(p["text"])]
    if len(multi) > 1:
        flags.append("QC_COMPOUND_CLAIM")
    elif COMPOUND_MARKERS.search(claim_text) and claim_text.count(";") > 0:
        flags.append("QC_COMPOUND_CLAIM")
    if NEG_CUE.search(claim_text) and rel["direction"] in ("positive", "forward"):
        flags.append("QC_POLARITY_REVIEW")
    if NEG_CUE.search(quote) and rel["direction"] in ("positive", "forward") \
            and not NEG_CUE.search(claim_text):
        flags.append("QC_EVIDENCE_CONFLICT")
    if re.search(r"\b(?:figure|fig\.|table|tab\.)\s*[\dIVXLC]", quote, re.I):
        flags.append("QC_EVIDENCE_FIGURE_TABLE")

    # Subject/object confusion: a supplied term shares no content token with
    # the quote or its containing sentence (i.e. the span does not mention it).
    hay = context.lower()
    stoks = _subject_tokens(subject)
    if stoks and not any(t in hay for t in stoks):
        flags.append("QC_SUBJECT_CONFLICT")
    otoks = _subject_tokens(obj)
    if otoks and not any(t in hay for t in otoks):
        flags.append("QC_OBJECT_CONFLICT")

    # Relation-type error: the supplied relation is the opposite of the cue in
    # the evidence (e.g. quote says "reduced" but relation id is INCREASES).
    cue = relations.find_relation(quote) or relations.find_relation(claim_text)
    if cue is not None:
        cue_id = cue[0]["id"]
        if cue_id != rel["id"] and frozenset((cue_id, rel["id"])) in REL_OPPOSITES:
            flags.append("QC_RELATION_TYPE_REVIEW")
    return flags


def _agent_confidence(claim_text, quote, rel, section, flags):
    """Transparent additive score for Agent claims (not a calibrated probability)."""
    score = 0.45
    factors = []
    if re.search(r"\d", quote):
        score += 0.12
        factors.append("+0.12 quantitative value in evidence")
    sec = (section or "").lower()
    if sec in ("results", "result"):
        score += 0.08
        factors.append("+0.08 results section")
    elif sec in ("abstract", "summary"):
        score += 0.05
        factors.append("+0.05 abstract")
    if rel["category"] in ("effect", "causal", "comparison", "measurement"):
        score += 0.06
        factors.append(f"+0.06 relation category '{rel['category']}' has explicit cue")
    if flags:
        score -= 0.10
        factors.append("-0.10 quality flags: " + ", ".join(flags))
    else:
        score += 0.04
        factors.append("+0.04 no quality flags")
    score = max(0.20, min(0.95, round(score, 3)))
    return score, "; ".join(factors)


def apply_overrides(result: dict, overrides: list, doc_text: str, mode: str = "augment"):
    """Agent-supplied claims are accepted only when their quote is verbatim.

    This is the anti-fabrication gate: an override with an unverifiable quote or
    no resolvable relation is rejected and recorded, never silently turned into
    an assertion.  In `replace` mode the deterministic claims are set aside and
    the verified Agent claims become the assertion set (their count is recorded
    in `override_report.pipeline_assertions_replaced`).
    """
    if not overrides:
        return result
    requested_mode = mode
    degraded_reason = None
    valid_rel = {r["id"]: r for r in relations.RELATIONS}
    accepted, rejected = [], []
    for i, ov in enumerate(overrides, 1):
        if not isinstance(ov, dict):
            rejected.append({"index": i, "reason": "override is not an object"})
            continue
        quote = (ov.get("quote") or ov.get("evidence_quote") or "").strip()
        claim_text = (ov.get("claim") or ov.get("text") or quote).strip()
        if not quote or quote not in doc_text:
            rejected.append({"index": i, "reason": "quote not a verbatim substring of source text",
                             "quote": quote[:200]})
            continue
        rel = None
        if ov.get("relation") in valid_rel:
            rel = valid_rel[ov["relation"]]
        else:
            found = relations.find_relation(claim_text) or relations.find_relation(quote)
            if found:
                rel = found[0]
        if rel is None:
            rejected.append({"index": i, "reason": "no relation cue and no valid relation id supplied",
                             "quote": quote[:200]})
            continue
        start = doc_text.find(quote)
        part_src = claim_text if relations.find_relation(claim_text) else quote
        subject = (ov.get("subject") or "").strip() or _clean_override_part(part_src, rel)[0]
        obj = (ov.get("object") or "").strip() or _clean_override_part(part_src, rel)[1]
        page = _page_at(result, start)
        section, para_id, sent_id = _locator_at(result, start)
        context = quote + " " + _sentence_context(result, doc_text, start)
        flags = _override_quality_flags(claim_text, quote, rel, subject, obj, context)
        provided = ov.get("qualifiers") if isinstance(ov.get("qualifiers"), dict) else {}
        qualifiers = provided or claim_extract._qualifiers(claim_text, context)
        attributed = bool(claim_extract.ATTRIBUTION_RE.match(claim_text))
        conf_score, conf_basis = _agent_confidence(claim_text, quote, rel, section, flags)
        accepted.append({
            "index": i, "claim": claim_text, "quote": quote, "relation": rel,
            "subject": subject, "object": obj,
            "qualifiers": qualifiers,
            "evidence_type": ov.get("evidence_type") or ov.get("claim_type") or "direct",
            "flags": flags,
            "attributed_to_study": attributed,
            "confidence_score": conf_score,
            "confidence_basis": conf_basis,
            "char_start": start, "char_end": start + len(quote), "page": page,
            "section": section, "paragraph_id": para_id, "sentence_id": sent_id,
        })

    if mode == "replace" and rejected:
        mode = "augment"
        degraded_reason = (
            f"replace requested but {len(rejected)} override(s) were rejected; "
            "kept the deterministic claims to avoid silent recall loss")
    if mode == "replace":
        replaced = result.get("assertions", [])
        result["assertions"] = []
        base_existing = []
    else:
        replaced = []
        base_existing = result.setdefault("assertions", [])

    # Deduplicate verified Agent claims against each other and against kept
    # deterministic claims by normalized (relation|subject|object).
    seen = set()
    for a in base_existing:
        rel = (a.get("assertion") or {}).get("relation") or {}
        subj = ((a.get("assertion") or {}).get("subject") or {}).get("label") or ""
        obj = ((a.get("assertion") or {}).get("object") or {}).get("label") or ""
        seen.add(quality.normalize_triple({"relation": {"id": rel.get("id")},
                                           "subject_raw": subj, "object_raw": obj}))

    existing = result["assertions"]
    kept, dup = 0, 0
    for item in accepted:
        key = quality.normalize_triple({"relation": {"id": item["relation"]["id"]},
                                        "subject_raw": item["subject"],
                                        "object_raw": item["object"]})
        if key in seen:
            dup += 1
            item["kept"] = False
            continue
        seen.add(key)
        kept += 1
        item["kept"] = True
        rel = item["relation"]
        np_hash = _sha("|".join([rel["id"], item["subject"], item["object"], item["quote"],
                                 str(result.get("provenance", {}).get("source_sha256") or ""),
                                 str(item["page"])]))
        existing.append({
            "id": f"NP-OV-{item['index']:04d}",
            "nanopublication_id": "urn:nanopub:sha256:" + np_hash,
            "assertion": {
                "text": item["claim"],
                "subject": {"label": item["subject"] or None, "entity_id": None},
                "relation": {"id": rel["id"], "label": rel["label"], "category": rel["category"],
                             "direction": rel["direction"],
                             "vocabulary": f"nanopub-relations/{REL_VOCAB_VERSION}"},
                "object": {"label": item["object"] or None, "entity_id": None},
                "qualifiers": item["qualifiers"],
                "polarity": "negative" if (NEG_CUE.search(item["claim"])
                                           and rel["direction"] in ("positive", "forward"))
                            else "positive",
                "claim_type": item["evidence_type"],
                "attributed_to_study": item["attributed_to_study"],
            },
            "evidence": {
                "source_id": "SRC-1", "quote": item["quote"],
                "char_start": item["char_start"], "char_end": item["char_end"],
                "page": item["page"], "section": item["section"],
                "paragraph_id": item["paragraph_id"], "sentence_id": item["sentence_id"],
                "sentence_quote": item["quote"], "evidence_type": item["evidence_type"],
                "minimal_sufficient": (len(item["quote"]) <= 320
                                       and bool(item["subject"]) and bool(item["object"])),
                "support_rationale": "Agent-supplied claim; quote verified verbatim in source.",
            },
            "confidence": {"score": item["confidence_score"],
                           "basis": item["confidence_basis"]},
            "source": {
                "source_id": "SRC-1",
                "title": result.get("provenance", {}).get("title"),
                "authors": result.get("provenance", {}).get("authors"),
                "year": result.get("provenance", {}).get("year"),
                "doi": result.get("provenance", {}).get("doi"),
                "version": result.get("provenance", {}).get("version"),
                "source_sha256": result.get("provenance", {}).get("source_sha256"),
            },
            "provenance_chain": ["SRC-1", result.get("provenance", {}).get("version"),
                                 f"page:{item['page']}", f"paragraph:{item['paragraph_id']}",
                                 f"chars:{item['char_start']}-{item['char_end']}", "override"],
            "quality_flags": [{"claim_id": f"NP-OV-{item['index']:04d}",
                               "rule_id": f, "severity": "warning",
                               "message": "agent override granularity/consistency check"}
                              for f in item["flags"]],
            "merged_from": [],
        })
        for f in item["flags"]:
            result.setdefault("quality_report", {}).setdefault("diagnostics", []).append(
                {"claim_id": f"NP-OV-{item['index']:04d}", "rule_id": f, "severity": "warning",
                 "message": "agent override granularity/consistency check"})

    qr = result.setdefault("quality_report", {})
    if mode == "replace":
        qr["diagnostics"] = [d for d in qr.get("diagnostics", [])
                             if str(d.get("claim_id", "")).startswith("NP-OV-")]
        qr["orphan_diagnostics"] = []
    qr["flag_counts"] = _count_flags(qr.get("diagnostics", []))
    qr["total_claims"] = len(existing)
    result["override_report"] = {
        "mode": mode,
        "requested_mode": requested_mode,
        "effective_mode": mode,
        "degraded_reason": degraded_reason,
        "submitted": len(overrides),
        "accepted": len(accepted),
        "kept": kept,
        "duplicates_skipped": dup,
        "rejected": len(rejected),
        "rejected_items": rejected,
        "pipeline_assertions_replaced": len(replaced),
        "note": ("Only verbatim-quote overrides with a resolvable relation are accepted; "
                 "rejected items are listed, not used. In 'replace' mode the deterministic "
                 "claims are set aside and the verified Agent claims become the assertion set."),
    }
    for item in accepted:
        if not item.get("kept"):
            continue
        result["change_records"].append({
            "at": _now(), "action": "override_accepted",
            "detail": f"override #{item['index']} verified at chars {item['char_start']}-{item['char_end']}",
        })
    result["metrics"] = compute_metrics(existing, {"text": doc_text},
                                        result.get("provenance", {}),
                                        result.get("question_answers", []))
    result["metrics"]["override_assertion_count"] = kept
    result["metrics"]["override_accepted_total"] = len(accepted)
    if mode == "replace":
        result["metrics"]["pipeline_assertions_replaced"] = len(replaced)
    return result


def _clean_override_part(claim_text: str, rel: dict):
    loc = relations.find_relation(claim_text)
    if not loc:
        return "", ""
    return claim_text[:loc[1]].strip(" ,;:"), claim_text[loc[2]:].strip(" ,;:")
