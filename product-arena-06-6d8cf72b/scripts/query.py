#!/usr/bin/env python3
"""Search notes or extracted blocks.

Two modes:
  --extraction FILE  search raw blocks (candidate quotes for semantic enrichment)
  --result FILE      search the finished note (paper card, knowledge points, outline)
                     so a generated result is actually retrievable and reusable.
"""
import os
import sys
import json
import re
import argparse


def _search_extraction(ext, rx, limit, context):
    hits = 0
    for b in ext.get("blocks", []):
        m = rx.search(b.get("text", ""))
        if not m:
            continue
        s = max(0, m.start() - context // 2)
        e = min(len(b["text"]), m.end() + context)
        snippet = b["text"][s:e]
        print("[%s] p.%s §%s ¶%s :: %s" % (
            b["id"], b["page"], b.get("section", ""), b.get("paragraph", ""), snippet))
        hits += 1
        if hits >= limit:
            return hits
    return hits


def _search_result(res, rx, limit):
    hits = 0
    rr = res.get("reading_result", {}) or {}
    for field, items in (rr.get("paper_card") or {}).items():
        for it in items or []:
            text = it.get("text", "")
            if not rx.search(text):
                continue
            an = it.get("anchor") or {}
            print("[card:%s] p.%s §%s ¶%s (%s) :: %s" % (
                field, an.get("page"), an.get("section"), an.get("paragraph"),
                it.get("confidence", ""), text))
            hits += 1
            if hits >= limit:
                return hits
    for kp in rr.get("knowledge_points") or []:
        text = "%s (%s): %s" % (kp.get("term", ""), kp.get("abbreviation", ""),
                                kp.get("definition", ""))
        if not rx.search(text):
            continue
        an = kp.get("anchor") or {}
        print("[kp] p.%s §%s :: %s" % (an.get("page"), an.get("section"), text))
        hits += 1
        if hits >= limit:
            return hits
    for o in rr.get("outline") or []:
        text = o.get("summary", "")
        if not rx.search(text):
            continue
        print("[outline] %s p.%s-%s :: %s" % (
            o.get("title"), o.get("start_page"), o.get("end_page"), text))
        hits += 1
        if hits >= limit:
            return hits
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--extraction", default=None)
    ap.add_argument("--result", default=None)
    ap.add_argument("--pattern", required=True, help="case-insensitive regex")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--context", type=int, default=160)
    a = ap.parse_args(argv)
    if not a.extraction and not a.result:
        print("need --extraction or --result", file=sys.stderr)
        return 2
    try:
        rx = re.compile(a.pattern, re.I)
    except re.error as e:
        print("bad regex: %s" % e, file=sys.stderr)
        return 2
    hits = 0
    if a.extraction:
        with open(a.extraction, "r", encoding="utf-8") as f:
            ext = json.load(f)
        hits += _search_extraction(ext, rx, a.limit, a.context)
    if a.result and hits < a.limit:
        with open(a.result, "r", encoding="utf-8") as f:
            res = json.load(f)
        hits += _search_result(res, rx, a.limit - hits)
    print("-- %d hit(s) --" % hits)
    return 0


if __name__ == "__main__":
    sys.exit(main())
