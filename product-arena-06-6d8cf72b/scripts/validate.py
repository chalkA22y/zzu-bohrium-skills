#!/usr/bin/env python3
"""Independently verify that every evidence quote exists at its cited block/page."""
import os
import sys
import json
import argparse
import re

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import papertool  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--extraction", required=True)
    ap.add_argument("--json", action="store_true", help="print machine-readable report")
    ap.add_argument("--expect", default=None,
                    help="compare the result against a golden result.json (regression check)")
    ap.add_argument("--spot-check", type=int, default=0,
                    help="print N evenly-sampled anchors for human position spot-check")
    a = ap.parse_args(argv)

    with open(a.result, "r", encoding="utf-8") as f:
        res = json.load(f)
    with open(a.extraction, "r", encoding="utf-8") as f:
        ext = json.load(f)
    blocks = {b["id"]: b for b in ext.get("blocks", [])}

    def squash(t):
        # Page text is raw (line breaks/hyphenation); block text is de-hyphenated.
        # For the page-locator check, ignore whitespace and hyphens so both forms
        # compare equal without weakening the verbatim block check above.
        return re.sub(r"[\s\u00a0\-]+", "", t or "").lower()

    pages = {p["page"]: squash(p["text"]) for p in ext.get("pages", [])}
    global_text = "\n".join(b["text"] for b in ext.get("blocks", []))

    checked = ok = 0
    pos_ok = 0
    failures = []
    for e in res.get("evidence", []):
        checked += 1
        q = papertool.norm_ws(e.get("quote", ""))
        b = blocks.get(e.get("block_id"))
        reasons = []
        pos_reasons = []
        if b is None:
            reasons.append("block_id 不存在")
        else:
            if q and q in b["text"]:
                pass
            else:
                reasons.append("quote 不在 block 文本中")
            if e.get("page") != b.get("page"):
                pos_reasons.append("page 与 block 不一致")
            if e.get("section") != b.get("section"):
                pos_reasons.append("section 与 block 不一致")
            if e.get("section_id") != b.get("section_id"):
                pos_reasons.append("section_id 与 block 不一致")
            if e.get("paragraph") != b.get("paragraph"):
                pos_reasons.append("paragraph 与 block 不一致")
            if q and squash(q) not in pages.get(e.get("page"), ""):
                reasons.append("quote 不在所标页码文本中")
            # char offsets must point at the exact quote in the global text
            cs, ce = e.get("char_start"), e.get("char_end")
            if isinstance(cs, int) and isinstance(ce, int):
                if not (0 <= cs < ce <= len(global_text)):
                    pos_reasons.append("char 区间越界")
                elif global_text[cs:ce] != q:
                    pos_reasons.append("char 区间与 quote 不对应")
            if len(q) < 8:
                pos_reasons.append("quote 过短，不可定位")
        if reasons or pos_reasons:
            failures.append({"id": e.get("id"), "block_id": e.get("block_id"),
                             "page": e.get("page"), "reasons": reasons + pos_reasons,
                             "quote": q[:160]})
        else:
            ok += 1
            if not pos_reasons:
                pos_ok += 1

    report = {
        "evidence_checked": checked,
        "evidence_verified": ok,
        "position_ok": pos_ok,
        "failures": failures,
        "all_verified": (checked == ok),
        "status": res.get("status"),
        "case_id": res.get("case_id"),
    }
    expect_ok = None
    expect_diff = []
    if a.expect:
        with open(a.expect, "r", encoding="utf-8") as f:
            expected = json.load(f)
        if res == expected:
            expect_ok = True
        else:
            expect_ok = False
            for k in sorted(set(res) | set(expected)):
                if res.get(k) != expected.get(k):
                    expect_diff.append(k)
        report["expect_ok"] = expect_ok
        report["expect_diff_keys"] = expect_diff
    if a.spot_check and res.get("evidence"):
        ev = res["evidence"]
        step = max(1, len(ev) // a.spot_check)
        report["spot_check"] = []
        for e in ev[::step][:a.spot_check]:
            b = blocks.get(e.get("block_id"), {})
            report["spot_check"].append({
                "id": e.get("id"), "field": e.get("field"),
                "section": e.get("section"), "page": e.get("page"),
                "paragraph": e.get("paragraph"),
                "block_text": (b.get("text", "") or "")[:180],
                "quote": (e.get("quote", "") or "")[:180],
            })
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("checked=%d verified=%d position_ok=%d failures=%d" % (
            checked, ok, pos_ok, len(failures)))
        for f in failures[:20]:
            print("FAIL", f["id"], f["reasons"])
        for s in report.get("spot_check", []):
            print("SPOT %s [%s] p%s §%s ¶%s\n  block: %s\n  quote: %s" % (
                s["id"], s["field"], s["page"], s["section"], s["paragraph"],
                s["block_text"], s["quote"]))
        if expect_ok is not None:
            print("expect=%s%s" % ("ok" if expect_ok else "DIFF",
                                   "" if expect_ok else " keys=%s" % expect_diff))
    return 0 if (checked == ok and expect_ok is not False) else 1


if __name__ == "__main__":
    sys.exit(main())
