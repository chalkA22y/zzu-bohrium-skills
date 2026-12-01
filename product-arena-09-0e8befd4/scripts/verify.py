#!/usr/bin/env python3
"""Independent verification of a result.json against the real source file.

Checks, per assertion:
  1. the quoted evidence is a verbatim substring of the canonical text;
  2. char_start/char_end reproduce exactly that substring;
  3. the recorded page matches the page range of the offset;
  4. the canonical text hash matches a fresh re-extraction of the source file
     (when the source file is available);
  5. the recorded source sha256 matches the file.

Exit code 0 when every hard check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from scripts import nanopub, relations, textseg  # noqa: E402
from scripts.pdf_text import extract_pages  # noqa: E402


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _context(result, text, assertion):
    """Quote plus its containing sentence, used for support checks."""
    ev = assertion.get("evidence") or {}
    quote = ev.get("quote") or ""
    start = ev.get("char_start")
    sentence = ""
    if isinstance(start, int):
        for s in (result.get("document") or {}).get("sentence_index", []):
            if s["start"] <= start <= s["end"]:
                sentence = text[s["start"]:s["end"]]
                break
    return (sentence + " " + quote).lower(), bool(sentence)


def _support(result, text, assertion):
    """Deterministic support checks: do S/O appear in context, relation agree?"""
    ev = assertion.get("evidence") or {}
    asr = assertion.get("assertion") or {}
    subject = (asr.get("subject") or {}).get("label") or ""
    obj = (asr.get("object") or {}).get("label") or ""
    rel = ((asr.get("relation") or {}).get("id"))
    ctx, has_sentence = _context(result, text, assertion)
    out = {"checks": [], "failures": []}
    for name, value in (("subject_in_context", subject), ("object_in_context", obj)):
        toks = nanopub._subject_tokens(value)
        if not toks:
            continue
        ok = any(t in ctx for t in toks)
        out["checks"].append(name)
        if not ok:
            out["failures"].append(name)
    cue = relations.find_relation(ev.get("quote") or "") or relations.find_relation(ctx)
    if cue is not None and rel:
        cue_id = cue[0]["id"]
        consistent = (cue_id == rel) or (
            frozenset((cue_id, rel)) not in nanopub.REL_OPPOSITES)
        out["checks"].append("relation_consistent")
        if not consistent:
            out["failures"].append("relation_consistent")
    out["has_sentence_context"] = has_sentence
    return out


def verify(result: dict, material: Path | None):
    text = result.get("document", {}).get("text") or ""
    text_hash = result.get("document", {}).get("text_sha256")
    pages = result.get("document", {}).get("pages") or []
    report = {
        "case_id": result.get("case_id"),
        "canonical_text_present": bool(text),
        "declared_text_sha256": text_hash,
        "computed_text_sha256": _sha(text) if text else None,
        "text_hash_match": (_sha(text) == text_hash) if text else False,
        "source_reproduced": None,
        "source_sha256_match": None,
        "material": str(material) if material else None,
        "assertions": len(result.get("assertions", [])),
        "quote_found": 0,
        "offset_match": 0,
        "page_match": 0,
        "failures": [],
        "support": {
            "checked_assertions": 0,
            "subject_in_context": 0,
            "object_in_context": 0,
            "relation_consistent": 0,
            "subject_checks": 0,
            "object_checks": 0,
            "relation_checks": 0,
            "warnings": [],
        },
    }
    if material and material.exists():
        info = extract_pages(material)
        fresh = textseg.build_document(info["pages"])
        report["source_reproduced"] = fresh["text"] == text
        report["source_extractor"] = info.get("extractor")
        src_sha = result.get("provenance", {}).get("source_sha256")
        if src_sha:
            h = hashlib.sha256(material.read_bytes()).hexdigest()
            report["source_sha256_match"] = h == src_sha
        if fresh["text"] != text:
            report["failures"].append({
                "scope": "document",
                "reason": "fresh extraction does not equal stored canonical text; "
                          "check extractor version and source file",
            })
    for a in result.get("assertions", []):
        ev = a.get("evidence", {})
        q = ev.get("quote")
        s = ev.get("char_start")
        e = ev.get("char_end")
        ok_quote = isinstance(q, str) and q != "" and q in text
        ok_off = (isinstance(s, int) and isinstance(e, int) and 0 <= s <= e <= len(text)
                  and text[s:e] == q)
        pg = None
        if isinstance(s, int):
            for p in pages:
                if p["start"] <= s <= p["end"]:
                    pg = p["number"]
                    break
        ok_page = (pg is None) or (pg == ev.get("page"))
        report["quote_found"] += int(ok_quote)
        report["offset_match"] += int(ok_off)
        report["page_match"] += int(ok_page)
        sup = _support(result, text, a)
        if sup["checks"]:
            report["support"]["checked_assertions"] += 1
        totals = {"subject_in_context": "subject_checks",
                  "object_in_context": "object_checks",
                  "relation_consistent": "relation_checks"}
        for name in sup["checks"]:
            report["support"][totals[name]] += 1
            if name in sup["failures"]:
                continue
            report["support"][name] += 1
        if sup["failures"]:
            report["support"]["warnings"].append({
                "assertion_id": a.get("id"),
                "failed_checks": sup["failures"],
            })
        if not (ok_quote and ok_off and ok_page):
            report["failures"].append({
                "assertion_id": a.get("id"),
                "quote_found": ok_quote,
                "offset_match": ok_off,
                "page_match": ok_page,
                "recorded_page": ev.get("page"),
                "computed_page": pg,
            })
    n = report["assertions"]
    report["all_quotes_found"] = n == 0 or report["quote_found"] == n
    report["all_offsets_match"] = n == 0 or report["offset_match"] == n
    report["all_pages_match"] = n == 0 or report["page_match"] == n
    report["support"]["verdict"] = "pass" if not report["support"]["warnings"] else "review"
    report["verdict"] = (
        "pass" if (report["text_hash_match"] and report["all_quotes_found"]
                   and report["all_offsets_match"] and report["all_pages_match"])
        else "fail"
    )
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description="Verify evidence quotes and offsets in a result.json.")
    ap.add_argument("--result", required=True)
    ap.add_argument("--material", default=None)
    ap.add_argument("--input-dir", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    result = json.loads(Path(args.result).read_text(encoding="utf-8"))
    material = None
    if args.material:
        material = Path(args.material)
    elif args.input_dir:
        from scripts import nanopub
        case_path = Path(args.input_dir) / "case.json"
        case = json.loads(case_path.read_text()) if case_path.exists() else {}
        mats = nanopub.discover_inputs(Path(args.input_dir), case)
        material = mats[0] if mats else None
    elif result.get("provenance", {}).get("source_file"):
        cand = Path(args.result).parent / result["provenance"]["source_file"]
        if cand.exists():
            material = cand
    rep = verify(result, material)
    payload = json.dumps(rep, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(payload, encoding="utf-8")
    print(payload)
    return 0 if rep["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
