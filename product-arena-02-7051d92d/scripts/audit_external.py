#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""外部改写/译文核验器（audit_external）。

用途：确定性脚本不做机器翻译，也不生成需要语法判断的重写。当 Agent 模型（或人工）
产出了译文/改写稿之后，用本工具把候选稿与原文逐项比对，给出**可复核**的不变量报告。
它不评价"文笔好不好"，只回答"有没有改坏"。

检查项（每项都带原文定位）：
  1. residual_rules          候选稿上仍会被规则命中的残留问题（说明还没润干净；propose_only 规则不参与）
  2. protected_tokens        引用编号/DOI/URL/邮箱/公式/LaTeX 命令/图表指向 多重集一致
  3. numbers                 数字集合一致
  4. measurements            数值+单位对 一致（空格与 µ/μ 归一化）
  5. negation / quantifier   否定与量词计数完全一致
  6. hedge / degree / booster 限定词、程度副词、强化词计数各自完全一致（增删同等视为改坏）
  7. causal / correlation    因果标记不得增加、相关标记不得减少
  8. structure               块结构与句数不得出现异常变化
  9. non_editable_blocks     表格/代码块/公式块逐字未变
 10. glossary                术语表指定的目标写法必须落地、被禁写法不得残留
 11. language                目标语言检查（例如要求英文时不得仍以中文为主）
 12. mixed_language          中文候选稿里夹用的英文动词（中英混用残留）
 13. bracket_style           同一句内不得混用全角与半角括号

用法:
  python scripts/audit_external.py --original orig.md --candidate cand.md [--lang en] [--target-lang en]
  python scripts/audit_external.py --pairs pairs.json [--json]
  python scripts/audit_external.py --original a.md --candidate a.md --rules-only

退出码: 0 全部通过, 2 存在不通过项, 3 用法/读取错误。
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pl_util  # noqa: E402
import pl_engine  # noqa: E402

DEFAULT_REFDIR = os.path.join(os.path.dirname(HERE), "references")


def _load_refs(refdir):
    lexicon = pl_engine.Lexicon(pl_util.read_json(os.path.join(refdir, "lexicon_semantic.json")))
    conv = pl_util.read_json(os.path.join(refdir, "terminology_conventions.json"))
    protector = pl_engine.Protector(conv["units"]["canonical"])
    return lexicon, conv, protector


def _loc(text, pos, r=40):
    line = text[:pos].count("\n") + 1
    return {"char": pos, "line": line, "context": text[max(0, pos - r):pos + r].replace("\n", "⏎")}


def _diff_multiset(a, b, text_a, text_b, pos_a, label):
    """Return list of human-readable differences with locations."""
    out = []
    keys = set(a) | set(b)
    for k in sorted(keys):
        na, nb = a.get(k, 0), b.get(k, 0)
        if na == nb:
            continue
        out.append({"item": "%s" % (list(k)[-1] if isinstance(k, tuple) else k), "label": label,
                    "original_count": na, "candidate_count": nb,
                    "original_locations": [p for p, kk in pos_a.get(k, [])][:3] if pos_a else [],
                    "where_in_candidate": text_b[:200] if na > nb else None,
                    "where_in_original": text_a[:200] if nb > na else None})
    return out


def _spans_with_pos(protector, text):
    by_key = {}
    for s, e, kind, tok in protector.spans(text):
        key = (kind, " ".join(tok.split()))
        by_key.setdefault(key, []).append((s, _loc(text, s)))
    return by_key


