#!/usr/bin/env python3
"""Objective, reproducible metrics for a result.json over its extraction.json.

Definitions (all computed from files, nothing hard-coded):
  field_coverage      = card fields with >=1 item / 6
  distinct_field_ratio= distinct normalized field texts / non-empty fields
  section_alignment   = outline titles matching an extracted source heading / source headings
  evidence_items      = len(evidence)
  anchor_verified_rate= evidence whose quote is a verbatim substring of its block / evidence
  card_item_anchored  = card items carrying a non-null anchored evidence_id / card items
  traceable_claims    = verified evidence items / all card items
"""
import os
import sys
import json
import re
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import papertool  # noqa: E402

FIELDS = ["research_question", "data", "methods", "findings", "conclusions", "limitations"]


def score(result, extraction):
    blocks = {b["id"]: b for b in extraction.get("blocks", [])}
    src_titles = {papertool.norm_key(s["title"]) for s in extraction.get("sections", [])}
    rr = result.get("reading_result", {})
    card = rr.get("paper_card", {}) or {}
    outline = rr.get("outline", []) or []

    nonempty = [f for f in FIELDS if card.get(f)]
    field_texts = []
    items_total = 0
    items_anchored = 0
    card_ids = set()
    for f in FIELDS:
        fparts = []
        for it in (card.get(f) or []):
            items_total += 1
            fparts.append(papertool.norm_key(it.get("text", ""))[:120])
            if it.get("evidence_id"):
                items_anchored += 1
                card_ids.add(it["evidence_id"])
        if fparts:
            field_texts.append("|".join(fparts))
    # auxiliary card fields (e.g. preconditions) still count as anchored claims
    for f in card:
        if f in FIELDS:
            continue
        for it in (card.get(f) or []):
            items_total += 1
            if it.get("evidence_id"):
                items_anchored += 1
                card_ids.add(it["evidence_id"])
    distinct = len(set(field_texts)) if field_texts else 0

    matched = 0
    for o in outline:
        if papertool.norm_key(o.get("title", "")) in src_titles:
            matched += 1
    src_n = len(src_titles) or 1

    ev = result.get("evidence", []) or []
    verified = 0
    verified_card = 0
    for e in ev:
        q = papertool.norm_ws(e.get("quote", ""))
        b = blocks.get(e.get("block_id"))
        ok = b is not None and q and q in b["text"]
        if ok:
            verified += 1
            if e.get("id") in card_ids:
                verified_card += 1
    figs = rr.get("figures_tables", []) or []

    return {
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "field_coverage": round(len(nonempty) / 6.0, 3),
        "fields_present": nonempty,
        "distinct_field_ratio": round(distinct / len(nonempty), 3) if nonempty else 0.0,
        "source_headings": len(src_titles),
        "outline_sections": len(outline),
        "section_alignment": round(matched / src_n, 3),
        "evidence_items": len(ev),
        "figure_table_anchors": len(figs),
        "anchor_verified_rate": round(verified / len(ev), 3) if ev else 0.0,
        "card_items": items_total,
        "card_item_anchored": round(items_anchored / items_total, 3) if items_total else 0.0,
        "traceable_claims": round(verified_card / items_total, 3) if items_total else 0.0,
    }


def _compare(paths):
    """Side-by-side paper cards so multiple notes can be compared directly."""
    rows = []
    for p in paths:
        with open(p, "r", encoding="utf-8") as f:
            r = json.load(f)
        rr = r.get("reading_result", {}) or {}
        card = rr.get("paper_card", {}) or {}
        row = {
            "file": os.path.basename(os.path.dirname(os.path.abspath(p))) or p,
            "case_id": r.get("case_id"),
            "status": r.get("status"),
            "sections": len(rr.get("outline", []) or []),
            "evidence": len(r.get("evidence", []) or []),
        }
        for f in FIELDS:
            items = card.get(f) or []
            row[f] = (items[0].get("text", "")[:110] if items else "")
        rows.append(row)
    print("== paper card comparison ==")
    keys = ["case_id", "status", "sections", "evidence"] + FIELDS
    for i, row in enumerate(rows):
        print("\n--- %s (%s) ---" % (row["file"], row["case_id"]))
        for k in keys:
            print("  %-18s %s" % (k, row[k]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default=None)
    ap.add_argument("--extraction", default=None)
    ap.add_argument("--compare", nargs="+", default=None,
                    help="compare several result.json paper cards side by side")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if a.compare:
        return _compare(a.compare)
    if not a.result or not a.extraction:
        print("need --result and --extraction, or --compare FILES...", file=sys.stderr)
        return 2
    with open(a.result, "r", encoding="utf-8") as f:
        result = json.load(f)
    with open(a.extraction, "r", encoding="utf-8") as f:
        extraction = json.load(f)
    s = score(result, extraction)
    text = json.dumps(s, ensure_ascii=False, indent=2)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
