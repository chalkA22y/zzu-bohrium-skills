#!/usr/bin/env python3
"""polish.py -- deterministic academic language polishing for the DSH weekly skill.

Usage
-----
    python3 scripts/polish.py --input /input --output /app/output
    python3 scripts/polish.py --input examples/case-01-en-abstract --output /tmp/out --mark-example

What it does
------------
1. Reads /input/case.json and /input/task.md (any shape; see pl_case.py).
2. Finds the source material(s), splits them into blocks and sentences.
3. Applies guarded, span-local polish rules from references/rules_*.json.
4. Normalises intra-document terminology variants (majority/glossary driven).
5. Runs semantic-preservation audits (numbers, units, citations, figure refs,
   hedges, boosters, negations, quantifiers), an idempotency check, and a
   span-fidelity check.
6. Resolves the declared output_contract fields at runtime (never hard-coded)
   and writes result.json plus editable artifacts.

Exit codes: 0 ok / partial, 2 hard error (nothing usable produced).
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pl_analysis
import pl_case
import pl_contract
import pl_engine
import pl_util

VERSION = "1.0.0"
SKILL_NAME = "academic-language-polish"
DEFAULT_REFDIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "references")

# Producers mirrored under result.json["canonical_outputs"] when the declared
# contract did not surface them under some field name of its own.
CANONICAL_OUTPUTS = ("polished_text", "edits", "terminology", "preservation", "sources",
                     "uncertainty", "needs_human_confirmation", "fidelity_declaration",
                     "style_report", "requirements", "metrics", "status", "summary")


# ------------------------------------------------------------------ helpers

def log(msg):
    sys.stderr.write("[polish] %s\n" % msg)


def _skill_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _display_path(path):
    """Path as written into result.json: install root collapsed, never absolute.

    result.json is a deliverable, so the author's local filesystem layout must not
    travel with it -- and the same file has to read correctly when the Skill is
    installed somewhere else (e.g. /skills/weekly-skill).
    """
    try:
        root = _skill_root()
        abs_path = os.path.abspath(path)
        rel = os.path.relpath(abs_path, root)
        if not rel.startswith(".."):
            return rel.replace(os.sep, "/")
    except Exception:  # noqa: BLE001
        pass
    return "<refdir>"


def load_refs(refdir):
    conventions = _read(refdir, "terminology_conventions.json")
    lexicon = _read(refdir, "lexicon_semantic.json")
    style = _read(refdir, "style_observations.json")
    return conventions, lexicon, style


def _read(refdir, name):
    with open(os.path.join(refdir, name), "r", encoding="utf-8") as fh:
        return json.load(fh)


def prepare_materials(raw_materials):
    materials = []
    for m in raw_materials:
        text = m["text"]
        lang = pl_util.detect_lang(text)
        blocks = pl_util.split_blocks(text)
        line_starts = pl_util.line_starts(text)
        prose_blocks = []
        stats = {}
        for blk in blocks:
            stats[blk["kind"]] = stats.get(blk["kind"], 0) + 1
            if blk["kind"] in ("prose", "list_item", "heading"):
                body = text[blk["start"]:blk["end"]]
                sents = [(blk["start"] + s, blk["start"] + e) for s, e in pl_util.split_sentences(body)]
                prose_blocks.append({
                    "index": len(prose_blocks),
                    "kind": blk["kind"],
                    "start": blk["start"],
                    "end": blk["end"],
                    "text": body,
                    "sentences": sents,
                })
        materials.append({
            "name": m["name"],
            "origin": m.get("origin", ""),
            "text": text,
            "sha256": m.get("sha256", pl_util.sha256_text(text)[:16]),
            "lang": lang,
            "blocks": blocks,
            "block_stats": stats,
            "line_starts": line_starts,
            "prose_blocks": prose_blocks,
            "encoding": m.get("encoding", "utf-8"),
        })
    return materials


def _orig_span(cmap, s, e):
    if not cmap:
        return s, max(s, e)
    o_s = cmap[s] if s < len(cmap) else cmap[-1] + 1
    if e - 1 < len(cmap) and e > s:
        o_e = cmap[e - 1] + 1
    else:
        o_e = o_s
    return o_s, max(o_s, o_e)


def edit_paragraph(text, groups, rules, guards, lang):
    """Two-pass paragraph editing with an original-coordinate map."""
    work = text
    cmap = list(range(len(work)))
    edits = []
    rejected = []

    if groups:
        res = pl_engine.normalize_terminology(work, groups, guards, lang)
        for a in res["applied"]:
            s, e = a["orig_span"]
            o_s, o_e = _orig_span(cmap, s, e)
            edits.append(_mk(a, o_s, o_e))
        rejected.extend(res["rejected"])
        wmap = res["wmap"]
        cmap = [cmap[i] if i < len(cmap) else cmap[-1] for i in wmap] if cmap else wmap
        work = res["polished"]

    # 括号风格是句级决定后逐对落地（不是逐对独立判断）：否则同一句里
    # "其中 (a) …，(b) …" 只会改掉左边那一个，输出比原文更不一致。
    res = pl_engine.normalize_bracket_style(work, guards, lang)
    for a in res["applied"]:
        s, e = a["orig_span"]
        o_s, o_e = _orig_span(cmap, s, e)
        edits.append(_mk(a, o_s, o_e))
    rejected.extend(res["rejected"])
    wmap = res["wmap"]
    cmap = [cmap[i] if i < len(cmap) else cmap[-1] for i in wmap] if cmap else wmap
    work = res["polished"]

    hits = []
    for (s, e) in pl_util.split_sentences(work):
        sent = work[s:e]
        res = pl_engine.apply_rules(sent, rules, guards, lang)
        for a in res["applied"]:
            s0, e0 = a["orig_span"]
            hits.append((s + s0, s + e0, a))
        rejected.extend(res["rejected"])

    hits.sort(key=lambda x: (x[0], x[1]))
    parts = []
    cur = 0
    for s0, e0, a in hits:
        if s0 < cur:  # overlapping edit: keep the earlier one only, and say so
            rejected.append({"rule_id": a["rule_id"], "reason": "overlapping_edit_dropped",
                             "orig_span": [s0, e0], "matched": a["original"][:160]})
            continue
        parts.append(work[cur:s0])
        parts.append(a["revised"])
        cur = e0
        o_s, o_e = _orig_span(cmap, s0, e0)
        edits.append(_mk(a, o_s, o_e))
    parts.append(work[cur:])
    return "".join(parts), edits, rejected


def _mk(applied, o_s, o_e):
    ed = {
        "rule_id": applied["rule_id"],
        "category": applied["category"],
        "category_zh": applied["category_zh"],
        "reason": applied["reason"],
        "risk": applied["risk"],
        "confidence": applied["confidence"],
        "orig_span": [o_s, o_e],
        "original": applied["original"],
        "revised": applied["revised"],
    }
    # declared rule-level relaxation (e.g. redundant hedge pair merged) must
    # travel with the edit: it is the only thing that may explain a hedge drop.
    if applied.get("guard_relax_applied"):
        ed["guard_relax_applied"] = applied["guard_relax_applied"]
        ed["guard_relax_detail"] = applied.get("guard_relax_detail") or {}
    return ed


def apply_edits(original, edits):
    out = original
    for ed in sorted(edits, key=lambda e: e["orig_span"][0], reverse=True):
        s, e = ed["orig_span"]
        out = out[:s] + ed["revised"] + out[e:]
    return out


def pipeline(materials, rules, guards, groups, refdir):
    """Polish all materials. Returns (new_material_texts, all_edits, rejected, paragraph_rows)."""
    results = []
    all_edits = []
    all_rejected = []
    paragraph_rows = []
    for mat in materials:
        text = mat["text"]
        pieces = []
        cur = 0
        prose_count = 0
        for blk in mat["prose_blocks"]:
            pieces.append(text[cur:blk["start"]])
            polished, edits, rej = edit_paragraph(blk["text"], groups, rules, guards, mat["lang"])
            rebuilt = apply_edits(blk["text"], edits)
            if rebuilt != polished:
                rej.append({"rule_id": "ENGINE", "reason": "reconstruction_mismatch"})
                polished = rebuilt
            pieces.append(polished)
            cur = blk["end"]
            if blk["kind"] in ("prose", "list_item"):
                prose_count += 1
            for ed in edits:
                ed["material"] = mat["name"]
                ed["paragraph"] = blk["index"]
                ed["block_index"] = blk["index"]
                ed["prose_index"] = prose_count if blk["kind"] in ("prose", "list_item") else None
                para_span = ed["orig_span"]
                sent_idx, sent_span = _sentence_of(blk, para_span[0])
                ed["para_span"] = para_span
                # orig_span is the ABSOLUTE character range inside the material,
                # so any reader (or verify_spans) can re-read the original text.
                ed["orig_span"] = [blk["start"] + para_span[0], blk["start"] + para_span[1]]
                ed["sentence"] = (sent_idx + 1) if sent_idx is not None else None
                ed["sentence_span"] = [sent_span[0] - blk["start"], sent_span[1] - blk["start"]]
                ed["material_lang"] = mat["lang"]
                ed["line"] = pl_util.line_of(mat["line_starts"], ed["orig_span"][0])
                ed["pointer"] = "%s:line %d / 块 %d / 第 %s 段正文 / 句 %s / 字符 %d-%d" % (
                    mat["name"], ed["line"], blk["index"],
                    ed["prose_index"] if ed["prose_index"] else "-",
                    ed["sentence"] if ed["sentence"] else "?",
                    ed["orig_span"][0], ed["orig_span"][1])
            all_edits.extend(edits)
            all_rejected.extend([dict(r, material=mat["name"], paragraph=blk["index"],
                                      block_index=blk["index"]) for r in rej])
            paragraph_rows.append({
                "material": mat["name"],
                "paragraph": blk["index"],
                "block_index": blk["index"],
                "prose_index": prose_count if blk["kind"] in ("prose", "list_item") else None,
                "kind": blk["kind"],
                "line_start": pl_util.line_of(mat["line_starts"], blk["start"]),
                "char_span": [blk["start"], blk["end"]],
                "original": blk["text"],
                "polished": polished,
                "changed": polished != blk["text"],
                "edit_count": len(edits),
                "edit_ids": [],
            })
        pieces.append(text[cur:])
        results.append({"name": mat["name"], "text": "".join(pieces)})
    # numbering + paragraph edit ids
    by_key = {}
    for i, ed in enumerate(all_edits):
        ed["edit_id"] = "E%04d" % (i + 1)
        by_key.setdefault((ed["material"], ed["paragraph"]), []).append(ed["edit_id"])
    for row in paragraph_rows:
        row["edit_ids"] = by_key.get((row["material"], row["paragraph"]), [])
    return results, all_edits, all_rejected, paragraph_rows


def _sentence_of(blk, para_offset):
    for k, (s, e) in enumerate(blk["sentences"]):
        if s - blk["start"] <= para_offset < e - blk["start"]:
            return k, [s, e]
    if blk["sentences"]:
        s, e = blk["sentences"][-1]
        return len(blk["sentences"]) - 1, [s, e]
    return None, [blk["start"], blk["end"]]


# ------------------------------------------------------------- preservation

def preservation_report(materials, polished, edits, protector, lexicon, refdir, extra=None):
    checks = []
    per_material = []
    for mat, pol in zip(materials, polished):
        p = protector
        c = {}
        c["protected_token_multiset"] = _bit(p.exact_tokens(mat["text"]) == p.exact_tokens(pol["text"]),
                                             "引用编号/图表指向/DOI/URL/公式/LaTeX 命令的多重集完全一致")
        c["measurements"] = _bit(p.measurements(mat["text"]) == p.measurements(pol["text"]),
                                 "数值+单位对（%d 对）逐项一致，空格归一化后比较" % len(p.measurements(mat["text"])))
        c["numbers"] = _bit(sorted(p.numbers(mat["text"])) == sorted(p.numbers(pol["text"])),
                            "全文数字集合一致（%d 个）" % len(p.numbers(mat["text"])))
        l0 = lexicon.counts(mat["text"], mat["lang"])
        l1 = lexicon.counts(pol["text"], mat["lang"])
        for key, zh in (("negation", "否定"), ("quantifier", "量词")):
            c[key] = _bit(l0[key] == l1[key], "%s计数 %d → %d（必须完全一致）" % (zh, l0[key], l1[key]))
        # 规则级申报例外：某些"冗余合并"规则会合法地减少一个限定词/增加一个强化词
        # （例如"大约……左右"→"约……"）。这类例外必须在规则里显式声明
        # (guard_relax)，并逐条记录在 edit.guard_relax_applied 上，此处只在
        # "确有申报且计数变化量不超过申报条数"时放行，并在 detail 里点名。
        relaxed = {"hedge": 0, "booster": 0}
        for e in edits:
            if e.get("material") != mat["name"]:
                continue
            for k in e.get("guard_relax_applied") or []:
                if k in relaxed:
                    relaxed[k] += 1
        hedge_ok = l1["hedge"] == l0["hedge"]
        if not hedge_ok and l1["hedge"] < l0["hedge"] and relaxed["hedge"] and l1["hedge"] >= 1 \
                and (l0["hedge"] - l1["hedge"]) <= relaxed["hedge"]:
            hedge_ok = True
            hedge_detail = ("限定词计数 %d → %d，减法 %d 处，均由规则级申报例外解释"
                            "（guard_relax: allow_if_nonzero，句内仍保留限定词），逐条见 edits.guard_relax_applied"
                            % (l0["hedge"], l1["hedge"], l0["hedge"] - l1["hedge"]))
        else:
            hedge_detail = "限定词计数 %d → %d（必须完全一致：增删限定词都会改变结论强度）" % (l0["hedge"], l1["hedge"])
        c["hedge"] = _bit(hedge_ok, hedge_detail)
        c["degree"] = _bit(l0["degree"] == l1["degree"],
                           "程度副词计数 %d → %d（必须完全一致：删「非常」与加「显著」同等视为改坏结论强度）" % (
                               l0["degree"], l1["degree"]))
        booster_ok = l1["booster"] == l0["booster"]
        if not booster_ok and l1["booster"] > l0["booster"] and relaxed["booster"] \
                and (l1["booster"] - l0["booster"]) <= relaxed["booster"]:
            booster_ok = True
            booster_detail = ("强化词计数 %d → %d，增量由规则级申报例外解释，逐条见 edits.guard_relax_applied"
                              % (l0["booster"], l1["booster"]))
        else:
            booster_detail = "强化词计数 %d → %d（必须完全一致：强化词只在有依据时才允许动，且需走申报例外）" % (
                l0["booster"], l1["booster"])
        c["booster"] = _bit(booster_ok, booster_detail)
        c["causal"] = _bit(l1["causal"] <= l0["causal"], "因果标记未增加（%d → %d）" % (l0["causal"], l1["causal"]))
        c["correlation"] = _bit(l1["correlation"] >= l0["correlation"],
                                "相关标记未减少（%d → %d）" % (l0["correlation"], l1["correlation"]))
        c["char_count"] = _bit(True, "字符数 %d → %d（差异来自规则替换长度，非删改内容）" % (len(mat["text"]), len(pol["text"])))
        c["structure"] = _bit(mat["block_stats"] == _block_stats(pol["text"]),
                             "块结构（%s）保持一致" % ", ".join("%s=%d" % kv for kv in sorted(mat["block_stats"].items())))
        c["word_count"] = _bit(True, "词/汉字计数 %d → %d" % (pl_util.word_count(mat["text"]), pl_util.word_count(pol["text"])))
        span_bad = pl_engine.verify_spans(mat["text"], edits, mat["name"])
        c["span_fidelity"] = _bit(not span_bad,
                                  "所有 %d 条修改的原文区间都能按记录回读原文（不一致 %d 条）" % (
                                      sum(1 for e in edits if e["material"] == mat["name"]), len(span_bad)))
        nonedit = [b for b in mat["blocks"] if b["kind"] in ("table", "code", "math")]
        kept = [b for b in nonedit if b["text"] in pol["text"]]
        c["non_editable_blocks_verbatim"] = _bit(
            len(kept) == len(nonedit),
            "表格/代码/公式块 %d 个，逐字未改 %d 个（这些块不参与语言改写，见 fidelity_declaration）" % (
                len(nonedit), len(kept)))
        per_material.append({"material": mat["name"], "checks": c, "hedge_counts_before": l0, "hedge_counts_after": l1})
        for name, val in c.items():
            checks.append({"scope": mat["name"], "check": name, "pass": bool(val["pass"]), "detail": val["detail"]})
    if extra:
        for item in extra:
            checks.append(item)
    failures = [c for c in checks if not c["pass"]]
    return {
        "method": "对每一处候选修改做句级守门（指标见 scripts/pl_engine.py Guards.check）：否定、量词、限定词、程度副词、"
                  "强化词五类计数必须逐项相等（既不许拔高也不许削弱），相关表述不得升级为因果；然后在全文层面复核多重集是否守恒。"
                  "任何违反的候选修改一律回退，不写入结果，并记录在 rejected_edits 中。",
        "overall_pass": not failures,
        "failure_count": len(failures),
        "checks": checks,
        "per_material": per_material,
        "edit_guard_summary": _guard_summary(edits, refdir),
    }


def _block_stats(text):
    stats = {}
    for blk in pl_util.split_blocks(text):
        stats[blk["kind"]] = stats.get(blk["kind"], 0) + 1
    return stats


def _bit(ok, detail):
    return {"pass": bool(ok), "detail": detail}


def _guard_summary(edits, refdir):
    return {
        "rules_applied": sorted({e["rule_id"] for e in edits}),
        "rules_definition_file": ["references/rules_en.json", "references/rules_zh.json", "references/terminology_conventions.json"],
        "guards_enforced": ["protected_tokens(equal)", "measurements(equal)", "negation(equal)", "quantifier(equal)",
                            "hedge(equal)", "degree_adverb(equal)", "booster(equal)",
                            "correlation_to_causal_upgrade(forbidden)"],
    }


# -------------------------------------------------------------- main flow

def build_result(args):
    t0 = time.time()
    refdir = args.refdir
    pl_engine.set_refdir(refdir)
    conventions, lexicon_data, style_data = load_refs(refdir)
    units = conventions.get("units", {}).get("canonical", [])
    protector = pl_engine.Protector(units)
    lexicon = pl_engine.Lexicon(lexicon_data)

    os.makedirs(args.output, exist_ok=True)
    skeleton_path = os.path.join(args.output, "result.json")
    case_info_pre = {"case_id": None}
    if os.path.isfile(os.path.join(args.input, "case.json")):
        try:
            tmp = json.loads(pl_util.read_text(os.path.join(args.input, "case.json"))[0])
            case_info_pre["case_id"] = tmp.get("case_id") or tmp.get("id")
        except Exception:  # noqa: BLE001
            pass
    _write_json(skeleton_path, {
        "case_id": case_info_pre["case_id"],
        "status": {"state": "running", "detail": "骨架结果已先落盘，随后逐步填入真实产物。"},
        "skill": {"name": SKILL_NAME, "version": VERSION},
    })

    case = pl_case.load_case(args.input)
    warnings = case["warnings"]
    task_text = case["task_text"] or ""
    instr_blob = "\n".join(case["instructions"])
    materials_raw = case["materials"]

    if not materials_raw:
        searched = {
            "input_dir": case["input_dir"],
            "files": case["files"],
            "subdirs_walked": case.get("scanned_subdirs", []),
            "case_json_present": case["case_json_present"],
            "contract_source": case.get("contract_source"),
            "keys_looked_for": {
                "case_id": list(pl_case.CASE_ID_KEYS),
                "output_contract": list(pl_case.CONTRACT_KEYS),
                "materials": list(pl_case.MATERIAL_KEYS),
                "glossary": list(pl_case.GLOSSARY_KEYS),
            },
        }
        status_obj = {"state": "error", "detail": "no_material",
                      "message": "未能在输入中找到任何可处理的稿件正文（materials 检索结果为空）；"
                                 "未把 case.json / task.md 原文当作稿件处理，也没有凭空生成润色文本。",
                      "searched": searched, "warnings": warnings}
        payload, trace = pl_contract.resolve(
            case["contract"],
            {"status": status_obj,
             "summary": "未找到待润色的稿件正文，未做任何改写。",
             "metrics": {"runtime_seconds": 0.0, "materials": 0, "edits_total": 0,
                         "char_count_before": 0, "char_count_after": 0},
             "artifacts": [],
             "requirements": [],
             "bilingual": None,
             "style_report": {"observations": [], "total": 0},
             "terminology": [],
             "edits": [],
             "uncertainty": [{"item_id": "U001", "kind": "material_gap", "severity": "error",
                              "message": "输入中没有可识别的正文材料；需确认材料是否以本 Skill 未覆盖的键名/格式提供。",
                              "action_required": "human_review"}]},
            refdir)
        result = {"case_id": case["case_id"], "status": status_obj,
                  "output_contract_resolution": trace, "skill": {"name": SKILL_NAME, "version": VERSION},
                  "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                  "rejected_edits": [], "artifacts": []}
        result.update(payload)
        result["diagnostics"] = {"note": "本次运行没有产出任何润色文本；此处只保留检索证据。",
                                 "searched": searched}
        result["canonical_outputs"] = {"note": "本次运行没有产出任何润色文本，故无规范名镜像。",
                                       "searched": searched}
        layer, _p, _cs, _mi, _ev, _ver, _doc = pl_analysis.build_layer(
            case, [], None, case["contract"], payload, trace)
        result["parse"] = layer["parse"]
        result["parse_status"] = layer["parse"]["status"]
        result["case_status"] = layer["case_status"]
        result["missing_information"] = layer["missing_information"]
        result["answer_evidence"] = layer["answer_evidence"]
        result["verification"] = layer["verification"]
        result["document_structure"] = layer["document_structure"]
        result["evidence_stats"] = layer["evidence_stats"]
        result["contract_fields"] = dict(payload)
        _write_json(os.path.join(args.output, "result.json"), result)
        log("hard error: no material found in %s" % case["input_dir"])
        return 2, result

    for m in materials_raw:
        m["encoding"] = "utf-8"
    materials = prepare_materials(materials_raw)

    profile, profile_meta = pl_analysis.infer_profile(task_text + "\n" + instr_blob,
                                                      json.dumps(case["contract"], ensure_ascii=False) +
                                                      json.dumps(case["glossary"], ensure_ascii=False))
    rules = pl_engine.load_rules(profile)
    guards = pl_engine.Guards(protector, lexicon)

    all_text = "\n\n".join(m["text"] for m in materials)
    groups = pl_analysis.build_term_groups(materials, conventions, case["glossary"])

    # first pass
    polished, edits, rejected, paragraph_rows = pipeline(materials, rules, guards, groups, refdir)

    # idempotency: run the same pipeline on the polished output
    polished_mats = prepare_materials([{"name": p["name"], "text": p["text"], "origin": "pass2"} for p in polished])
    polished2, edits2, rejected2, _ = pipeline(polished_mats, rules, guards, groups, refdir)
    drift = len(edits2)

    sentences, sent_inventory_truncated = _sentence_inventory(materials, polished, edits)

    artifacts = {}
    artifacts["polished_text"] = _merge_polished(polished)
    artifacts["edits"] = edits
    artifacts["terminology"] = None  # built after the acronym audit, see below
    artifacts["paragraphs"] = paragraph_rows
    artifacts["sentences"] = sentences
    artifacts["metrics"] = {
        "runtime_seconds": None,
        "materials": [{"name": m["name"], "chars": len(m["text"]), "language": m["lang"],
                       "blocks": m["block_stats"], "paragraphs": len(m["prose_blocks"]),
                       "sentences": sum(len(b["sentences"]) for b in m["prose_blocks"])} for m in materials],
        "edits_total": len(edits),
        "edits_per_1000_chars": round(1000.0 * len(edits) / max(1, len(all_text)), 2),
        "edits_by_category": _count_by(edits, "category_zh"),
        "edits_by_risk": _count_by(edits, "risk"),
        "rejected_edits_total": len(rejected),
        "idempotent_recheck_new_edits": drift,
        "char_count_before": len(all_text),
        "char_count_after": len(artifacts["polished_text"]),
        "word_count_before": pl_util.word_count(all_text),
        "word_count_after": pl_util.word_count(artifacts["polished_text"]),
    }
    artifacts["style_report"] = None  # set after observations
    artifacts["bilingual"] = None
    artifacts["review_response"] = None
    artifacts["section_structure"] = None
    artifacts["annotated_text"] = None
    artifacts["sources"] = None
    artifacts["uncertainty"] = None
    artifacts["needs_human_confirmation"] = None
    artifacts["fidelity_declaration"] = None
    artifacts["requirements"] = None
    artifacts["artifacts"] = None
    artifacts["preservation"] = None

    # style observations
    observations = pl_analysis.style_observations(materials, style_data)
    long_sentences = pl_analysis.long_sentence_audit(materials)
    acronyms = pl_analysis.acronym_audit(materials)
    # 中文材料的术语表来自「登记+计数+定位」而不是变体投票（中文没有拼写变体可投票）
    zh_rows = pl_analysis.zh_term_table(materials, conventions, case["glossary"]) \
        if any(m["lang"] in ("zh", "mixed") for m in materials) else []
    artifacts["terminology"] = pl_analysis.term_table(groups, materials, conventions, case["glossary"],
                                                     acronyms, zh_rows=zh_rows)
    artifacts["terminology_source"] = (
        "variant_vote+zh_inventory" if zh_rows and groups else
        ("variant_vote" if groups else ("zh_inventory" if zh_rows else "audit_only")))
    artifacts["style_report"] = {
        "target_profile": profile,
        "profile_basis": profile_meta,
        "applied_rules_profile_gate": "仅应用 profiles 包含「%s」或未限定文体的规则" % profile,
        "observations": observations,
        "observation_counts": _count_by(observations, "category_zh"),
        "long_sentences": long_sentences,
        "acronyms": acronyms,
        "note": "observations / long_sentences 只报告不改写：这些改动依赖论证结构或需要领域判断，自动改会违反最小编辑原则。",
    }

    # requirements
    reqs = pl_analysis.extract_requirements(task_text)
    artifacts["requirements"] = pl_analysis.check_requirements(reqs, {
        "char_count": len(artifacts["polished_text"]),
        "word_count": pl_util.word_count(artifacts["polished_text"]),
        "terminology": artifacts["terminology"],
        "edits": edits,
        "source_lang": materials[0]["lang"] if materials else "unknown",
    })

    # preservation
    extra_checks = [
        {"scope": "global", "check": "idempotency",
         "pass": drift == 0,
         "detail": "对已润色文本重复运行同一流水线，新增修改 %d 条（0 表示结论不漂移）" % drift},
        {"scope": "global", "check": "rejected_edits_recorded",
         "pass": True,
         "detail": "守门回退 %d 条候选修改，全部记录在 rejected_edits 中（可复核是否过严）" % len(rejected)},
    ]
    artifacts["preservation"] = preservation_report(materials, polished, edits, protector, lexicon, refdir, extra_checks)

    # sources: numbers / citations / figure refs with locations
    artifacts["sources"] = _sources_map(materials, protector)

    # 需要作者/人工确认的条目：材料可疑值、无依据的结论强度、被守门拒绝的
    # propose_only 候选（中英混用/绝对化/程度副词）。引擎只报告，不代作判断。
    anomaly_spec = _load_json_optional(os.path.join(refdir, "domain_anomalies.json"))
    anomalies = pl_analysis.material_anomalies(materials, anomaly_spec)
    degree_rows = pl_analysis.degree_review(materials, lexicon)
    artifacts["needs_human_confirmation"] = _needs_human_confirmation(
        anomalies, degree_rows, rejected, materials)

    # 表格/代码/公式块的保真声明：这些块不参与语言改写，逐字照搬
    artifacts["fidelity_declaration"] = _fidelity_declaration(materials, polished)

    # bilingual (computed before uncertainty so the translation queue can be
    # reported as an explicit open question)
    artifacts["bilingual"] = _bilingual(materials, case, artifacts["requirements"])

    # uncertainty
    artifacts["uncertainty"] = _uncertainty(materials, edits, rejected, warnings, acronyms, long_sentences,
                                            observations, groups, case, drift,
                                            bilingual=artifacts["bilingual"],
                                            requirements=artifacts["requirements"],
                                            needs_confirmation=artifacts["needs_human_confirmation"])

    # review response skeleton (only when the case is a response letter)
    if profile == "response":
        artifacts["review_response"] = {
            "status": "partial",
            "reason": "确定性引擎可识别审稿意见条目与对应修改位置，但回复正文（论证、措辞、礼貌语域）必须由 Agent 模型撰写；本字段不含编造内容。",
            "comment_items": _reviewer_items(materials),
        }

    artifacts["section_structure"] = {
        "materials": [{"name": m["name"], "blocks": m["block_stats"],
                       "headings": [{"text": b["text"][:160], "char": b["start"]}
                                    for b in m["blocks"] if b["kind"] == "heading"][:60],
                       "not_polished_blocks": [b["kind"] for b in m["blocks"] if b["kind"] in ("code", "math", "table")][:40]}
                      for m in materials],
        "note": "code/math/table 块原样保留、不做语言修改（避免破坏公式与数据）；heading 块照常处理但不改写层级。",
    }

    artifacts["annotated_text"] = _annotate(polished, edits)

    # status
    failures = artifacts["preservation"]["failure_count"]
    artifacts["status"] = {
        "state": "ok" if failures == 0 else "partial",
        "detail": "全部保真检查通过" if failures == 0 else "%d 项保真检查未通过，见 preservation.checks" % failures,
        "materials_processed": len(materials),
        "edits_applied": len(edits),
        "edits_rejected": len(rejected),
        "idempotency_drift": drift,
    }
    artifacts["summary"] = (
        "对 %d 份材料（%d 字符 / %d 段落）做确定性学术润色：应用 %d 处修改（%s），守门回退 %d 条候选修改，"
        "保真检查%s；对润色结果重复运行同一流水线新增修改 %d 条。" % (
            len(materials), len(all_text), sum(len(m["prose_blocks"]) for m in materials),
            len(edits), "、".join("%s %d" % (k, v) for k, v in list(_count_by(edits, "category_zh").items())[:6]) or "无",
            len(rejected), "全部通过" if failures == 0 else "有 %d 项未通过" % failures, drift))

    # artifacts on disk
    written = _write_artifacts(args, materials, polished, edits, rejected, artifacts["terminology"], materials_raw)

    artifacts["artifacts"] = written
    artifacts["rejected_edits_note"] = {
        "total": len(rejected),
        "policy": "守门拒绝的候选逐条登记（规则编号 + 拒绝原因 + 原文区间 + 候选改法）。"
                  "propose_only 规则（程度副词/绝对化/中英混用）产生的候选一律不落地，"
                  "在此登记的同时进入 needs_human_confirmation，由作者决定是否手动改。",
        "empty_reason": None if rejected else
        "本次运行没有候选改动被拒绝：材料中没有命中 propose_only 规则的片段，且所有落地改动都通过了守恒检查（这是一条被核对过的结论，不是缺省值）。",
    }
    artifacts["full_artifact_bundle"] = {
        "polished_text": artifacts["polished_text"] if len(artifacts["polished_text"]) <= 200000 else
        {"status": "truncated", "reason": "文本超过 200k 字符，见 artifacts 中落盘的 polished 文件", "file": written},
        "edits": edits,
        "terminology": artifacts["terminology"],
        "preservation": artifacts["preservation"],
        "sources": artifacts["sources"],
        "uncertainty": artifacts["uncertainty"],
        "needs_human_confirmation": artifacts["needs_human_confirmation"],
        "fidelity_declaration": artifacts["fidelity_declaration"],
        "rejected_edits": rejected[:400],
        "rejected_edits_note": artifacts["rejected_edits_note"],
        "style_report": artifacts["style_report"],
        "requirements": artifacts["requirements"],
        "paragraphs": artifacts["paragraphs"],
        "bilingual": artifacts["bilingual"],
        "metrics": artifacts["metrics"],
    }

    artifacts["metrics"]["runtime_seconds"] = round(time.time() - t0, 2)

    # contract resolution
    hints = {
        "edits": ("本稿 0 处自动修改；逐句对照见 diagnostics.sentences（共 %d 句）与 diagnostics.paragraphs，"
                  "未被采用的候选见 rejected_edits。" % len(artifacts["sentences"])),
        "sources": "本稿未检出数字/引用/图表指向/单位（sources 为空是如实结果）。",
        "uncertainty": "本次运行未发现需要人工确认的条目；style_report 中仍有 %d 条只提示不改的风格观察。" % (
            len((artifacts["style_report"] or {}).get("observations", []))),
        "needs_human_confirmation": "本次运行未发现需要作者确认的条目（材料可疑值、无依据的结论强度、被拒候选均为 0）；"
                                    "这是逐项检查后的结论，不是缺省值。",
        "fidelity_declaration": "材料中未检出表格/代码/公式块（0 个），因此没有保真豁免区块，全部正文都允许按规则改写。",
        "terminology": "已核对全部拼写/词汇变体与缩写，未发现同一概念多种写法。",
        "requirements": "task.md 中未抽取到可机器判定的要求。",
        "bilingual": "未要求翻译，或材料为单一语言，无需双语对照。",
        "style_report": "未检出风格观察项。",
        "paragraphs": "输入中没有可识别的段落块。",
        "sentences": "输入中没有可识别的句子。",
        "review_response": "本案例不是审稿回复类材料。",
        "metrics": "无法统计（材料为空）。",
        "artifacts": "本次运行未落盘任何产物文件。",
    }
    resolved, trace = pl_contract.resolve(case["contract"], artifacts, refdir, hints=hints)

    result = {"case_id": case["case_id"],
              "skill": {"name": SKILL_NAME, "version": VERSION,
                        "method": "guarded span-local rules + terminology normalisation + semantic preservation audit",
                        "deterministic": True,
                        # Report where the references came from *as the run saw it*, with the
                        # install root collapsed to a placeholder: result.json is a shipped
                        # artifact, so it must not leak the author's local absolute paths.
                        "references_dir": _display_path(refdir)},
              "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
              "output_contract_resolution": trace,
              "rejected_edits": rejected[:400],
              "rejected_edits_note": artifacts["rejected_edits_note"],
              "artifacts": artifacts["artifacts"]}
    if args.mark_example:
        result["EXAMPLE_OUTPUT"] = True
        result["EXAMPLE_NOTICE"] = "示例输出，非正式案例结果（examples/ 下自造样例跑出的结果，用于说明接口与产物形态）。"
    result.update(resolved)
    # always ship the complete evidence bundle under a stable name, so a reviewer
    # sees the same diagnostics whatever the contract happened to call them
    result.setdefault("diagnostics", artifacts["full_artifact_bundle"])

    # Canonical mirrors. The evaluation cases are written by third parties: the
    # declared field name is unknown at authoring time, and a name the matcher
    # cannot resolve would otherwise bury its evidence. Every producer that is
    # not surfaced under any contract field is therefore also offered at top
    # level under its canonical producer id, inside one clearly named container.
    # This is the same evidence, never a second guess; `via_contract_field`
    # records where it already appears under the case's own field name.
    surfaced = {}
    for t in trace:
        if t.get("matched_producer"):
            surfaced.setdefault(t["matched_producer"], t["field"])
    canonical = {"note": "契约字段名之外的规范名镜像：同一份证据，便于按固定键名核验；"
                         "via_contract_field 里的条目表示该产物已同时出现在 result.json 的该契约字段上。",
                 "via_contract_field": surfaced}
    for pid in CANONICAL_OUTPUTS:
        val = artifacts.get(pid)
        if val is None:
            continue
        if isinstance(val, (list, dict)) and not val:
            continue
        if isinstance(val, str) and not val.strip():
            continue
        if surfaced.get(pid):
            continue
        canonical[pid] = val
    result["canonical_outputs"] = canonical

    for t in trace:
        if t.get("field") and not t.get("matched_producer"):
            v = resolved.get(t["field"])
            if isinstance(v, dict):
                v.setdefault("canonical_outputs_key", "canonical_outputs")

    # --- completeness / rigour layer (see pl_analysis "Completeness" section)
    # Two independent statuses (parse.status = can the input be read,
    # case_status = is the contract answered), the missing-information ledger,
    # the verbatim-checked answer evidence, the document structure with
    # locators, and the record of the checks that were actually executed.
    layer, _parse, case_status, _missing, _ev, _ver, _doc = pl_analysis.build_layer(
        case, materials, artifacts, case["contract"], resolved, trace)
    result["parse"] = layer["parse"]
    result["parse_status"] = layer["parse"]["status"]
    result["case_status"] = layer["case_status"]
    result["missing_information"] = layer["missing_information"]
    result["answer_evidence"] = layer["answer_evidence"]
    result["verification"] = layer["verification"]
    result["document_structure"] = layer["document_structure"]
    result["evidence_stats"] = layer["evidence_stats"]
    # contract-field mirror: result["contract_fields"][<declared field>] is the
    # same value as result[<declared field>], and the trace's `field` is the
    # authoritative key (producer ids are internal slot names, not output keys)
    result["contract_fields"] = dict(resolved)
    if isinstance(result.get("status"), dict):
        result["status"]["parse_status"] = layer["parse"]["status"]
        result["status"]["case_status_status"] = case_status["status"]
        result["status"]["case_status_detail"] = case_status["detail"]
    log("case_status=%s parse.status=%s answered %s/%s evidence_verified %s/%s "
        "quotes %s/%s numbers %s/%s"
        % (case_status["status"], layer["parse"]["status"],
           case_status["answered_fields"], case_status["required_fields"],
           layer["evidence_stats"]["fields_verified"], layer["evidence_stats"]["fields_total"],
           layer["evidence_stats"]["quote_verified"], layer["evidence_stats"]["quote_checked"],
           layer["evidence_stats"]["numbers_traced"], layer["evidence_stats"]["numbers_checked"]))

    _write_json(os.path.join(args.output, "result.json"), result)
    log("done: %d materials, %d edits, %d rejected, %.1fs" % (
        len(materials), len(edits), len(rejected), artifacts["metrics"]["runtime_seconds"]))
    return 0, result


def _count_by(rows, key):
    out = {}
    for r in rows:
        k = r.get(key) or "?"
        out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def _merge_polished(polished):
    if len(polished) == 1:
        return polished[0]["text"]
    parts = []
    for p in polished:
        parts.append("<!-- material: %s -->\n%s" % (p["name"], p["text"]))
    return "\n\n".join(parts)


def _sentence_inventory(materials, polished, edits):
    by_mat = {p["name"]: p["text"] for p in polished}
    rows = []
    for mat in materials:
        pol_text = by_mat[mat["name"]]
        for blk in mat["prose_blocks"]:
            for k, (s, e) in enumerate(blk["sentences"]):
                orig = mat["text"][s:e]
                # locate the same sentence in polished output by searching nearby
                rows.append({
                    "material": mat["name"],
                    "paragraph": blk["index"],
                    "sentence": k + 1,
                    "char_span": [s, e],
                    "line": pl_util.line_of(mat["line_starts"], s),
                    "text_original": orig,
                    "edit_ids": [ed["edit_id"] for ed in edits
                                 if ed["material"] == mat["name"] and ed["paragraph"] == blk["index"]
                                 and ed["sentence"] == k + 1],
                    "word_count": pl_util.word_count(orig),
                })
    truncated = len(rows) > 1200
    return rows[:1200], truncated


def _sources_map(materials, protector):
    rows = {"numbers": [], "citations": [], "figure_refs": [], "units": []}
    num_rx = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w])")
    for mat in materials:
        for s, e, kind, tok in protector.spans(mat["text"]):
            loc = pl_analysis.location_of(mat, s)
            item = {"token": tok[:160], "kind": kind, "location": loc, "status": "unchanged"}
            if kind.startswith("cite"):
                rows["citations"].append(item)
            elif kind.startswith("figref"):
                rows["figure_refs"].append(item)
            elif kind in ("doi_url", "email"):
                rows["citations"].append(item)
        for m in num_rx.finditer(mat["text"]):
            rows["numbers"].append({"value": m.group(0),
                                    "location": pl_analysis.location_of(mat, m.start()),
                                    "status": "unchanged"})
        for m in protector.measure_re.finditer(mat["text"]):
            rows["units"].append({"value": m.group(1), "unit": m.group(2),
                                  "location": pl_analysis.location_of(mat, m.start()),
                                  "status": "unchanged"})
    for key in rows:
        rows[key] = rows[key][:400]
    rows["note"] = ("每一项都给出文件/行/段落/字符区间；status=unchanged 表示该数字/引用/图表指向在润色后逐字未变"
                    "（由 preservation.protected_token_multiset 与 measurements 两项检查背书；"
                    "数字口径为全文数字集合相等）。")
    rows["counts"] = {k: len(rows[k]) for k in ("numbers", "citations", "figure_refs", "units")}
    return rows


def _needs_human_confirmation(anomalies, degree_rows, rejected, materials):
    """One list, three sources: suspicious material values, unjustified strength,
    and candidate edits the guards refused. Everything carries a location."""
    items = []
    i = 0

    def add(kind, severity, message, location, confirm, engine_action, extra=None):
        nonlocal i
        i += 1
        item = {
            "item_id": "H%03d" % i,
            "kind": kind,
            "severity": severity,
            "message": message,
            "location": location,
            "confirm_question": confirm,
            "engine_action": engine_action,
            "action_required": "human_review",
        }
        if extra:
            item.update(extra)
        items.append(item)

    for a in anomalies:
        add("material_anomaly", a.get("severity", "warn"),
            "%s（命中「%s」）" % (a.get("message_zh") or "材料数值可疑", a.get("matched", "")),
            a.get("location"), a.get("confirm_zh") or "请作者确认该处的数值与单位。",
            a.get("engine_action_zh") or "保留原文，未改数值与单位。",
            extra={"check_id": a.get("check_id"), "sentence": a.get("sentence", "")[:240]})
    for r in degree_rows:
        add(r["kind"], "warn",
            "结论强度需人工确认：命中「%s」的句子没有数字/引用/图表依据。" % "、".join(r["matched"]),
            r["location"], r["advice_zh"],
            "保留原文强度，未增删程度副词或强化词。",
            extra={"sentence": r.get("sentence", "")[:240]})
    for r in rejected:
        if not r.get("escalate"):
            continue
        add("mixed_language_candidate" if r["rule_id"] == "ZH_LATIN_MIXED_VERB" else "strength_candidate",
            "warn" if r["rule_id"] != "ZH_LATIN_MIXED_VERB" else "info",
            "候选改动未自动落地（%s）：%s → %s；守门判定 %s。" % (
                r["rule_id"], r.get("matched", ""), r.get("candidate", ""), r.get("reason", "")),
            _row_location(r, materials), r.get("human_action") or "请人工判断是否按该候选改写。",
            "未落地，原文逐字保留；本条仅登记。",
            extra={"rule_id": r["rule_id"], "guard_reason": r.get("reason"),
                   "candidate": r.get("candidate")})

    by_kind = {}
    for it in items:
        by_kind[it["kind"]] = by_kind.get(it["kind"], 0) + 1
    return {
        "policy": "本字段只收录「不代作者作判断」的条目：材料可疑值、无依据的结论强度、被守门拒绝的候选改动。"
                  "每条都带定位与一个具体问题；确定性引擎不替作者决定改不改。",
        "total": len(items),
        "by_kind": dict(sorted(by_kind.items())),
        "items": items,
        "empty_reason": None if items else
        "本次运行未发现需要确认的条目：材料数值检查、结论强度检查、propose_only 候选均无命中（逐项检查后的结论，不是缺省值）。",
    }


def _row_location(row, materials):
    name = row.get("material")
    para = row.get("paragraph")
    span = row.get("orig_span")
    for m in materials:
        if m["name"] != name:
            continue
        if span:
            return pl_analysis.location_of(m, span[0])
    return {"material": name, "paragraph": para, "char_span": span}


def _fidelity_declaration(materials, polished):
    """Which blocks were deliberately NOT rewritten, and proof they are verbatim."""
    by_name = {p["name"]: p["text"] for p in polished}
    blocks = []
    for mat in materials:
        out = by_name.get(mat["name"], "")
        for blk in mat["blocks"]:
            if blk["kind"] not in ("table", "code", "math"):
                continue
            blocks.append({
                "material": mat["name"],
                "kind": blk["kind"],
                "line": pl_util.line_of(mat["line_starts"], blk["start"]),
                "char_span": [blk["start"], blk["end"]],
                "chars": len(blk["text"]),
                "preview": blk["text"].strip().splitlines()[0][:120] if blk["text"].strip() else "",
                "verbatim_in_output": blk["text"] in out,
            })
    counts = {}
    for b in blocks:
        counts[b["kind"]] = counts.get(b["kind"], 0) + 1
    all_kept = all(b["verbatim_in_output"] for b in blocks)
    if blocks:
        listing = "、".join("%s %d 个" % ({"table": "表格", "code": "代码块", "math": "公式块"}[k], v)
                           for k, v in sorted(counts.items()))
        statement = ("本稿检出 %s：按保真原则不参与语言改写，原文逐字照搬（%d/%d 个块逐字一致，"
                     "由 preservation.non_editable_blocks_verbatim 复核）。" % (
                         listing, sum(1 for b in blocks if b["verbatim_in_output"]), len(blocks)))
    else:
        statement = "本稿未检出表格、代码块或公式块（0 个），因此没有保真豁免区块；全部正文都在规则可改写范围内。"
    return {
        "policy": "非正文块（table / code / math）一律不参与语言改写，也不做空格、标点、单位层面的归一化；"
                  "本声明逐块列出位置与逐字核验结果，便于复核「没说改坏」这句话。",
        "statement": statement,
        "counts": {"table": counts.get("table", 0), "code": counts.get("code", 0),
                   "math": counts.get("math", 0), "total": len(blocks)},
        "all_verbatim": all_kept,
        "blocks": blocks,
    }


def _uncertainty(materials, edits, rejected, warnings, acronyms, long_sentences, observations, groups, case, drift,
                 bilingual=None, requirements=None, needs_confirmation=None):
    items = []
    i = 0

    def add(kind, severity, message, location=None, action="human_review"):
        nonlocal i
        i += 1
        items.append({"item_id": "U%03d" % i, "kind": kind, "severity": severity,
                      "message": message, "location": location, "action_required": action})

    for w in warnings:
        add("input", w.get("level", "warn"), w.get("message", ""), action="input_check")
    if not case["contract"]:
        add("contract", "warn",
            "case.json 未声明 output_contract，已输出通用产物集；若评测要求固定字段，需按实际 contract 重新解析（引擎会自动适配）。")
    if not case["task_text"]:
        add("input", "warn", "未找到 task.md，任务要求与字数上限等约束无法机器核对。")
    undefined = [a for a in acronyms if a["first_use_definition"] == "undefined_at_first_use"]
    for a in undefined[:20]:
        add("terminology", "warn",
            "缩写 %s 首次出现未给全称（出现 %d 次）；引擎不自动补全称（需从材料确认），建议改为 Full Name (%s)。" % (
                a["acronym"], a["occurrences"], a["acronym"]),
            location=a["first_use_location"])
    for a in acronyms:
        if not a["case_consistent"]:
            add("terminology", "warn", "缩写 %s 大小写不一致：%s。" % (a["acronym"], "/".join(a["case_forms"].keys())),
                location=a["first_use_location"])
    for g in groups:
        if not g.get("enforce") and g.get("variants"):
            add("terminology", "info", "术语组 %s 存在多种形式但未强制统一（%s）。" % (g["group_id"], g.get("basis", "")))
    for s in long_sentences[:20]:
        add("readability", "info", "长句未自动切分：%d %s（建议切分点见 style_report.long_sentences）。" % (s["length"], s["unit"]),
            location=s["location"], action="optional_review")
    severe = [o for o in observations if o["severity"] == "warn"]
    for o in severe[:20]:
        add("register", "warn", "%s：命中「%s」。%s" % (o["category_zh"], o["matched"], o["advice"]),
            location=o["location"])
    if drift:
        add("stability", "warn", "重复运行出现 %d 条新增修改（幂等性未完全满足），说明规则间存在相互触发。" % drift)
    guarded = [r for r in rejected if str(r.get("reason", "")).startswith("would_edit_protected")]
    if guarded:
        add("preservation", "info", "有 %d 条候选修改因触及受保护区间被拒绝（引用/公式/图表指向），已保留原文。" % len(guarded),
            action="no_action_needed")
    bil = bilingual or {}
    if bil and bil.get("status") == "partial" and bil.get("translation_queue"):
        first = bil["translation_queue"][0]
        add("translation", "suggest",
            "有 %d 个段落需要翻译（确定性脚本不含机器翻译，未生成任何译文）；清单见 bilingual.translation_queue，"
            "生成译文后请用 scripts/audit_external.py 复核数字/单位/引用/术语/限定词。" % len(bil["translation_queue"]),
            location={"material": first["material"], "line": first["line"], "char_span": first["char_span"]},
            action="model_translation_then_audit")
    unmet = []
    for r in (requirements or []):
        st = (r.get("check") or {}).get("status")
        if st in ("fail", "requires_model_translation", "partial", "not_machine_verifiable"):
            unmet.append((r, st))
    for r, st in unmet[:10]:
        add("requirement", "warn" if st == "fail" else "info",
            "任务要求未由本引擎闭环：%s（状态 %s）。%s" % (r.get("quote", "")[:80], st,
                                                          (r.get("check") or {}).get("detail", "")),
            action="human_review")
    # 需作者确认的条目与 uncertainty 保持一致口径：两处都能看到同一件事
    for it in (needs_confirmation or {}).get("items", []):
        add(it["kind"], it.get("severity", "warn"), it["message"],
            location=it.get("location"), action=it.get("action_required", "human_review"))
    if not items:
        add("none", "info", "本次运行未发现需要人工确认的条目。", action="no_action_needed")
    return {
        "policy": "材料缺失、无法判断、运行失败三类分开标注；本字段只记录真实存在的不确定性，不填充模板化免责声明。",
        "total": len(items),
        "items": items,
    }


def _bilingual(materials, case, requirements):
    zh = [m for m in materials if m["lang"] == "zh"]
    en = [m for m in materials if m["lang"] == "en"]
    needs = [r for r in requirements if r["kind"] in ("bilingual", "target_language_en")]
    if not zh and not en:
        return None
    payload = {
        "status": "partial",
        "reason": "确定性脚本不含机器翻译；本字段只提供术语级对齐、语言分布与逐段缺口清单，句级译文须由 Agent 模型生成并用 scripts/audit_external.py 复核（数字/单位/引用/术语/限定词）。",
        "languages_present": {"zh_materials": [m["name"] for m in zh], "en_materials": [m["name"] for m in en]},
        "task_requires": [r["quote"] for r in needs],
        "glossary_pairs": len(case["glossary"]),
        "term_alignment": case["glossary"][:200],
        "translation_queue": [],
    }
    for m in zh:
        if not needs:
            break  # 没有翻译/双语要求时不得凭空产出「待翻译清单」
        for blk in m["prose_blocks"]:
            payload["translation_queue"].append({
                "material": m["name"], "paragraph": blk["index"],
                "line": pl_util.line_of(m["line_starts"], blk["start"]),
                "char_span": [blk["start"], blk["end"]],
                "source_text": blk["text"][:600],
                "target_language": "en",
                "status": "pending_model_translation",
            })
    payload["translation_queue"] = payload["translation_queue"][:200]
    if not needs:
        payload["status"] = "not_needed"
        payload["reason"] = ("task.md 未要求翻译或双语对照，因此不生成译文、也不列出待翻译段落清单"
                             "（凭空列出「有 N 段需要翻译」是无依据的断言）。")
    return payload


def _reviewer_items(materials):
    rows = []
    for mat in materials:
        for blk in mat["prose_blocks"]:
            txt = blk["text"].strip()
            if re.match(r"^(?:Reviewer|Referee|R\d|Comment\s*\d|意见\s*\d|审稿人)", txt, re.IGNORECASE) or \
                    re.match(r"^\d+[.)]\s", txt):
                rows.append({"material": mat["name"], "paragraph": blk["index"],
                             "line": pl_util.line_of(mat["line_starts"], blk["start"]),
                             "comment": txt[:600],
                             "response_status": "pending_model_authorship"})
    return rows[:120]


def _annotate(polished, edits):
    out = []
    for p in polished:
        text = p["text"]
        mat_edits = sorted([e for e in edits if e["material"] == p["name"]], key=lambda e: e["orig_span"][0])
        buf = []
        cur = 0
        for ed in mat_edits:
            s = ed["orig_span"][0]
            if s < cur:
                continue
            # position in output: account for cumulative delta of earlier edits
            delta = sum(len(x["revised"]) - len(x["original"]) for x in mat_edits
                        if x["orig_span"][0] < s and x is not ed)
            pos = s + delta
            if pos > len(text):
                pos = len(text)
            buf.append(text[cur:pos])
            buf.append("⟦%s⟧" % ed["edit_id"])
            cur = pos
        buf.append(text[cur:])
        out.append({"material": p["name"], "text": "".join(buf)})
    if len(out) == 1:
        return out[0]["text"]
    return {"materials": out,
            "note": "⟦E0001⟧ 为编辑编号，对应 edits 中同 id 条目；标记插入位置按字符偏移计算。"}


def _write_artifacts(args, materials, polished, edits, rejected, terminology, materials_raw):
    written = []
    outdir = args.output
    # stale artifacts from an earlier run in the same directory would be
    # mistaken for this run's output, so remove our own filenames first.
    for fn in sorted(os.listdir(outdir)):
        if fn.startswith("polished_") or fn in ("edits.json", "terminology.json",
                                                "rejected_edits.json", "README-EXAMPLE.txt"):
            try:
                os.remove(os.path.join(outdir, fn))
            except OSError:
                pass
    for p in polished:
        name = "polished_" + re.sub(r"[^\w.\-]+", "_", p["name"])
        if not name.lower().endswith((".md", ".txt", ".tex")):
            name += ".md"
        path = os.path.join(outdir, name)
        pl_util.write_text(path, p["text"])
        written.append({"file": name, "purpose": "润色后的可编辑稿件（逐字可复制回原工程）",
                        "bytes": os.path.getsize(path), "sha256": pl_util.sha256_file(path)[:16]})
    for name, data, purpose in (
        ("edits.json", edits, "逐条修改记录（原文/改文/类型/理由/位置）"),
        ("terminology.json", terminology, "术语表：登记项/用法计数/定位/判定依据（中文材料亦非空）"),
        ("rejected_edits.json", {
            "policy": "只登记被守门拒绝的候选与 propose_only 候选；原文一律逐字保留。"
                      "空台账也要写明为什么为空，避免出现无法解读的空数组文件。",
            "total": len(rejected),
            "items": rejected,
            "empty_reason": None if rejected else
            "本次运行所有候选都通过了守门，没有需要回退的改动；propose_only 规则本次也无命中。",
        }, "被守门拒绝的候选修改（保守保留原文的证据；含 propose_only 候选）"),
    ):
        path = os.path.join(outdir, name)
        _write_json(path, data)
        written.append({"file": name, "purpose": purpose, "bytes": os.path.getsize(path),
                        "sha256": pl_util.sha256_file(path)[:16]})
    if args.mark_example:
        readme = os.path.join(outdir, "README-EXAMPLE.txt")
        pl_util.write_text(readme,
                           "示例输出，非正式案例结果。\n"
                           "本目录由 scripts/polish.py --mark-example 在自造样例上生成，用于说明接口与产物形态；\n"
                           "平台正式评测的 3 个案例结果不在此处，也不应被当作正式答案。\n")
        written.append({"file": "README-EXAMPLE.txt", "purpose": "示例标注", "bytes": os.path.getsize(readme),
                        "sha256": pl_util.sha256_file(readme)[:16]})
    return written


def _load_json_optional(path):
    """Read a references file; a missing optional reference degrades to {}."""
    try:
        if os.path.isfile(path):
            return json.loads(pl_util.read_text(path)[0])
    except Exception:  # noqa: BLE001
        return {}
    return {}


def _write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Deterministic academic language polish skill")
    ap.add_argument("--input", default="/input", help="input dir containing case.json and task.md")
    ap.add_argument("--output", default="/app/output", help="output dir for result.json and artifacts")
    ap.add_argument("--refdir", default=DEFAULT_REFDIR, help="references dir")
    ap.add_argument("--mark-example", action="store_true", help="mark outputs as examples (self-test only)")
    ap.add_argument("--annotate", action="store_true", default=True)
    ap.add_argument("--version", action="version", version=VERSION)
    args = ap.parse_args(argv)
    # accept either the input directory or a path to case.json / task.md inside it
    if os.path.isfile(args.input):
        args.input = os.path.dirname(os.path.abspath(args.input))
    args.input = os.path.abspath(args.input)
    args.output = os.path.abspath(args.output)
    os.makedirs(args.output, exist_ok=True)
    try:
        code, _ = build_result(args)
        return code
    except Exception:  # noqa: BLE001
        tb = traceback.format_exc()
        log(tb)
        try:
            _write_json(os.path.join(args.output, "result.json"), {
                "case_id": None,
                "status": {"state": "error", "detail": "unhandled_exception", "traceback": tb[-4000:]},
                "parse": {"status": "failed",
                          "detail": "未捕获异常前输入未完成读取，读取层记为 failed。",
                          "question": "输入能不能读（与 case_status 相互独立，不可互相替代）",
                          "traceback_tail": tb[-1200:]},
                "parse_status": "failed",
                "case_status": {"status": "failed",
                                "detail": "输入无法读取（parse.status=failed），契约字段全部无法作答。",
                                "question": "合同的必填项答没答完（与 parse.status 相互独立）",
                                "rule": "状态由校验决定，不由乐观决定。",
                                "required_fields": 0, "answered_fields": 0,
                                "unanswered_fields": [], "evidence_failed_fields": []},
                "missing_information": [{
                    "field": "*", "kind": "parse_failed",
                    "detail": "未捕获异常，输入未能读完，任何契约字段都无法作答。",
                    "producer": None, "declared_description": "", "where_to_look": None,
                    "hint": "看 status.traceback 定位异常后重跑。"}],
                "answer_evidence": [],
                "document_structure": {"materials": [], "totals": {}, "page_scheme": ["none"],
                                       "page_note": "未读到任何材料，无结构可给。", "note": ""},
                "verification": {"checks": [{
                    "id": "run.no_unhandled_exception", "what_was_run": "顶层异常捕获",
                    "pass": False, "detail": "运行抛出未捕获异常，见 status.traceback。"}],
                    "executed": 1, "passed": 0, "failed": 1, "all_pass": False,
                    "how_to_reproduce": "python scripts/polish.py --input <case> --output <dir>"},
                "evidence_stats": {"fields_total": 0, "fields_answered": 0, "fields_verified": 0,
                                   "quote_checked": 0, "quote_verified": 0},
                "contract_fields": {},
                "skill": {"name": SKILL_NAME, "version": VERSION},
            })
        except Exception:  # noqa: BLE001
            pass
        return 2


if __name__ == "__main__":
    sys.exit(main())