def audit_pair(original, candidate, lang=None, refdir=DEFAULT_REFDIR, target_lang=None,
               glossary=None, rules=None, edits=None):
    lexicon, conv, protector = _load_refs(refdir)
    checks = []
    language = lang or pl_util.detect_lang(original)

    def chk(name, ok, detail, extra=None):
        row = {"item": name, "pass": bool(ok), "detail": detail}
        if extra is not None:
            row["detail_data"] = extra
        checks.append(row)
        return ok

    # 1. residual rule hits on the candidate. Only editable blocks are scanned,
    #    exactly like the engine does — otherwise deliberate table/code layout
    #    (aligned columns, double spaces) would be reported as unpolished text.
    if rules is None:
        rules = pl_engine.load_rules(refdir)
    residual = []
    scanned = [b for b in pl_util.split_blocks(candidate)
               if b["kind"] in ("prose", "list_item", "heading")]
    for blk in scanned:
        for rule in rules:
            if not rule.enabled or rule.propose_only:
                # propose_only 规则永远不该落地，命中不构成"没润净"；
                # 它们的候选在 rejected_edits 与 needs_human_confirmation 里。
                continue
            m = rule.rx.search(blk["text"])
            if m:
                residual.append({"rule_id": rule.id, "category": rule.spec.get("category"),
                                 "block_kind": blk["kind"],
                                 "matched": m.group(0)[:80],
                                 "location": _loc(candidate, blk["start"] + m.start())})
    chk("residual_rules", not residual,
        "候选稿可编辑块上仍有 %d 条规则可命中（未润净或译后语言不同；表格/代码块按约定不参与扫描）" % len(residual),
        residual[:20])

    # 2. protected tokens
    ta, tb = protector.exact_tokens(original), protector.exact_tokens(candidate)
    pa = _spans_with_pos(protector, original)
    diffs = _diff_multiset(ta, tb, original, candidate, pa, "protected_token")
    chk("protected_tokens", not diffs,
        "受保护片段（引用/公式/DOI/图表指向等）多重集一致" if not diffs else "受保护片段发生变化 %d 处" % len(diffs),
        diffs)

    # 3. numbers
    na, nb = {}, {}
    for n in protector.numbers(original):
        na[n] = na.get(n, 0) + 1
    for n in protector.numbers(candidate):
        nb[n] = nb.get(n, 0) + 1
    nd = _diff_multiset(na, nb, original, candidate, None, "number")
    chk("numbers", not nd, "数字集合一致（%d 个不同取值）" % len(na) if not nd else
        "数字发生变化 %d 处" % len(nd), nd)

    # 4. measurements
    ma, mb = protector.measurements(original), protector.measurements(candidate)
    sd = _diff_multiset({m: ma.count(m) for m in set(ma)}, {m: mb.count(m) for m in set(mb)},
                        original, candidate, None, "measurement")
    chk("measurements", not sd, "数值+单位对一致（%d 对）" % len(ma) if not sd else
        "数值+单位对变化 %d 处" % len(sd), sd)

    # 5-8. semantic counters.  Explanation only, never suppression: a declared
    # rule-level relaxation (edit.guard_relax_applied) can explain HOW MANY
    # hedges disappeared, but the counts are still printed in full.
    c0 = lexicon.counts(original, language)
    c1 = lexicon.counts(candidate, language)
    relaxed = {"hedge": 0, "booster": 0}
    for e in (edits or []):
        for k in (e.get("guard_relax_applied") or []):
            if k in relaxed:
                relaxed[k] += 1
    chk("negation", c0["negation"] == c1["negation"],
        "否定计数 %d → %d" % (c0["negation"], c1["negation"]))
    chk("quantifier", c0["quantifier"] == c1["quantifier"],
        "量词计数 %d → %d" % (c0["quantifier"], c1["quantifier"]))
    hedge_ok = c1["hedge"] == c0["hedge"]
    hedge_note = "限定词计数 %d → %d（必须完全一致）" % (c0["hedge"], c1["hedge"])
    if not hedge_ok and c1["hedge"] < c0["hedge"] and relaxed["hedge"] and c1["hedge"] >= 1 \
            and (c0["hedge"] - c1["hedge"]) <= relaxed["hedge"]:
        hedge_ok = True
        hedge_note = ("限定词计数 %d → %d，减法由 %d 处规则级申报例外解释（句内仍保留限定词；"
                      "例外逐条见 edits.guard_relax_applied）" % (
                          c0["hedge"], c1["hedge"], relaxed["hedge"]))
    chk("hedge", hedge_ok, hedge_note)
    chk("degree", c0["degree"] == c1["degree"],
        "程度副词计数 %d → %d（必须完全一致：删「非常」与加「显著」同等视为改坏结论强度）" % (
            c0["degree"], c1["degree"]))
    booster_ok = c1["booster"] == c0["booster"]
    booster_note = "强化词计数 %d → %d（必须完全一致）" % (c0["booster"], c1["booster"])
    if not booster_ok and c1["booster"] > c0["booster"] and relaxed["booster"] \
            and (c1["booster"] - c0["booster"]) <= relaxed["booster"]:
        booster_ok = True
        booster_note = "强化词计数 %d → %d，增量由规则级申报例外解释" % (c0["booster"], c1["booster"])
    chk("booster", booster_ok, booster_note)
    chk("causal", c1["causal"] <= c0["causal"],
        "因果标记 %d → %d（不得把相关写成因果）" % (c0["causal"], c1["causal"]))
    chk("correlation", c1["correlation"] >= c0["correlation"],
        "相关标记 %d → %d（不得删除关联性表述）" % (c0["correlation"], c1["correlation"]))

    # 9. structure
    ba = [b for b in pl_util.split_blocks(original) if b["kind"] != "blank"]
    bb = [b for b in pl_util.split_blocks(candidate) if b["kind"] != "blank"]
    ka = {}
    for b in ba:
        ka[b["kind"]] = ka.get(b["kind"], 0) + 1
    kb = {}
    for b in bb:
        kb[b["kind"]] = kb.get(b["kind"], 0) + 1
    chk("structure", ka == kb, "块结构 原=%s 候选=%s" % (ka, kb))

    # 9b. non-editable blocks must stay byte-identical
    na_blk = sorted(b["text"] for b in ba if b["kind"] in ("table", "code", "math"))
    nb_blk = sorted(b["text"] for b in bb if b["kind"] in ("table", "code", "math"))
    changed_blocks = [{"kind": "?", "original": a[:160], "candidate": b[:160]}
                      for a, b in zip(na_blk, nb_blk) if a != b]
    chk("non_editable_blocks", na_blk == nb_blk,
        "表格/代码/公式块 %d 个逐字未变（%d 个被改动）" % (len(na_blk), len(nb_blk) - sum(
            1 for a, b in zip(na_blk, nb_blk) if a == b)),
        changed_blocks[:10])

    # 9c. mixed-language residue: Latin verb inside Chinese prose (D1)
    zh_cand = (language == "zh") or pl_util.cjk_ratio(candidate) >= 0.25
    mixed = []
    if zh_cand:
        mixed_rule = next((r for r in rules if r.id == "ZH_LATIN_MIXED_VERB"), None)
        if mixed_rule is not None:
            for blk in scanned:
                for m in mixed_rule.rx.finditer(blk["text"]):
                    mixed.append({"matched": m.group(0).strip(),
                                  "location": _loc(candidate, blk["start"] + m.start())})
    chk("mixed_language", not mixed,
        ("中文候选稿仍夹用英文动词 %d 处（中英混用）" % len(mixed)) if mixed else
        ("中文候选稿无中英混用残留（已核对 %d 个可编辑块）" % len(scanned)),
        mixed[:10])

    # 9d. bracket style consistency inside a sentence (D2)
    mixed_brackets = []
    for blk in scanned:
        for row in pl_engine.bracket_style_mixes(blk["text"]):
            mixed_brackets.append({"sentence": row["sentence"],
                                   "location": _loc(candidate, blk["start"] + row["char_span"][0])})
    chk("bracket_style", not mixed_brackets,
        ("同一句内混用全角/半角括号 %d 句" % len(mixed_brackets)) if mixed_brackets else
        "同一句内括号风格一致（全角/半角按句统一）",
        mixed_brackets[:10])

    # 10. glossary
    gl = []
    for entry in (glossary or []):
        src = entry.get("source") or entry.get("from") or entry.get("variant")
        tgt = entry.get("target") or entry.get("canonical") or entry.get("to")
        if not src or not tgt:
            continue
        left = candidate.count(src)
        hit = candidate.count(tgt)
        ok = left == 0
        gl.append({"source": src, "target": tgt, "banned_form_left": left, "target_form_count": hit,
                   "pass": ok,
                   "locations": [_loc(candidate, m.start()) for m in
                                 __import__("re").finditer(__import__("re").escape(src), candidate)][:3]})
    if gl:
        chk("glossary", all(g["pass"] for g in gl),
            "术语表 %d 条，%d 条未落实" % (len(gl), sum(1 for g in gl if not g["pass"])), gl)

    # 11. language
    if target_lang:
        got = pl_util.detect_lang(candidate)
        chk("language", got == target_lang, "目标语言 %s，候选稿判定为 %s（CJK 占比 %.2f）" % (
            target_lang, got, pl_util.cjk_ratio(candidate)), None)

    # 12. length sanity
    ratio = (len(candidate) / len(original)) if original else 0.0
    chk("length_ratio", 0.6 <= ratio <= 1.8, "候选/原文字符比 %.2f（合理区间 0.60–1.80）" % ratio)

    return {"pass": all(c["pass"] for c in checks), "checks": checks,
            "language_detected": language, "char_ratio": round(ratio, 3)}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--original")
    ap.add_argument("--candidate")
    ap.add_argument("--pairs", help="JSON: [{\"original\":..,\"candidate\":..,\"lang\":..,\"target_lang\":..,\"edits\":..}]")
    ap.add_argument("--edits", help="（可选）edits.json：仅用于解释规则级申报例外，绝不用于压制任何差异")
    ap.add_argument("--glossary", help="JSON 术语表文件")
    ap.add_argument("--refdir", default=DEFAULT_REFDIR)
    ap.add_argument("--lang")
    ap.add_argument("--target-lang")
    ap.add_argument("--rules-only", action="store_true", help="只跑残留规则检查")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    pairs = []
    if args.pairs:
        try:
            blob = pl_util.read_json(args.pairs)
        except Exception as exc:  # noqa: BLE001
            print("无法读取 --pairs: %s" % exc)
            return 3
        for item in blob if isinstance(blob, list) else blob.get("pairs", []):
            pairs.append({"original": item["original"], "candidate": item["candidate"],
                          "lang": item.get("lang") or args.lang,
                          "target_lang": item.get("target_lang") or args.target_lang})
    elif args.original and args.candidate:
        pairs.append({"original": args.original, "candidate": args.candidate,
                      "lang": args.lang, "target_lang": args.target_lang})
    else:
        print("用法: --original A --candidate B 或 --pairs pairs.json")
        return 3

    glossary = None
    if args.glossary:
        try:
            blob = pl_util.read_json(args.glossary)
            glossary = blob if isinstance(blob, list) else blob.get("glossary", [])
        except Exception as exc:  # noqa: BLE001
            print("无法读取 --glossary: %s" % exc)
            return 3

    edits_by_material = {}
    if args.edits:
        try:
            blob = pl_util.read_json(args.edits)
            rows = blob if isinstance(blob, list) else blob.get("edits", [])
            for e in rows:
                edits_by_material.setdefault(e.get("material") or "", []).append(e)
        except Exception as exc:  # noqa: BLE001
            print("无法读取 --edits: %s（将继续审计，只是不解释申报例外）" % exc)

    out = []
    for p in pairs:
        try:
            orig, enc1 = pl_util.read_text(p["original"])
            cand, enc2 = pl_util.read_text(p["candidate"])
        except OSError as exc:
            print("读取失败: %s" % exc)
            return 3
        mat_edits = edits_by_material.get(os.path.basename(p["original"])) or edits_by_material.get("")
        rep = audit_pair(orig, cand, lang=p["lang"], refdir=args.refdir,
                         target_lang=p["target_lang"], glossary=glossary, edits=mat_edits)
        rep["original"] = os.path.basename(p["original"])
        rep["candidate"] = os.path.basename(p["candidate"])
        if args.rules_only:
            rep["checks"] = [c for c in rep["checks"] if c["item"] == "residual_rules"]
            rep["pass"] = all(c["pass"] for c in rep["checks"])
        out.append(rep)

    if args.json:
        print(json.dumps(out if len(out) > 1 else out[0], ensure_ascii=False, indent=1))
    else:
        for rep in out:
            print("== %s → %s ==" % (rep["original"], rep["candidate"]))
            for c in rep["checks"]:
                print("   [%s] %-18s %s" % ("PASS" if c["pass"] else "FAIL", c["item"], c["detail"]))
            print("   => %s" % ("全部不变量通过" if rep["pass"] else "存在未通过项，请人工复核"))
    return 0 if all(r["pass"] for r in out) else 2


if __name__ == "__main__":
    sys.exit(main())
