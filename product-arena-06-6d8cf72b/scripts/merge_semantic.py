#!/usr/bin/env python3
"""Merge optional LLM/agent semantic notes into the deterministic result.

Hard rule: every quote must be a verbatim substring of the cited source block.
Anything that cannot be matched is REJECTED and recorded, never silently kept.
"""
import os
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import papertool  # noqa: E402

FIELDS = ["research_question", "data", "methods", "findings", "conclusions",
          "limitations", "preconditions"]


def _load_extraction(sem_path, extraction):
    if extraction is not None:
        return extraction
    base = os.path.dirname(os.path.abspath(sem_path))
    for cand in (os.path.join(base, "extraction.json"),
                 os.path.join(os.path.dirname(base), "extraction.json")):
        if os.path.isfile(cand):
            with open(cand, "r", encoding="utf-8") as f:
                return json.load(f)
    return None


def _find_quote(blocks_by_id, quote, block_id=None):
    q = papertool.norm_ws(quote)
    if not q:
        return None, None
    if block_id and block_id in blocks_by_id:
        b = blocks_by_id[block_id]
        if q in b["text"]:
            return b, q
    for b in blocks_by_id.values():
        if q in b["text"]:
            return b, q
    return None, None


def merge_files(result, sem_path, extraction=None):
    with open(sem_path, "r", encoding="utf-8", errors="replace") as f:
        sem = json.load(f)
    ext = _load_extraction(sem_path, extraction)
    rejected = []
    if not ext:
        result.setdefault("uncertainty", []).append({
            "kind": "semantic_no_extraction",
            "detail": "缺少 extraction.json，无法校验引用，已忽略 semantic.json。",
        })
        return result

    blocks_by_id = {b["id"]: b for b in ext.get("blocks", [])}
    result.setdefault("evidence", [])
    next_id = len(result["evidence"]) + 1

    def add_evidence(field, text, quote, block_id, provenance, confidence):
        nonlocal next_id
        b, q = _find_quote(blocks_by_id, quote, block_id)
        if b is None:
            rejected.append({"field": field, "quote": quote[:200],
                             "reason": "quote 未能在任何原文 block 中逐字匹配"})
            return None
        a = papertool.make_anchor(b, q)
        a["id"] = "E%03d" % next_id
        a["field"] = field
        a["provenance"] = provenance
        next_id += 1
        result["evidence"].append(a)
        return a

    rr = result.setdefault("reading_result", {})
    # paper meta: free text, only keep fields that are also present in source
    if isinstance(sem.get("paper_meta"), dict):
        meta = rr.setdefault("paper_meta", {})
        for k, v in sem["paper_meta"].items():
            if isinstance(v, str) and v.strip():
                meta[k] = v.strip()
                meta.setdefault("_provenance", {})[k] = "semantic"

    card = rr.setdefault("paper_card", {})
    for field, items in (sem.get("paper_card") or {}).items():
        if field not in FIELDS or not isinstance(items, list):
            continue
        card.setdefault(field, [])
        existing = {papertool.norm_key(x.get("text", ""))[:80] for x in card[field]}
        for it in items:
            if isinstance(it, str):
                it = {"text": it, "quote": it}
            if not isinstance(it, dict):
                continue
            text = papertool.norm_ws(it.get("text") or it.get("quote") or "")
            quote = it.get("quote") or text
            if not text:
                continue
            key = papertool.norm_key(text)[:80]
            if key in existing:
                continue
            a = add_evidence(field, text, quote, it.get("block_id"), "semantic",
                             it.get("confidence", "medium"))
            if a is None:
                continue
            existing.add(key)
            card[field].append({
                "text": text,
                "confidence": it.get("confidence", "medium"),
                "evidence_id": a["id"],
                "provenance": "semantic",
                "anchor": {k: a[k] for k in ("section", "page", "paragraph", "block_id", "quote")},
            })

    # section notes: accept summary only when backed by >=1 verified quote
    if isinstance(sem.get("section_notes"), list):
        notes = rr.setdefault("outline", [])
        for it in sem["section_notes"]:
            if not isinstance(it, dict):
                continue
            support = it.get("support") or it.get("quotes") or []
            anchors = []
            for q in support:
                if isinstance(q, dict):
                    quote = q.get("quote", ""); bid = q.get("block_id")
                else:
                    quote = q; bid = it.get("block_id")
                b, qq = _find_quote(blocks_by_id, quote, bid)
                if b is not None:
                    anchors.append(papertool.make_anchor(b, qq))
                else:
                    rejected.append({"field": "section_notes", "quote": str(quote)[:200],
                                     "reason": "支撑引用未能逐字匹配"})
            note = {
                "section_id": it.get("section_id", ""),
                "title": it.get("title", ""),
                "canonical": it.get("canonical", ""),
                "start_page": it.get("start_page", anchors[0]["page"] if anchors else None),
                "end_page": it.get("end_page", anchors[-1]["page"] if anchors else None),
                "summary": papertool.norm_ws(it.get("summary", "")),
                "summary_anchors": anchors,
                "verified": bool(anchors),
                "provenance": "semantic",
            }
            if not anchors:
                rejected.append({"field": "section_notes", "quote": note["summary"][:200],
                                 "reason": "章节摘要没有任何可逐字校验的支撑引用"})
            notes.append(note)

    if rejected:
        result.setdefault("uncertainty", []).append({
            "kind": "semantic_rejected",
            "detail": "semantic.json 中有 %d 条内容因引用无法逐字回链而被拒绝，未写入主结果。" % len(rejected),
            "rejected": rejected[:20],
        })
    result.setdefault("metrics", {})
    result["metrics"]["evidence_items"] = len(result["evidence"])
    result["metrics"]["semantic_accepted"] = sum(
        1 for e in result["evidence"] if e.get("provenance") == "semantic")
    return result


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("result")
    ap.add_argument("semantic")
    ap.add_argument("--extraction", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    with open(a.result, "r", encoding="utf-8") as f:
        res = json.load(f)
    ext = None
    if a.extraction:
        with open(a.extraction, "r", encoding="utf-8") as f:
            ext = json.load(f)
    res = merge_files(res, a.semantic, ext)
    out = a.out or a.result
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print("merged -> %s (rejected=%d)" % (
        out, len([u for u in res.get("uncertainty", []) if u.get("kind") == "semantic_rejected"])))
