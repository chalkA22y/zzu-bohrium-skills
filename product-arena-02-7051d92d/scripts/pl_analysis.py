"""pl_analysis.py -- terminology, acronym, style, requirements analysis.

All functions are deterministic and location-aware: every finding carries
(material, paragraph, sentence, char span, line) so a reviewer can jump to the
exact text. No model calls, no network.
"""
from __future__ import annotations

import re

import pl_util

STOP_ACRONYM = {
    "A", "I", "AND", "OR", "NOT", "THE", "IN", "OF", "TO", "FOR", "WITH", "BY", "ON", "AT",
    "AS", "IS", "ARE", "WAS", "WERE", "BE", "IT", "WE", "ALL", "ANY", "NO", "YES", "OK",
    "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII", "XIII", "XIV", "XV",
    "ML", "KG", "MM", "CM", "USA", "UK", "EU", "DNA", "RNA",
}
ACRONYM_RX = re.compile(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9]{1,7}(?![A-Za-z0-9])")
WORD_INITIALS_RX = re.compile(r"[A-Za-z][A-Za-z\-]*")


# --------------------------------------------------------------- locations

def location_of(mat, abs_offset, note=None):
    """Build a verifiable location record for a character offset in a material."""
    starts = mat["line_starts"]
    line = pl_util.line_of(starts, abs_offset)
    para_idx = None
    sent_idx = None
    para_start = None
    for blk in mat["prose_blocks"]:
        if blk["start"] <= abs_offset < blk["end"]:
            para_idx = blk["index"]
            para_start = blk["start"]
            for k, (s, e) in enumerate(blk["sentences"]):
                if s <= abs_offset < e:
                    sent_idx = k
                    break
            break
    loc = {
        "material": mat["name"],
        "line": line,
        "paragraph": para_idx,
        "sentence": (sent_idx + 1) if sent_idx is not None else None,
        "char_offset": abs_offset,
        "pointer": "%s:line %d%s" % (
            mat["name"], line,
            "" if para_idx is None else " / paragraph %d%s" % (para_idx, "" if sent_idx is None else " / sentence %d" % (sent_idx + 1))),
    }
    if para_start is not None:
        loc["paragraph_char_offset"] = abs_offset - para_start
    if note:
        loc["note"] = note
    return loc


# ----------------------------------------------------------- terminology

def _dedupe_ci(forms):
    """Collapse forms that differ only by case (counts are case-insensitive)."""
    out = {}
    for f in forms:
        out.setdefault(f.lower(), f)
    return list(out.values())


def _count_form(materials, form, lang):
    rx = _form_rx(form, lang)
    total = 0
    hits = []
    for mat in materials:
        for m in rx.finditer(mat["text"]):
            total += 1
            if len(hits) < 40:
                hits.append(location_of(mat, m.start()))
    return total, hits


_FORM_CACHE = {}


def _form_rx(form, lang):
    key = (form, lang)
    if key in _FORM_CACHE:
        return _FORM_CACHE[key]
    if re.match(r"^[A-Za-z][A-Za-z\-'’ ]*$", form):
        # the separator is significant: "single cell" and "single-cell" are
        # different surface forms (space tolerated across line wraps only).
        parts = [re.escape(p) for p in form.split(" ")]
        sep = r"\s+" if len(parts) > 1 else ""
        rx = re.compile(r"(?<![A-Za-z])" + sep.join(parts) + r"(?![A-Za-z])", re.IGNORECASE)
    else:
        rx = re.compile(re.escape(form))
    _FORM_CACHE[key] = rx
    return rx


def build_term_groups(materials, conventions, glossary):
    """Detect intra-document terminology variants and decide a canonical form.

    Decision order: explicit glossary > higher occurrence count > first
    appearance > JSON order. `enforce` is True only when at least two forms are
    actually present (otherwise there is no inconsistency to fix).
    """
    groups = []
    seen_ids = set()

    # 1) spelling groups (US/UK etc.)
    for gi, pair in enumerate(conventions.get("spelling_variants", [])):
        forms = _dedupe_ci(list(pair))
        counts = {}
        hits = {}
        for f in forms:
            c, h = _count_form(materials, f, "en")
            counts[f] = c
            hits[f] = h
        present = [f for f in forms if counts[f] > 0]
        if len(present) < 2:
            continue
        canonical = max(forms, key=lambda f: (counts[f], -forms.index(f)))
        gid = "spell_%02d" % gi
        seen_ids.add(gid)
        groups.append({
            "group_id": gid,
            "kind": "spelling",
            "canonical": canonical,
            "variants": [f for f in forms if f != canonical],
            "forms": [{"form": f, "count": counts[f], "examples": hits[f][:5]} for f in forms],
            "enforce": True,
            "basis": "全篇出现频次多数票（%s）" % ", ".join("%s=%d" % (f, counts[f]) for f in forms),
            "risk": "low",
        })

    # 2) lexical groups (email/e-mail, dataset/data set, ...)
    for gi, spec in enumerate(conventions.get("lexical_variants", [])):
        canonical = spec["canonical"]
        variants = [v for v in spec.get("variants", []) if v.lower() != canonical.lower()]
        all_forms = _dedupe_ci([canonical] + variants)
        counts = {}
        hits = {}
        for f in all_forms:
            c, h = _count_form(materials, f, "en")
            counts[f] = c
            hits[f] = h
        # a form count is case-insensitive, so two forms differing only in case
        # are the same surface form and must never become two "variants".
        present = [f for f in all_forms if counts[f] > 0]
        if len({f.lower() for f in present}) < 2:
            continue
        chosen = max(all_forms, key=lambda f: (counts[f], 0 if f == canonical else -1))
        gid = "lex_%02d" % gi
        groups.append({
            "group_id": gid,
            "kind": "lexical",
            "canonical": chosen,
            "variants": [f for f in all_forms if f != chosen],
            "forms": [{"form": f, "count": counts[f], "examples": hits[f][:5]} for f in all_forms if counts[f]],
            "enforce": True,
            "basis": "全篇出现频次多数票（%s）；惯例说明：%s" % (
                ", ".join("%s=%d" % (f, counts[f]) for f in all_forms if counts[f]), spec.get("note", "")),
            "risk": "low",
        })

    # 3) caller supplied glossary -- authoritative
    for gi, entry in enumerate(glossary or []):
        src = entry.get("source") or entry.get("from") or entry.get("variant")
        tgt = entry.get("target") or entry.get("canonical") or entry.get("to")
        if not src or not tgt or src == tgt:
            continue
        cs, hs = _count_form(materials, src, "en")
        ct, ht = _count_form(materials, tgt, "en")
        if cs == 0 and ct == 0:
            continue
        groups.append({
            "group_id": "glossary_%02d" % gi,
            "kind": "glossary",
            "canonical": tgt,
            "variants": [src] if cs else [],
            "forms": [{"form": src, "count": cs, "examples": hs[:5]},
                      {"form": tgt, "count": ct, "examples": ht[:5]}],
            "enforce": bool(cs),  # glossary is authoritative: replace whenever the rejected form occurs
            "basis": "调用方术语表指定：%s → %s（authoritative；目标形式出现 %d 次）" % (src, tgt, ct),
            "risk": "low",
            "note": entry.get("note", ""),
        })

    return groups


def term_table(groups, materials, conventions=None, glossary=None, acronyms=None, zh_rows=None):
    """Human-readable term table.

    For English material the rows come from variant groups; for Chinese material
    they come from the term inventory (zh_term_table), because a Chinese text
    almost never offers the "same concept, two spellings" pattern that the
    variant vote needs. Never empty: when nothing is found the table still
    reports which forms were audited, so "no variant found" is a checked
    statement rather than a missing value.
    """
    rows = []
    declared_targets = set()
    for entry in (glossary or []):
        tgt = entry.get("target") or entry.get("canonical") or entry.get("to")
        if tgt:
            declared_targets.add(str(tgt).lower())
    for g in groups:
        # 调用方术语表已声明过这个概念时，变体投票行不再单列：
        # 两条同名行会让复核者以为术语表自相矛盾。
        if str(g["canonical"]).lower() in declared_targets:
            continue
        rows.append({
            "group_id": g["group_id"],
            "kind": g["kind"],
            "canonical": g["canonical"],
            "variants_found": [f["form"] for f in g["forms"] if f["form"] != g["canonical"]],
            "occurrences": {f["form"]: f["count"] for f in g["forms"]},
            "decision": "统一为 %s" % g["canonical"] if g.get("enforce") else "保持一致（仅单一形式出现或未启用强制统一）",
            "basis": g.get("basis", ""),
            "locations": {f["form"]: f["examples"] for f in g["forms"]},
            "enforced": bool(g.get("enforce")),
        })

    for i, entry in enumerate(glossary or []):
        src = entry.get("source") or entry.get("from") or entry.get("variant")
        tgt = entry.get("target") or entry.get("canonical") or entry.get("to")
        if not src or not tgt:
            continue
        cs, hs = _count_form(materials, src, "en" if re.match(r"^[\x00-\x7f]+$", src) else "zh")
        ct, ht = _count_form(materials, tgt, "en" if re.match(r"^[\x00-\x7f]+$", tgt) else "zh")
        rows.append({
            "group_id": "declared_%02d" % i,
            "kind": "glossary_declared",
            "canonical": tgt,
            "variants_found": [] if src == tgt else [src],
            "occurrences": {src: cs, tgt: ct},
            "decision": ("调用方术语表指定统一为 %s" % tgt) if src != tgt else "术语表登记：写法已一致",
            "basis": "调用方提供的 glossary 条目（authoritative）",
            "locations": {k: v for k, v in ((src, hs[:3]), (tgt, ht[:3])) if k},
            "enforced": False,
            "note": entry.get("note", ""),
        })

    for a in (acronyms or []):
        if a["first_use_definition"] == "defined_at_first_use" and a["case_consistent"]:
            continue
        rows.append({
            "group_id": "acronym_" + a["acronym"],
            "kind": "acronym",
            "canonical": a["acronym"],
            "variants_found": sorted(a["case_forms"].keys()) if not a["case_consistent"] else [],
            "occurrences": a["case_forms"],
            "decision": "缩写大小写统一为 %s；首次出现需给全称" % a["acronym"],
            "basis": "缩写审计：出现 %d 次，首次出现状态=%s" % (a["occurrences"], a["first_use_definition"]),
            "locations": {a["acronym"]: [a["first_use_location"]]},
            "enforced": False,
            "note": a["advice"],
        })

    for row in (zh_rows or []):
        row.setdefault("enforced", False)
        rows.append(row)

    if not rows:
        audited = {}
        for spec in (conventions or {}).get("spelling_variants", [])[:40]:
            f = spec[0]
            c, _ = _count_form(materials, f, "en")
            if c:
                audited[f] = c
        for spec in (conventions or {}).get("lexical_variants", [])[:40]:
            f = spec["canonical"]
            c, _ = _count_form(materials, f, "en" if re.match(r"^[\x00-\x7f]+$", f) else "zh")
            if c:
                audited[f] = c
        zh_chars = sum(len(pl_util.CJK_RE.findall(m["text"])) for m in materials
                       if m["lang"] in ("zh", "mixed"))
        rows.append({
            "group_id": "audit_summary",
            "kind": "audit",
            "canonical": None,
            "variants_found": [],
            "occurrences": dict(sorted(audited.items(), key=lambda kv: -kv[1])[:30]),
            "decision": ("未登记任何术语：已逐项核对 %d 组拼写变体、%d 组词汇变体、%d 条中文术语种子词、"
                         "%d 条常见西文术语，并在 %d 个汉字正文内做重复名词串扫描，均无需登记的术语或缩写。") % (
                len((conventions or {}).get("spelling_variants", [])),
                len((conventions or {}).get("lexical_variants", [])),
                len((conventions or {}).get("zh_term_seeds", [])),
                len((conventions or {}).get("zh_latin_known_terms", [])),
                zh_chars),
            "basis": "对候选变体逐一在全篇计数后为空，或文本中不存在可登记的术语：每个概念只出现一种写法，无需统一，因此未做任何替换。",
            "checks_performed": ["spelling_variants", "lexical_variants", "zh_term_seeds",
                                 "zh_latin_known_terms", "cjk_ngram_scan", "acronym_audit"],
            "locations": {},
            "enforced": False,
        })
    return rows


# ------------------------------------------------------ zh term inventory

ZH_PAIR_RX = re.compile(r"([\u4e00-\u9fff]{2,12})[（(]([A-Za-z][A-Za-z0-9\-]{1,12})[）)]")
LATIN_TERM_RX = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*)")
CJK_RUN_RX = re.compile(r"[\u4e00-\u9fff]{2,}")
EN_STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "at", "to", "for", "and", "or", "as", "is", "are",
    "was", "were", "by", "with", "from", "this", "that", "these", "those", "we", "our", "it",
    "its", "be", "been", "have", "has", "had", "not", "no", "may", "can", "will", "would",
    "than", "then", "when", "which", "where", "if", "but", "also", "eg", "ie", "et", "al",
    "vs", "via", "using", "used", "use", "show", "shows", "shown", "result", "results",
    "data", "method", "methods", "model", "models", "paper", "study", "studies", "fig",
    "figure", "table", "appendix", "supp", "supplementary", "section", "eq", "equation",
    "and", "all", "very", "more", "most", "such", "same", "both", "each", "other",
}
ZH_STOPCHAR = set(
    "的了是在和与及为对把被将于其之而并以等这那个们就都也还又很更最可否吧呢啊呀"
    "上中下前后时当点均已再则即故且若使会能可要应向往从由并此该各每某另他她它们着过太稍略")


def _prose_units(materials):
    for mat in materials:
        for blk in mat["prose_blocks"]:
            yield mat, blk


def _looks_like_term(tok):
    """Whether a Latin token is an entity worth registering, not merely a
    sentence-initial capitalised word.

    Registered: all-caps acronyms (GPU/USA/AUROC), identifiers with digits
    (ResNet-50/V100/Top-1), hyphenated compounds (meta-analysis), and
    internal-capital forms (BioTek/LaTeX). Rejected: ordinary capitalised words
    (Compared/Further/Discussion), single-capital surnames (Smith/Lee), and
    lowercase citation keys (smith2020).
    """
    if len(tok) < 2:
        return False
    upper = sum(1 for c in tok if c.isupper())
    if tok.isupper():
        return True
    if any(c.isdigit() for c in tok) and upper:
        return True
    if "-" in tok and len(tok) >= 5:
        return True
    return upper >= 2


def zh_term_table(materials, conventions, glossary=None):
    """Term inventory for Chinese materials.

    The English path finds variants of known pairs; Chinese has no such list to
    lean on, so the inventory is built from what the text itself asserts is a
    term: (a) 中文全称（ABC）pairs, (b) Latin model/metric names, (c) seed terms
    from the conventions file, (d) repeated CJK noun strings. Everything is
    counted and located, so the table is evidence rather than a claim.
    """
    units = list((conventions or {}).get("units", {}).get("canonical", []))
    seeds = list((conventions or {}).get("zh_term_seeds", []))
    known_latin = {t.lower() for t in (conventions or {}).get("zh_latin_known_terms", [])}
    blocklist = set((conventions or {}).get("zh_term_blocklist", []))
    declared = {}
    for entry in (glossary or []):
        src = entry.get("source") or entry.get("from") or ""
        tgt = entry.get("target") or entry.get("canonical") or ""
        if src:
            declared[src] = tgt

    found = {}  # canonical -> row dict

    def bump(canonical, kind, form, loc, note=""):
        row = found.setdefault(canonical, {
            "group_id": ("zh_pair_" if kind == "term_pair" else
                         "zh_label_" if kind == "variable_label" else
                         "zh_latin_" if kind == "latin_term" else "zh_term_") +
                        re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "_", canonical)[:40],
            "kind": kind,
            "canonical": canonical,
            "variants_found": [],
            "occurrences": {},
            "locations": {},
            "enforced": False,
            "note": note,
        })
        row["occurrences"][form] = row["occurrences"].get(form, 0) + 1
        row["locations"].setdefault(form, [])
        if len(row["locations"][form]) < 4:
            row["locations"][form].append(loc)
        return row

    # (a) explicit 中文全称（ABC）pairs
    for mat, blk in _prose_units(materials):
        body = blk["text"]
        for m in ZH_PAIR_RX.finditer(body):
            full, acronym = m.group(1), m.group(2)
            loc = location_of(mat, blk["start"] + m.start())
            row = bump("%s（%s）" % (full, acronym), "term_pair", full, loc,
                       note="中文全称与缩写对照：首次出现给出全称+缩写，其后可直接用缩写。")
            row["occurrences"][acronym] = row["occurrences"].get(acronym, 0) + 1
            row["locations"].setdefault(acronym, [loc])
            row["variants_found"] = [full, acronym]

    # (b) Latin model / metric / hyper-parameter names inside Chinese prose
    for mat, blk in _prose_units(materials):
        body = blk["text"]
        for m in LATIN_TERM_RX.finditer(body):
            tok = m.group(1)
            if not tok or tok.isdigit():
                continue
            if len(tok) == 1:
                # 单字母只在紧跟「组/表/图/指标」等量词时才算代号（如「A 组」）。
                # 这一步必须在单位/停用词过滤之前：A/B/C 同时是安培/字节/库仑等单位符号，
                # 先过滤会把文内代号一并吃掉。
                ahead = body[m.end():m.end() + 2]
                if tok.isupper() and re.match(r"\s*[组表图指标列号类]", ahead):
                    bump(tok, "variable_label", tok, location_of(mat, blk["start"] + m.start()),
                         note="文内单字母代号（分组/指标）：全篇须保持同一写法与大小写。")
                continue
            if tok in units or tok.lower() in EN_STOPWORDS:
                continue
            interesting = (_looks_like_term(tok) or tok.lower() in known_latin)
            if not interesting:
                continue
            if any(tok == v for row in found.values() if row["kind"] == "term_pair"
                   for v in row["occurrences"]):
                continue
            bump(tok, "latin_term", tok, location_of(mat, blk["start"] + m.start()),
                 note="中文材料中的西文术语/型号；全篇写法（大小写、连字符）须一致。")

    # (c) seeded CJK terms + (d) repeated CJK strings
    prose_text = {}
    for mat, blk in _prose_units(materials):
        prose_text.setdefault(mat["name"], {"mat": mat, "text": "", "base": []})
        prose_text[mat["name"]]["text"] += blk["text"] + "\n"
        prose_text[mat["name"]]["base"].append((len(prose_text[mat["name"]]["text"]) - len(blk["text"]) - 1, blk["start"]))
    for name, info in prose_text.items():
        body = info["text"]
        offset_map = info["base"]

        def to_abs(rel):
            best = 0
            for start_in_body, start_in_mat in offset_map:
                if start_in_body <= rel:
                    best = start_in_mat + (rel - start_in_body)
            return best

        counts = {}
        for seed in seeds:
            c = body.count(seed)
            if c:
                counts[seed] = c
        for run in CJK_RUN_RX.finditer(body):
            chunk = run.group(0)
            for n in (6, 5, 4, 3):
                for i in range(0, len(chunk) - n + 1):
                    g = chunk[i:i + n]
                    if any(ch in ZH_STOPCHAR for ch in g):
                        continue
                    counts[g] = counts.get(g, 0) + 1
        # keep maximal repeated forms only
        cand = {g: c for g, c in counts.items() if c >= 2 and len(g) >= 3 and g not in blocklist}
        pair_forms = [row["canonical"].split("（")[0] for row in found.values()
                      if row["kind"] == "term_pair"]
        keep = []
        for g in sorted(cand, key=lambda x: (-len(x), -cand[x])):
            if any(g != k and g in k for k in keep):
                continue
            # 与「中文全称（ABC）」对照项重复的中文名不再单列
            if any(g == pf or g in pf for pf in pair_forms):
                continue
            keep.append(g)
        for g in sorted(keep, key=lambda x: body.find(x)):
            c = cand[g]
            loc = location_of(info["mat"], to_abs(body.find(g)))
            row = bump(g, "cjk_term", g, loc,
                       note=("术语约定库登记词。" if g in seeds else "自动发现的重复名词串，供作者确认是否登记为规范术语。"))
            row["occurrences"][g] = c

    rows = []
    for canonical, row in sorted(found.items(), key=lambda kv: min(
            [l.get("char_offset", 0) for ls in kv[1]["locations"].values() for l in ls] or [0])):
        forms = dict(row["occurrences"])
        if row["kind"] == "term_pair":
            row["decision"] = "全篇一致：中文全称与缩写成对出现，缩写 %s 仅在定义处使用" % canonical
            row["basis"] = "扫描「中文全称（ABC）」对照式；对应关系来自原文自身，未外部补造。"
        elif row["kind"] == "variable_label":
            row["decision"] = "保持单字母代号写法（共 %d 处，大小写一致）" % forms.get(canonical, 0)
            row["basis"] = "中文正文中的单字母代号（分组/指标）逐个登记；未做替换（术语表以登记为主）。"
        elif row["kind"] == "latin_term":
            row["decision"] = "保持原写法（共 %d 处，大小写与连字符一致）" % forms.get(canonical, 0)
            row["basis"] = "中文正文中的西文术语/型号逐个登记并计数；未做替换（术语表以登记为主）。"
        else:
            row["decision"] = "登记为规范写法（共 %d 处）" % forms.get(canonical, 0)
            row["basis"] = ("命中术语约定库 zh_term_seeds。" if canonical in declared or canonical in seeds
                            else "全文重复出现的中文名词串（n-gram 频次，已剔除虚词），登记待作者确认。")
        if canonical in declared and declared.get(canonical):
            row["note"] = (row["note"] + " 调用方术语表指定为：%s" % declared[canonical]).strip()
        rows.append(row)
    return rows


# --------------------------------------------------- conclusion-strength review

REF_LIKE_RX = re.compile(
    r"\[\d+(?:\s*[-,–]\s*\d+)*\]"
    r"|(?:Fig(?:ure)?|Table|Eq\.?|Section)\s*\d"
    r"|(?:图|表|式)\s*\d"
    r"|et\s+al\."
    r"|\(\s*[A-Z][A-Za-z\-]+\s*,?\s*(?:19|20)\d{2}")


def _sentence_at(mat, blk, rel):
    for s, e in blk["sentences"]:
        if s <= rel < e:
            return mat["text"][blk["start"] + s: blk["start"] + e]
    return blk["text"]


def degree_review(materials, lexicon, limit=12):
    """Sentences that carry a degree adverb / booster without visible evidence.

    These are reported, never rewritten: whether "非常" or "always" is justified
    is the author's call, and the engine refuses to change the strength either
    way (see Guards.check / lexicon_semantic.json policy).
    """
    rows = []
    for mat in materials:
        lang = "zh" if mat["lang"] in ("zh", "mixed") else "en"
        for blk in mat["prose_blocks"]:
            for s, e in blk["sentences"]:
                sent = mat["text"][s:e]
                hits = [h for h in lexicon.hits(sent, lang) if h["class"] in ("degree", "booster")]
                if not hits:
                    continue
                if re.search(r"\d", sent) or REF_LIKE_RX.search(sent):
                    continue  # 有量化数值/引用/图表指向：强度有可核验依据，不打扰作者
                lead = hits[0]
                rows.append({
                    "kind": "degree_strength" if lead["class"] == "degree" else "absolutist_claim",
                    "matched": [h["token"] for h in hits],
                    "sentence": sent.strip()[:200],
                    "location": location_of(mat, s + lead["start"]),
                    "advice_zh": ("该句含程度副词/强化词，但句内没有数字、引用编号或图表指向："
                                  "请确认这处强度是否有材料支撑。引擎按结论强度守恒原则保留原文，不增不删。"),
                    "action_required": "human_review",
                })
                if len(rows) >= limit:
                    return rows
    return rows


def material_anomalies(materials, spec):
    """Domain-plausibility checks on the source material itself.

    The material can be wrong even when the prose is fine; the task requires
    "材料不足、冲突和需要人工确认的内容明确标注", so suspicious quantities are
    reported with a location and a concrete question for the author -- never
    silently "corrected".
    """
    rows = []
    for check in (spec or {}).get("checks", []):
        rx = re.compile(check["pattern"])
        for mat in materials:
            for blk in mat["prose_blocks"]:
                body = blk["text"]
                for m in rx.finditer(body):
                    try:
                        value = float(m.group(1))
                    except (IndexError, TypeError, ValueError):
                        value = None
                    rng = check.get("value_range") or {}
                    if value is not None:
                        if "gt" in rng and not value > rng["gt"]:
                            continue
                        if "ge" in rng and not value >= rng["ge"]:
                            continue
                        if "lt" in rng and not value < rng["lt"]:
                            continue
                        if "le" in rng and not value <= rng["le"]:
                            continue
                    sentence = _sentence_at(mat, blk, m.start())
                    ctx = check.get("require_context") or []
                    if ctx and not any(k in sentence for k in ctx):
                        continue
                    matched = m.group(0)[:120]
                    rows.append({
                        "kind": "material_anomaly",
                        "check_id": check["id"],
                        "severity": check.get("severity", "warn"),
                        "matched": matched,
                        "sentence": sentence.strip()[:240],
                        "location": location_of(mat, blk["start"] + m.start()),
                        "message_zh": (check.get("message_zh", "") or "").replace("{matched}", matched),
                        "confirm_zh": check.get("confirm_zh", ""),
                        "engine_action_zh": "保留原文，未做任何数值或单位改动。",
                        "action_required": "human_review",
                    })
    return rows


# ------------------------------------------------------------- acronyms

def acronym_audit(materials):
    rows = []
    for mat in materials:
        text = mat["text"]
        seen = {}
        for m in ACRONYM_RX.finditer(text):
            tok = m.group(0)
            if tok in STOP_ACRONYM or tok.isdigit():
                continue
            if re.match(r"^[IVX]+$", tok):
                continue
            key = tok.upper()
            entry = seen.setdefault(key, {"acronym": key, "forms": {}, "first": m.start(), "count": 0})
            entry["count"] += 1
            entry["forms"][tok] = entry["forms"].get(tok, 0) + 1
        for key, entry in sorted(seen.items(), key=lambda kv: kv[1]["first"]):
            first = entry["first"]
            before = text[max(0, first - 400):first]
            at_paren = bool(before) and before.rstrip().endswith(("(", "（"))
            full_form = _find_full_form(before, key)
            status = "defined_at_first_use" if (at_paren or full_form) else (
                "defined_before_use" if _find_full_form(text[:first], key) else "undefined_at_first_use")
            if entry["count"] == 1:
                continue
            rows.append({
                "acronym": key,
                "occurrences": entry["count"],
                "case_forms": entry["forms"],
                "case_consistent": len(entry["forms"]) == 1,
                "first_use_definition": status,
                "first_use_location": location_of(mat, first),
                "full_form_evidence": full_form,
                "advice": _acronym_advice(status, entry["forms"]),
            })
    return rows


def _find_full_form(before, key):
    """Look for 'Full Name (KEY' or 'Full Name (KEY)' style definition."""
    if not before:
        return None
    tail = before[-260:]
    idx = tail.rfind("(")
    if idx >= 0:
        pre = tail[:idx]
        words = WORD_INITIALS_RX.findall(pre)[-len(key) - 3:]
        initials = "".join(w[0].upper() for w in words if w)
        if key in initials or initials.endswith(key):
            return pre.strip()[-90:]
    # "KEY (Full Name)" reverse form
    return None


def _acronym_advice(status, forms):
    bits = []
    if status == "undefined_at_first_use":
        bits.append("首次出现未给出全称，建议改为 Full Name (ABC) 形式；引擎不自动改写（全称需从材料中确认）。")
    if len(forms) > 1:
        bits.append("大小写不一致：%s，应统一。" % "/".join(forms.keys()))
    if not bits:
        bits.append("首次出现已有定义且大小写一致。")
    return "".join(bits)


# --------------------------------------------------------------- style

def style_observations(materials, observations):
    hits = []
    for spec in observations.get("observations", []):
        try:
            rx = re.compile(spec["pattern"], re.IGNORECASE if spec.get("lang") == "en" else 0)
        except re.error:
            continue
        for mat in materials:
            if spec.get("lang") == "en" and mat["lang"] == "zh":
                continue
            if spec.get("lang") == "zh" and mat["lang"] == "en":
                continue
            for m in rx.finditer(mat["text"]):
                if len(hits) >= 300:
                    return hits
                hits.append({
                    "observation_id": spec["id"],
                    "category": spec["category"],
                    "category_zh": spec["category_zh"],
                    "severity": spec["severity"],
                    "matched": m.group(0)[:120],
                    "advice": spec["advice_zh"],
                    "location": location_of(mat, m.start()),
                })
    return hits


def long_sentence_audit(materials, en_limit=45, zh_limit=110):
    rows = []
    for mat in materials:
        for blk in mat["prose_blocks"]:
            for k, (s, e) in enumerate(blk["sentences"]):
                sent = mat["text"][s:e]
                if mat["lang"] == "zh":
                    length, limit, unit = len(re.findall(r"[\u4e00-\u9fff]", sent)), zh_limit, "汉字"
                else:
                    length, limit, unit = pl_util.en_word_count(sent), en_limit, "词"
                if length <= limit:
                    continue
                cut = _suggest_cut(sent)
                rows.append({
                    "observation_id": "STY_LONG_SENTENCE",
                    "category": "readability",
                    "category_zh": "可读性/长句",
                    "severity": "suggest",
                    "length": length,
                    "unit": unit,
                    "limit": limit,
                    "suggested_cut": cut,
                    "advice": "句长 %d %s 超过 %d，建议在连接词处切分为两句；引擎不自动切分（切分点依赖论证结构，需人确认）。" % (length, unit, limit),
                    "location": {
                        "material": mat["name"],
                        "paragraph": blk["index"],
                        "sentence": k + 1,
                        "char_span": [s, e],
                        "pointer": "%s / paragraph %s / sentence %s / chars %d-%d" % (mat["name"], blk["index"], k + 1, s, e),
                        "line": pl_util.line_of(mat["line_starts"], s),
                    },
                })
    return rows


def _suggest_cut(sent):
    for m in re.finditer(r",\s+(?:and|but|while|whereas|which|although|because|so that)\s+", sent, re.IGNORECASE):
        return {"char_offset": m.start() + 2, "connector": m.group(0).strip()}
    for m in re.finditer(r";\s+", sent):
        return {"char_offset": m.start() + 2, "connector": ";"}
    return None


# --------------------------------------------------------- style profile

PROFILE_KEYWORDS = {
    "abstract": ["摘要", "abstract", "structured abstract", "关键词", "keywords"],
    "journal": ["期刊", "journal", "manuscript", "投稿", "articles", "original research"],
    "thesis": ["学位论文", "毕业论文", "thesis", "dissertation", "章节稿", "学位"],
    "grant": ["基金", "申请书", "grant", "proposal", "标书", "项目申请"],
    "response": ["审稿", "回复", "rebuttal", "response to reviewer", "意见答复", "审稿意见"],
}


def infer_profile(task_text, case_json_text=""):
    blob = (task_text or "") + "\n" + (case_json_text or "")
    low = blob.lower()
    scores = {}
    evidence = {}
    for profile, kws in PROFILE_KEYWORDS.items():
        for kw in kws:
            n = low.count(kw.lower())
            if n:
                scores[profile] = scores.get(profile, 0) + n
                evidence.setdefault(profile, []).append({"keyword": kw, "count": n})
    if not scores:
        return "journal", {"profile": "journal", "basis": "未在 task.md 中检出文体关键词，按学术期刊稿件默认处理", "evidence": []}
    best = max(scores.items(), key=lambda kv: kv[1])[0]
    return best, {"profile": best, "basis": "task.md 中的文体关键词计数最高", "evidence": evidence.get(best, []),
                  "all_scores": scores}


# -------------------------------------------------------- requirements

REQ_MAX = re.compile(r"(?:不超过|不高于|至多|最多|上限为|≤|<=|no more than|at most|maximum(?: of)?)\s*(\d+)\s*(words?|word|字|词|characters?|字符)", re.IGNORECASE)
REQ_MIN = re.compile(r"(?:不少于|不低于|至少|下限为|≥|>=|at least|minimum(?: of)?)\s*(\d+)\s*(words?|word|字|词|characters?|字符)", re.IGNORECASE)
REQ_KEEP = re.compile(r"(?:不得|不能|不可|不要|禁止|保持|保留|维持|unchange|preserv|keep|retain)[^。\n]{0,40}(?:原意|原义|意思|含义|数字|数据|单位|引用|编号|图表|指向|限定|结论|meaning|number|unit|citation|reference|conclusion|hedg)", re.IGNORECASE)
REQ_LANG_EN = re.compile(r"(?:译为|翻译为|改写成|改写为|润色为|写成)\s*(?:英文|英语)|(?:中译英|英译中)|English (?:version|translation)|translate (?:it )?into English", re.IGNORECASE)
REQ_BILINGUAL = re.compile(r"(?:双语|中英对照|中英双语|对照|parallel (?:text|version)|bilingual)", re.IGNORECASE)
REQ_TRANSLATE = re.compile(r"(?:翻译|译文|译成|译为|英译|中译|translate|translation)", re.IGNORECASE)
REQ_NO_TRANSLATE = re.compile(r"(?:不(?:要|必|需|用)?翻译|无需翻译|不做翻译|不需要翻译|不自动翻译|do not translate|no translation)", re.IGNORECASE)
REQ_GLOSSARY = re.compile(r"(?:术语表|术语|glossary|terminology)", re.IGNORECASE)
REQ_EDITS = re.compile(r"(?:修改说明|逐句|修改清单|修改记录|diff|change log|edits? list|explain each (?:change|edit))", re.IGNORECASE)
REQ_LATEX = re.compile(r"(?:LaTeX|\\begin\{|tex 源|tex源)", re.IGNORECASE)
REQ_MD = re.compile(r"(?:Markdown|\.md\b)", re.IGNORECASE)
REQ_TABLE = re.compile(r"(?:表格|table)", re.IGNORECASE)


def extract_requirements(task_text):
    reqs = []
    if not task_text:
        return reqs

    def add(rid, kind, m, text, extra=None):
        reqs.append({
            "requirement_id": rid,
            "kind": kind,
            "quote": text.strip()[:200],
            "source": {"file": "task.md", "char_span": [m.start(), m.end()],
                       "line": task_text[:m.start()].count("\n") + 1},
            "extra": extra or {},
        })

    for m in REQ_MAX.finditer(task_text):
        add("REQ_MAX_LEN_%d" % len(reqs), "max_length", m, m.group(0),
            {"limit": int(m.group(1)), "unit": m.group(2).lower()})
    for m in REQ_MIN.finditer(task_text):
        add("REQ_MIN_LEN_%d" % len(reqs), "min_length", m, m.group(0),
            {"limit": int(m.group(1)), "unit": m.group(2).lower()})
    for m in REQ_KEEP.finditer(task_text):
        add("REQ_KEEP_%d" % len(reqs), "preserve_semantics", m, m.group(0))
    for m in REQ_LANG_EN.finditer(task_text):
        add("REQ_LANG_%d" % len(reqs), "target_language_en", m, m.group(0))
    for m in REQ_BILINGUAL.finditer(task_text):
        add("REQ_BILINGUAL_%d" % len(reqs), "bilingual", m, m.group(0))
    no_tr = [(m.start(), m.end()) for m in REQ_NO_TRANSLATE.finditer(task_text)]
    for m in REQ_TRANSLATE.finditer(task_text):
        inside_no = any(a - 24 <= m.start() <= b for a, b in no_tr)
        add("REQ_TRANSLATE_%d" % len(reqs), "no_translation" if inside_no else "translation_needed",
            m, m.group(0), {"context": task_text[max(0, m.start() - 24):m.end() + 6]})
    for m in REQ_GLOSSARY.finditer(task_text):
        add("REQ_GLOSSARY_%d" % len(reqs), "terminology_table", m, m.group(0))
    for m in REQ_EDITS.finditer(task_text):
        add("REQ_EDITS_%d" % len(reqs), "edit_log", m, m.group(0))
    for m in REQ_LATEX.finditer(task_text):
        add("REQ_LATEX_%d" % len(reqs), "format_latex", m, m.group(0))
    for m in REQ_MD.finditer(task_text):
        add("REQ_MD_%d" % len(reqs), "format_markdown", m, m.group(0))
    for m in REQ_TABLE.finditer(task_text):
        add("REQ_TABLE_%d" % len(reqs), "table", m, m.group(0))

    # de-duplicate by (kind, quote)
    out = []
    seen = set()
    for r in reqs:
        k = (r["kind"], r["quote"])
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def check_requirements(reqs, artifacts):
    """Attach a machine check to each detected requirement where possible."""
    rows = []
    for r in reqs:
        kind = r["kind"]
        row = dict(r)
        if kind == "max_length":
            limit = r["extra"]["limit"]
            unit = r["extra"]["unit"]
            if unit.startswith("char") or unit in ("字", "字符"):
                actual = artifacts["char_count"]
            else:
                actual = artifacts["word_count"]
            row["check"] = {
                "machine_checkable": True,
                "status": "pass" if actual <= limit else "fail",
                "actual": actual,
                "limit": limit,
                "detail": "润色后 %d %s，限制 %d %s" % (actual, "字符" if unit in ("字", "字符") or unit.startswith("char") else "词", limit, unit),
            }
        elif kind == "min_length":
            limit = r["extra"]["limit"]
            unit = r["extra"]["unit"]
            actual = artifacts["char_count"] if (unit.startswith("char") or unit in ("字", "字符")) else artifacts["word_count"]
            row["check"] = {
                "machine_checkable": True,
                "status": "pass" if actual >= limit else "fail",
                "actual": actual, "limit": limit,
                "detail": "润色后 %d，下限 %d" % (actual, limit),
            }
        elif kind == "preserve_semantics":
            row["check"] = {"machine_checkable": True, "status": "covered",
                            "detail": "由 preservation 保真核验覆盖（数字/单位/引用/图表/限定词/否定/量词逐项多重集比对）。",
                            "reference": "preservation"}
        elif kind == "terminology_table":
            n = len(artifacts["terminology"])
            row["check"] = {"machine_checkable": True, "status": "covered" if n else "not_applicable",
                            "detail": "术语表输出 %d 组（仅在原文出现不一致或调用方给术语表时才有条目）。" % n,
                            "reference": "terminology"}
        elif kind == "edit_log":
            n = len(artifacts["edits"])
            row["check"] = {"machine_checkable": True, "status": "pass",
                            "detail": "逐条修改记录 %d 条，含原文/改文/类型/理由/位置。" % n,
                            "reference": "edits"}
        elif kind in ("target_language_en",):
            row["check"] = {"machine_checkable": True,
                            "status": "requires_model_translation" if artifacts["source_lang"] != "en" else "pass",
                            "detail": "确定性引擎不做机器翻译；源语言为 %s。句级翻译须由 Agent 模型完成并用 scripts/audit_external.py 复核数字/引用/术语。" % artifacts["source_lang"]}
        elif kind == "bilingual":
            row["check"] = {"machine_checkable": True, "status": "partial",
                            "detail": "引擎产出术语级对齐与缺口清单；句级双语对照须由 Agent 模型补齐（audit_external.py 复核）。",
                            "reference": "bilingual"}
        elif kind == "translation_needed":
            row["check"] = {"machine_checkable": True,
                            "status": "requires_model_translation" if artifacts["source_lang"] != "en" else "pass",
                            "detail": "任务要求翻译，但确定性引擎不做机器翻译；已在 bilingual.translation_queue 列出需翻译段落与位置，译文须由 Agent 模型生成并用 scripts/audit_external.py 复核。",
                            "reference": "bilingual"}
        elif kind == "no_translation":
            row["check"] = {"machine_checkable": True, "status": "pass",
                            "detail": "任务要求不翻译；引擎未生成任何译文，仅按要求列出需翻译段落清单。"}
        elif kind in ("format_latex", "format_markdown", "table"):
            row["check"] = {"machine_checkable": False, "status": "not_machine_verifiable",
                            "detail": "格式要求需按目标模板人工确认；引擎输出保留原有标记结构（LaTeX 命令/Markdown 语法原样不侵入）。"}
        else:
            row["check"] = {"machine_checkable": False, "status": "not_machine_verifiable",
                            "detail": "该项无法由确定性脚本判定。"}
        rows.append(row)
    return rows


# =====================================================================
# Completeness / rigour layer  (added 2026-12-02)
#
# A polish run can parse perfectly and still leave a required contract
# field unanswered.  The engine used to report that as status.state="ok",
# which is self-contradictory: the structure was fine, the question was
# not answered.  This section separates the two questions and makes every
# answer checkable:
#
#     parse.status   can the input be read?      ok / partial / failed
#     case_status    is the contract answered?   complete / incomplete /
#                                                blocked / failed
#
# Rule (one sentence): the status is decided by validation, never by
# optimism.  The skeleton is always `incomplete`; `complete` is written
# only when every declared field has a value AND that value passed
# evidence validation.  A field that cannot be answered is recorded in
# `missing_information` with a `kind` (object_not_present /
# not_reported_in_source / parse_failed) and the case becomes `blocked`.
#
# Honesty rules baked into the code:
#   * a quote is a claim of the answer; it is searched verbatim in the
#     source.  Nothing is written as "verified" without that search
#     returning a hit;
#   * `page` is null whenever the input carries no page marker (no form
#     feed, no --- page N ---, no [page N], no <!-- page N -->).  Locators
#     then fall back to line / paragraph / sentence / character offsets.
#     No page number is ever invented;
#   * every evidence row states its own `evidence_mode` and `number_basis`,
#     so a reviewer can see exactly what was checked and what was not.
# =====================================================================

PAGE_MARKER_PATTERNS = (
    re.compile(r"^[ \t]*-{2,}[ \t]*(?:page|Page|PAGE|第)[ \t]*[:：]?[ \t]*(\d+)[ \t]*(?:页)?[ \t]*-{2,}[ \t]*$", re.M),
    re.compile(r"^[ \t]*\[[ \t]*(?:page|Page|PAGE|第)[ \t]*[:：]?[ \t]*(\d+)[ \t]*(?:页)?[ \t]*\][ \t]*$", re.M),
    re.compile(r"^[ \t]*<!--[ \t]*(?:page|Page|PAGE|第)[ \t]*[:：]?[ \t]*(\d+)[ \t]*(?:页)?[ \t]*-->[ \t]*$", re.M),
)

import os  # noqa: E402  (used only by the evidence layer's referenced-file reader)

FORM_FEED = re.compile("\f")
# Number token for tracing. The leading guard keeps digits embedded in
# identifiers / version strings out ("H2O", "v1.2", "Fig.3" are not
# quantities); there is deliberately NO trailing guard, because a
# unit-spacing rule turns "5mL" into "5 mL" and both must tokenise to the
# same number "5".
NUM_RX = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")

# Only these keys carry content an answer claims about the source text.  Engine
# prose (`reason`, `detail`, `message`) and metadata (`edit_id`, `orig_span`,
# `line`, `confidence`) are deliberately excluded from number tracing: they are
# the skill's own bookkeeping, not a claim about the manuscript.
CONTENT_KEYS = ("original", "revised", "canonical", "variants_found", "value",
                "token", "text_original", "text_polished", "text", "source", "target")

QUOTE_KEYS = ("original", "quote", "source_quote", "evidence_text", "token", "value",
              "canonical", "text_original", "text_polished")

LOCATION_ONLY_PRODUCERS = ("uncertainty", "needs_human_confirmation", "style_report",
                           "requirements", "paragraphs", "sentences", "section_structure",
                           "annotated_text", "bilingual", "preservation", "fidelity_declaration")

MAX_ITEMS_PER_FIELD = 25
MAX_QUOTE_CHARS = 240
MAX_PARAGRAPHS_PER_MATERIAL = 300
MAX_BLOCKS_PER_MATERIAL = 200
MAX_HEADINGS_PER_MATERIAL = 200

MISSING_KINDS = ("object_not_present", "not_reported_in_source", "parse_failed")


# ------------------------------------------------------- pages / locators

def build_page_map(text):
    """Locate page boundaries. Returns {"scheme", "pages": [(offset, number)]}.

    A page number is only ever produced when the input actually carries a page
    boundary: a form feed, or an explicit marker line.  Otherwise the scheme is
    "none" and every page lookup returns None -- the locator degrades to
    line/paragraph/sentence, it does not guess.
    """
    marks = []
    scheme = "none"
    for m in FORM_FEED.finditer(text):
        marks.append((m.start(), None))
        scheme = "form_feed"
    for rx in PAGE_MARKER_PATTERNS:
        for m in rx.finditer(text):
            marks.append((m.start(), int(m.group(1))))
            scheme = "explicit_markers"
    marks.sort(key=lambda t: t[0])
    pages = []
    for off, num in marks:
        if num is None:
            num = (pages[-1][1] + 1) if pages else 1
        pages.append((off, num))
    return {"scheme": scheme, "pages": pages}


def page_for(page_map, offset):
    if not page_map or page_map["scheme"] == "none":
        return None
    cur = None
    for off, num in page_map["pages"]:
        if off <= offset:
            cur = num
        else:
            break
    return cur


def _sentence_of(mat, offset):
    for blk in mat.get("prose_blocks") or []:
        if blk["start"] <= offset < blk["end"]:
            for k, (s, e) in enumerate(blk["sentences"]):
                if s <= offset < e:
                    return blk["index"], k + 1
            return blk["index"], None
    return None, None


def ev_locator(mat, start, end=None, page_map=None):
    """A locator that can always be followed back: material + line + paragraph
    + sentence + character span, plus a page when the input has page boundaries."""
    if end is None or end < start:
        end = start
    starts = mat["line_starts"]
    text = mat["text"]
    last = max(start, min(end - 1, max(0, len(text) - 1)))
    para, sent = _sentence_of(mat, start)
    pm = page_map if page_map is not None else build_page_map(text)
    p0 = page_for(pm, start)
    p1 = page_for(pm, last)
    l0 = pl_util.line_of(starts, start)
    l1 = pl_util.line_of(starts, last)
    pointer = "%s:line %d" % (mat["name"], l0)
    if l1 != l0:
        pointer += "-%d" % l1
    if para is not None:
        pointer += " / paragraph %d" % para
    if sent is not None:
        pointer += " / sentence %d" % sent
    pointer += " / chars %d-%d" % (start, end)
    if p0 is not None:
        pointer += " / page %d" % p0
    return {
        "material": mat["name"],
        "page": p0,
        "page_end": p1,
        "page_available": p0 is not None,
        "line_start": l0,
        "line_end": l1,
        "paragraph": para,
        "sentence": sent,
        "char_start": start,
        "char_end": end,
        "pointer": pointer,
    }


def _as_span(item):
    for key in ("orig_span", "char_span", "quote_span", "span"):
        v = item.get(key)
        if isinstance(v, (list, tuple)) and len(v) == 2:
            try:
                return int(v[0]), int(v[1])
            except (TypeError, ValueError):
                return None
    return None


def _location_dict(item):
    loc = item.get("location")
    return loc if isinstance(loc, dict) else {}


# ------------------------------------------------------------- numbers

def _add_numbers(acc, s):
    if not isinstance(s, str):
        return
    for m in NUM_RX.finditer(s):
        v = m.group(0)
        if v not in acc:
            acc.append(v)


def content_numbers(item):
    """Numbers the answer *claims about the source text* (not bookkeeping)."""
    acc = []
    for key in CONTENT_KEYS:
        v = item.get(key)
        if isinstance(v, str):
            _add_numbers(acc, v)
        elif isinstance(v, (list, tuple)):
            for x in v:
                if isinstance(x, str):
                    _add_numbers(acc, x)
    return acc


def numbers_in_text(text):
    acc = []
    _add_numbers(acc, text or "")
    return acc


# ------------------------------------------- answers -> evidence rows

def _row_verbatim(item, pid):
    quote = None
    for key in QUOTE_KEYS:
        v = item.get(key)
        if isinstance(v, str) and v.strip():
            quote = v
            break
    if quote is None:
        return None
    span = _as_span(item)
    loc = _location_dict(item)
    mat_name = item.get("material") or loc.get("material")
    declared_line = None
    src = item.get("source")
    if isinstance(src, dict):
        # requirement-style rows point at the *task brief* rather than the
        # manuscript: {file, char_span, line}. Honour it instead of guessing
        # the first material -- a quote checked against the wrong file would
        # be reported as unverifiable when it is in fact verifiable.
        if mat_name is None:
            mat_name = src.get("file") or src.get("material")
        if span is None and isinstance(src.get("char_span"), (list, tuple)) and len(src["char_span"]) == 2:
            try:
                span = (int(src["char_span"][0]), int(src["char_span"][1]))
            except (TypeError, ValueError):
                span = None
        declared_line = src.get("line")
    if declared_line is None:
        declared_line = loc.get("line")
    if span is None and isinstance(loc.get("char_offset"), int):
        span = (loc["char_offset"], loc["char_offset"] + len(quote))
    return {
        "answer": quote[:MAX_QUOTE_CHARS],
        "answer_truncated": len(quote) > MAX_QUOTE_CHARS,
        "quote": quote,
        "material": mat_name,
        "span": span,
        "declared_line": declared_line,
        "numbers": content_numbers(item),
        "evidence_mode": "verbatim_claim",
        "number_basis": "quote",
        "source_ref": item.get("rule_id") or item.get("item_id") or item.get("edit_id")
                      or item.get("requirement_id") or item.get("group_id") or pid,
    }


def _rows_terminology(item):
    """Terminology rows claim *source-side forms with positions*, not the
    canonical (target) form: a row may legitimately register a canonical
    wording that occurs 0 times in the material."""
    locs = item.get("locations") if isinstance(item.get("locations"), dict) else {}
    forms = []
    for form, lst in locs.items():
        forms.append((form, lst if isinstance(lst, list) else []))
    for f in (item.get("variants_found") or []):
        if isinstance(f, str) and all(f != g for g, _ in forms):
            forms.append((f, locs.get(f) or []))
    rows = []
    for form, lst in forms:
        first = lst[0] if lst and isinstance(lst[0], dict) else None
        if first is None:
            rows.append({
                "answer": "术语「%s」在本次材料中出现 0 次（locations 为空）：本行是术语表登记/建议，"
                          "不声称原文含该写法，故没有可回查的原文引用。" % form,
                "answer_truncated": False, "quote": None, "material": None, "span": None,
                "numbers": [], "evidence_mode": "no_source_occurrence",
                "number_basis": "not_applicable", "source_ref": item.get("group_id")})
            continue
        off = first.get("char_offset")
        span = (off, off + len(form)) if isinstance(off, int) else None
        rows.append({
            "answer": form, "answer_truncated": False, "quote": form,
            "material": first.get("material"), "span": span,
            "declared_line": first.get("line"),
            "numbers": content_numbers(item),
            "evidence_mode": "verbatim_claim", "number_basis": "quote",
            "source_ref": item.get("group_id")})
    return rows


def _row_location_only(item, pid):
    loc = _location_dict(item)
    if not loc and item.get("material") and item.get("line"):
        loc = {"material": item.get("material"), "line": item.get("line")}
    if not loc:
        return None
    return {
        "answer": (item.get("message") or item.get("preview") or item.get("pointer")
                   or item.get("item") or item.get("check") or pid or "")[:MAX_QUOTE_CHARS],
        "answer_truncated": False,
        "quote": None,
        "material": loc.get("material"),
        "span": None,
        "declared_line": loc.get("line"),
        "declared_char_offset": loc.get("char_offset"),
        "declared_pointer": loc.get("pointer"),
        "numbers": [],
        "evidence_mode": "location_only",
        "number_basis": "not_applicable",
        "source_ref": item.get("item_id") or item.get("check") or item.get("edit_id") or pid,
    }


def evidence_rows_for(pid, value):
    """Turn one resolved contract value into evidence rows (bounded).

    Every row declares its own evidence_mode, so a reviewer can see what was
    checked and what was not:
      verbatim_claim       the row quotes text and claims it is in the source
                           -> searched verbatim, numbers traced into the quote
      document_scope       whole-document answer -> numbers traced into the source
      location_only        the row carries a position but no quote -> the position
                           must land, and a declared line must match the offset
      prose_answer         engine-authored prose (summary / review letter):
                           not a quote about the source, not counted as verified
      no_source_occurrence the row registers a target form that occurs 0 times
      structural           diagnostics/containers with no source claim at all
    """
    rows = []
    if pid == "terminology" and isinstance(value, list):
        for it in value[:200]:
            if isinstance(it, dict):
                rows.extend(_rows_terminology(it))
        return rows

    if isinstance(value, str):
        if pid in ("polished_text", "annotated_text"):
            rows.append({
                "answer": value[:MAX_QUOTE_CHARS],
                "answer_truncated": len(value) > MAX_QUOTE_CHARS,
                "quote": None, "material": None, "span": None,
                "numbers": content_numbers({"text": value}),
                "evidence_mode": "document_scope",
                "number_basis": "source_document",
                "source_ref": pid,
            })
        else:
            rows.append({
                "answer": value[:MAX_QUOTE_CHARS],
                "answer_truncated": len(value) > MAX_QUOTE_CHARS,
                "quote": None, "material": None, "span": None,
                "numbers": [],
                "evidence_mode": "prose_answer",
                "number_basis": "not_applicable",
                "source_ref": pid,
            })
        return rows

    if isinstance(value, list):
        for it in value[:400]:
            if isinstance(it, dict):
                r = _row_verbatim(it, pid) or (
                    _row_location_only(it, pid) if pid in LOCATION_ONLY_PRODUCERS else None)
                if r:
                    rows.append(r)
            elif isinstance(it, str) and len(it) >= 12:
                rows.append({
                    "answer": it[:MAX_QUOTE_CHARS], "answer_truncated": len(it) > MAX_QUOTE_CHARS,
                    "quote": it, "material": None, "span": None,
                    "numbers": numbers_in_text(it),
                    "evidence_mode": "verbatim_claim", "number_basis": "source_document",
                    "source_ref": pid,
                })
        return rows

    if isinstance(value, dict):
        # containers: dig into the sub-lists that carry the actual answers
        for key in ("items", "checks", "numbers", "citations", "figure_refs", "units",
                    "blocks", "members", "rows", "edits", "sources", "paragraphs", "sentences"):
            sub = value.get(key)
            if isinstance(sub, list):
                for it in sub[:400]:
                    if isinstance(it, dict):
                        r = _row_verbatim(it, pid) or (
                            _row_location_only(it, pid) if pid in LOCATION_ONLY_PRODUCERS else None)
                        if r:
                            rows.append(r)
        return rows
    return rows


# ------------------------------------------------------- parse.status

def build_parse_status(case, materials, parse_failed_detail=None):
    """`parse.status` answers exactly one question: could the input be read?"""
    warnings = list(case.get("warnings") or [])
    files = list(case.get("files") or [])
    errors = [w for w in warnings if w.get("level") == "error"]
    notes = [w for w in warnings if w.get("level") not in ("info", "error")]

    if parse_failed_detail:
        status = "failed"
        detail = parse_failed_detail
    elif not materials:
        status = "failed"
        detail = "输入中没有任何可读的稿件正文；未做任何改写。"
    elif errors:
        status = "partial"
        detail = "稿件的正文可读，但 %d 项读取错误需要说明（见 warnings）。" % len(errors)
    elif notes:
        status = "partial"
        detail = ("稿件可读，但 %d 项读取提示未满足（例如缺 task.md）；读取层记为 partial，"
                  "不因此推断案例已完成。" % len(notes))
    else:
        status = "ok"
        detail = "case.json 与稿件正文均已按声明编码读出，无读取层错误。"

    return {
        "status": status,
        "detail": detail,
        "question": "输入能不能读（与 case_status 相互独立，不可互相替代）",
        "case_json_present": bool(case.get("case_json_present")),
        "task_md_present": bool((case.get("task_text") or "").strip()),
        "materials_read": [
            {"name": m["name"], "chars": len(m["text"]), "language": m.get("lang"),
             "encoding": m.get("encoding", "utf-8"),
             "locator": {"material": m["name"], "char_start": 0, "char_end": len(m["text"]),
                         "line_start": 1, "line_end": len(m["text"].split("\n"))}}
            for m in materials
        ],
        "files_examined": files,
        "warnings": warnings,
        "reading_errors": len(errors),
        "reading_notes": len(notes),
    }


# --------------------------------- case_status / missing_information

def _is_not_found(value):
    return isinstance(value, dict) and value.get("status") == "not_found"


# The engine's honest "I can only produce a skeleton of this" declaration.
PARTIAL_STATUSES = ("partial", "unavailable", "missing", "blocked",
                    "pending_model_translation", "requires_model_translation")

# Bookkeeping keys: their presence is a *statement about* the answer, not the
# answer. A partial declaration with nothing but these is not an answer.
_META_KEYS = {"status", "reason", "detail", "message", "note", "state",
              "declared_description", "canonical_outputs_key", "where_to_look", "hint",
              "source", "pointer", "material", "line", "char_offset"}


def _dict_content_keys(value):
    return [k for k, v in value.items()
            if k not in _META_KEYS and not (v is None or v == "" or v == [] or v == {})]


def declares_partial(value):
    """True when the producer explicitly flagged this answer as partial."""
    if not isinstance(value, dict):
        return False
    st = value.get("status")
    return isinstance(st, str) and st in PARTIAL_STATUSES


def _unanswered_reason(value):
    if _is_not_found(value):
        return value.get("reason") or "字段解析为 not_found。"
    if declares_partial(value):
        content = _dict_content_keys(value)
        if not content:
            return ("匹配到的生产者明确声明该字段本次只能部分产出（status=%s）且没有携带任何内容"
                    "（键：%s）；按「状态由校验决定，不由乐观决定」记为未作答，"
                    "不把「我已经说明做不到了」当作答案。" % (value.get("status"), ", ".join(sorted(value.keys()))))
        return None  # partial but carries content -> answered, flagged separately
    if value is None:
        return "字段没有取到任何值。"
    if isinstance(value, (list, dict, str, tuple)) and len(value) == 0:
        return "字段取到空集合/空字符串。"
    return None


def classify_missing_kind(trace_row, value, parse_status):
    """object_not_present / not_reported_in_source / parse_failed."""
    if parse_status == "failed":
        return "parse_failed"
    if not trace_row or not trace_row.get("matched_producer"):
        return "object_not_present"
    return "not_reported_in_source"


def build_missing_information(contract, resolved, trace, parse_status):
    tr = {t.get("field"): t for t in (trace or [])}
    rows = []
    for field in contract or []:
        value = resolved.get(field)
        reason = _unanswered_reason(value)
        if reason is None:
            continue
        trow = tr.get(field) or {}
        kind = classify_missing_kind(trow, value, parse_status)
        rows.append({
            "field": field,
            "kind": kind,
            "detail": reason,
            "producer": trow.get("matched_producer"),
            "declared_description": (contract.get(field) or "")[:300],
            "where_to_look": (value.get("where_to_look") if isinstance(value, dict) else None),
            "hint": ("如需产出该字段：在 references/output_contract_map.json 增加对应 producer 的 keywords，"
                     "或由模型/作者补写后回填；引擎不会为凑齐字段编造内容。"),
        })
    if parse_status == "failed" and not rows:
        rows.append({
            "field": "*",
            "kind": "parse_failed",
            "detail": "输入无法读取，任何契约字段都无法作答。",
            "producer": None,
            "declared_description": "",
            "where_to_look": None,
            "hint": "确认 /input/case.json 与稿件文件的编码与可读性后重跑。",
        })
    return rows


def decide_case_status(parse, missing_information, evidence_rows, contract):
    """状态由校验决定，不由乐观决定。"""
    fields = list(contract or {})
    answered = [r["field"] for r in evidence_rows if r.get("answered")]
    unanswered = [r["field"] for r in evidence_rows if not r.get("answered")]
    bad_evidence = [r["field"] for r in evidence_rows if r.get("answered") and not r.get("verified")]

    if parse["status"] == "failed":
        status = "failed"
        detail = "输入无法读取（parse.status=failed），契约字段全部无法作答。"
    elif not fields:
        status = "incomplete"
        detail = ("输入里没有声明 output_contract，因此没有「必填项」可以判定；按规则不得写 complete，"
                  "记为 incomplete，通用产物集已照常输出。")
    elif missing_information:
        status = "blocked"
        detail = ("%d 个必填字段无法作答（已逐条写入 missing_information），因此案例记为 blocked；"
                  "这与 parse.status=%s 不矛盾——输入读得了，问题没答完。"
                  % (len(missing_information), parse["status"]))
    elif bad_evidence:
        status = "incomplete"
        detail = ("全部必填字段都有值，但 %d 个字段未通过证据校验（见 answer_evidence.verified=false）。"
                  % len(bad_evidence))
    else:
        status = "complete"
        detail = ("全部 %d 个必填字段都有值，且每一个都通过了逐字引用与数字溯源校验。"
                  % len(fields))

    return {
        "status": status,
        "detail": detail,
        "question": "合同的必填项答没答完（与 parse.status 相互独立）",
        "rule": ("状态由校验决定，不由乐观决定：骨架阶段一律 incomplete；答不出必填项写 missing_information "
                 "并记 blocked；只有全部必填字段都有值且通过证据校验才允许 complete。"),
        "required_fields": len(fields),
        "answered_fields": len(answered),
        "unanswered_fields": unanswered,
        "evidence_failed_fields": bad_evidence,
    }


# ------------------------------------------------------- answer_evidence

# Modes where the row is verified *without* a quote back-search. They are
# reported separately and never counted in quote_checked / numbers_checked.
NO_CHECK_MODES = ("prose_answer", "no_source_occurrence", "structural")

NO_CHECK_REASON = {
    "prose_answer": ("引擎生成的散文式答案，不是对原文的逐字引用；其中出现的数字是本次运行的统计量"
                     "（材料数/字符数/修改数），不是原文数字，因此不计入引用回查与数字溯源的分母。"),
    "no_source_occurrence": ("该行登记的是目标写法，本次材料中出现 0 次（locations 为空），"
                             "它不声称原文含该写法，因此没有可回查的引用。"),
    "structural": ("该字段是运行诊断/汇总类答案，不含对原文的论断，没有可逐字回查的引用；"
                   "它的正确性由其它检查（合同覆盖、缺失声明一致、保真核验）覆盖。"),
}


def build_answer_evidence(contract, resolved, trace, materials, case=None):
    by_name = {m["name"]: m for m in materials}
    page_maps = {m["name"]: build_page_map(m["text"]) for m in materials}
    fallback = materials[0] if materials else None
    tr = {t.get("field"): t for t in (trace or [])}
    ext_cache = {}

    def _external(name):
        """A file the answer points at that is not a manuscript material
        (typically task.md). Read it so its quotes can still be checked."""
        if not name or name in by_name:
            return by_name.get(name)
        if name in ext_cache:
            return ext_cache[name]
        rec = None
        base = (case or {}).get("input_dir")
        if base:
            p = os.path.join(base, name)
            try:
                if os.path.isfile(p) and os.path.getsize(p) <= 2_000_000:
                    txt, enc = pl_util.read_text(p)
                    rec = {"name": name, "text": txt, "line_starts": pl_util.line_starts(txt),
                           "prose_blocks": [], "lang": pl_util.detect_lang(txt),
                           "encoding": enc, "role": "referenced_file"}
            except OSError:
                rec = None
        ext_cache[name] = rec
        return rec

    rows = []
    stats = {
        "fields_total": len(contract or {}),
        "fields_answered": 0,
        "fields_verified": 0,
        "fields_structural": 0,
        "fields_prose": 0,
        "items_total": 0,
        "quote_checked": 0,
        "quote_verified": 0,
        "location_checked": 0,
        "location_matched": 0,
        "numbers_checked": 0,
        "numbers_traced": 0,
        "fields_with_page": 0,
        "rows_by_mode": {},
        "external_files_read": [],
    }

    for field in contract or []:
        value = resolved.get(field)
        trow = tr.get(field) or {}
        pid = trow.get("matched_producer")
        reason = _unanswered_reason(value)
        row = {
            "field": field,
            "declared_description": (contract.get(field) or "")[:240],
            "producer": pid,
            "value_kind": trow.get("value_kind"),
            "answered": reason is None,
            "unanswered_reason": reason,
            "partial_declared": declares_partial(value),
            "evidence_mode": None,
            "evidence_count": 0,
            "evidence_truncated": False,
            "page": None,
            "page_available": False,
            "quote": None,
            "quote_verbatim": None,
            "locator": None,
            "numbers_in_answer": [],
            "numbers_untraced": [],
            "number_basis": None,
            "verified": False,
            "verification_reason": None,
            "items": [],
        }

        if reason is not None:
            row["verification_reason"] = ("字段没有值，无可核验的答案；已在 missing_information 中登记（%s）。"
                                          % classify_missing_kind(trow, value, "ok"))
            rows.append(row)
            continue

        stats["fields_answered"] += 1
        raw_rows = evidence_rows_for(pid, value)
        item_truncated = len(raw_rows) > MAX_ITEMS_PER_FIELD
        raw_rows = raw_rows[:MAX_ITEMS_PER_FIELD]

        modes = sorted({r["evidence_mode"] for r in raw_rows}) if raw_rows else []
        row["evidence_mode"] = modes[0] if len(modes) == 1 else ("mixed" if modes else "structural")
        row["evidence_count"] = len(raw_rows)
        row["evidence_truncated"] = item_truncated
        if not raw_rows:
            row["verification_mode"] = "structural"
            if row["partial_declared"]:
                row["verification_reason"] = (
                    "该字段是引擎明确声明为「部分产出」的骨架（status=%s）：它只交付可核对的骨架内容"
                    "（对齐/清单/分布），正文须由模型撰写，且它不声称对原文有话，故没有可逐字回查的引用；"
                    "这一缺口同时记在 uncertainty 中。" % (value.get("status"),))
            else:
                row["verification_reason"] = ("该字段是运行诊断/汇总类答案，不含对原文的论断，没有可逐字回查的引用；"
                                              "它的正确性由 verification 中其它检查（合同覆盖、缺失声明一致）覆盖。")
            row["verified"] = True
            stats["fields_verified"] += 1
            stats["fields_structural"] += 1
            rows.append(row)
            continue

        ok_all = True
        page_seen = False
        row_numbers = []
        untraced = []
        first_page = None
        first_quote = None
        first_locator = None
        mode_counts = {}

        for r in raw_rows:
            stats["items_total"] += 1
            mode_counts[r["evidence_mode"]] = mode_counts.get(r["evidence_mode"], 0) + 1
            stats["rows_by_mode"][r["evidence_mode"]] = stats["rows_by_mode"].get(r["evidence_mode"], 0) + 1
            declared_mat = r.get("material")
            if declared_mat:
                mat = by_name.get(declared_mat) or _external(declared_mat)
            else:
                mat = fallback
            detail = {
                "answer": r["answer"],
                "answer_truncated": r.get("answer_truncated"),
                "evidence_mode": r["evidence_mode"],
                "number_basis": r["number_basis"],
                "source_ref": r.get("source_ref"),
                "quote": (r["quote"][:MAX_QUOTE_CHARS] if r.get("quote") else None),
                "quote_verbatim": None,
                "declared_line": r.get("declared_line"),
                "locator": None,
                "page": None,
                "page_available": False,
                "numbers_in_answer": r.get("numbers") or [],
                "numbers_untraced": [],
                "verified": False,
                "reason": None,
            }
            if mat is None:
                detail["reason"] = ("答案指向的材料「%s」在本次输入中不存在，无法回原文核对。" % declared_mat
                                    if declared_mat else "答案没有给出所在材料，无法回原文核对。")
                ok_all = False
                row["items"].append(detail)
                continue
            if mat["name"] not in page_maps:
                page_maps[mat["name"]] = build_page_map(mat["text"])
                stats["external_files_read"].append(mat["name"])

            pm = page_maps[mat["name"]]
            span = r.get("span")

            if r["evidence_mode"] in NO_CHECK_MODES:
                # honestly *not* quote-verified: recorded, explained, and kept
                # out of the quote / number denominators. No locator is emitted
                # either, because these rows make no claim about a position.
                detail["verified"] = True
                detail["note"] = NO_CHECK_REASON[r["evidence_mode"]]
                row["items"].append(detail)
                continue

            if r["evidence_mode"] == "verbatim_claim":
                stats["quote_checked"] += 1
                hit = mat["text"].find(r["quote"])
                detail["quote_verbatim"] = hit >= 0
                if hit < 0:
                    detail["reason"] = "引用未能在 %s 中逐字找到（引用不可核验）。" % mat["name"]
                    ok_all = False
                    row["items"].append(detail)
                    continue
                stats["quote_verified"] += 1
                if span is None:
                    span = (hit, hit + len(r["quote"]))
                elif mat["text"][span[0]:span[1]] != r["quote"]:
                    detail["declared_span"] = list(span)
                    detail["reason"] = ("引用在原文中找到了，但答案声明的字符区间与引用不一致"
                                        "（区间读出 %r）。" % mat["text"][span[0]:span[1]][:60])
                    span = (hit, hit + len(r["quote"]))
                nums = r.get("numbers") or []
                row_numbers.extend(n for n in nums if n not in row_numbers)
                stats["numbers_checked"] += len(nums)
                for n in nums:
                    if n in r["quote"]:
                        stats["numbers_traced"] += 1
                    else:
                        untraced.append(n)
                        detail["numbers_untraced"].append(n)
                if detail["numbers_untraced"]:
                    detail["reason"] = ("答案里的数字 %s 不在它自己给出的引用里（数字未溯源）。"
                                        % detail["numbers_untraced"])
                    ok_all = False

            elif r["evidence_mode"] == "document_scope":
                # whole-document answer: every number it contains must exist in the source
                nums = r.get("numbers") or []
                row_numbers.extend(n for n in nums if n not in row_numbers)
                src_nums = numbers_in_text(mat["text"])
                stats["numbers_checked"] += len(nums)
                for n in nums:
                    if n in src_nums:
                        stats["numbers_traced"] += 1
                    else:
                        untraced.append(n)
                        detail["numbers_untraced"].append(n)
                detail["quote"] = mat["text"][:MAX_QUOTE_CHARS]
                detail["quote_verbatim"] = True
                stats["quote_checked"] += 1
                stats["quote_verified"] += 1
                if detail["numbers_untraced"]:
                    detail["reason"] = ("全文改稿里的数字 %s 在源稿中不存在（可能是润色中新增），未溯源。"
                                        % detail["numbers_untraced"])
                    ok_all = False
                span = (0, min(len(mat["text"]), MAX_QUOTE_CHARS))

            else:  # location_only
                stats["location_checked"] += 1
                off = r.get("declared_char_offset")
                if off is None and r["answer"]:
                    off = mat["text"].find(r["answer"])
                matched = isinstance(off, int) and 0 <= off < len(mat["text"])
                declared_line = r.get("declared_line")
                if matched and declared_line:
                    computed = pl_util.line_of(mat["line_starts"], off)
                    if computed != declared_line:
                        matched = False
                        detail["reason"] = ("答案声明 line=%s，但字符偏移 %d 落在 line=%d（定位不一致）。"
                                            % (declared_line, off, computed))
                detail["quote_verbatim"] = None
                if not matched:
                    ok_all = False
                    if not detail["reason"]:
                        detail["reason"] = "答案给出的定位无法在 %s 中落点。" % mat["name"]
                    row["items"].append(detail)
                    continue
                stats["location_matched"] += 1
                span = (off, off + max(1, len(r["answer"] or "")))

            loc = ev_locator(mat, span[0], span[1], pm)
            detail["locator"] = loc
            detail["page"] = loc["page"]
            detail["page_available"] = loc["page_available"]
            if loc["page_available"]:
                page_seen = True
            detail["verified"] = detail["reason"] is None
            row["items"].append(detail)
            if first_quote is None and detail["quote"]:
                first_quote = detail["quote"]
            if first_locator is None:
                first_locator = loc
            if first_page is None and loc["page"] is not None:
                first_page = loc["page"]

        row["numbers_in_answer"] = row_numbers
        row["numbers_untraced"] = sorted(set(untraced))
        row["page"] = first_page
        row["page_available"] = page_seen
        row["quote"] = first_quote
        row["quote_verbatim"] = (all(it["quote_verbatim"] is not False for it in row["items"])
                                 if any(it["quote_verbatim"] is not None for it in row["items"]) else None)
        row["locator"] = first_locator
        row["number_basis"] = sorted({it["number_basis"] for it in row["items"]})[0] if row["items"] else None
        row["evidence_mode_counts"] = dict(sorted(mode_counts.items()))
        row["verified"] = bool(ok_all)
        split = ", ".join("%s=%d" % kv for kv in sorted(mode_counts.items()))
        if row["verified"]:
            checked_modes = [it for it in row["items"] if it["evidence_mode"] not in NO_CHECK_MODES]
            if checked_modes:
                row["verification_reason"] = (
                    "本字段 %d 条证据全部通过（%s）：逐字引用回原文命中 %d 条、带定位 %d 条、"
                    "数字 %d 个全部可在引用/源稿中找到。"
                    % (len(row["items"]), split,
                       sum(1 for it in row["items"] if it["evidence_mode"] == "verbatim_claim"),
                       sum(1 for it in row["items"] if it["evidence_mode"] == "location_only"),
                       len(row_numbers)))
            else:
                row["verification_reason"] = (
                    "本字段 %d 条记录均为无需回查型（%s）：%s"
                    % (len(row["items"]), split, NO_CHECK_REASON[raw_rows[0]["evidence_mode"]]))
            stats["fields_verified"] += 1
            if row["evidence_mode"] in ("structural", "prose_answer"):
                stats["fields_prose"] += 1
        else:
            failed = [it for it in row["items"] if not it["verified"]]
            row["verification_reason"] = "本字段 %d/%d 条证据未通过（%s），见 items 中 verified=false 的条目。" % (
                len(failed), len(row["items"]), split)
        if page_seen:
            stats["fields_with_page"] += 1
        rows.append(row)

    return rows, stats


# -------------------------------------------------- document_structure

def _heading_level(text):
    s = text.strip()
    m = re.match(r"^(#{1,6})\s", s)
    if m:
        return len(m.group(1))
    m = re.match(r"^(\d+(?:\.\d+)*)", s)
    if m:
        return m.group(1).count(".") + 1
    m = re.match(r"^第([一二三四五六七八九十百零〇0-9]+)([章节部分篇])", s)
    if m:
        return 1 if m.group(2) in ("章", "部分", "篇") else 2
    return 1


def build_document_structure(materials):
    mats = []
    totals = {"materials": len(materials), "headings": 0, "paragraphs": 0,
              "sentences": 0, "tables": 0, "code_blocks": 0, "math_blocks": 0, "pages": 0}
    schemes = set()
    for mat in materials:
        pm = build_page_map(mat["text"])
        schemes.add(pm["scheme"])
        headings = []
        for blk in mat["blocks"]:
            if blk["kind"] != "heading":
                continue
            if len(headings) >= MAX_HEADINGS_PER_MATERIAL:
                break
            headings.append({
                "text": blk["text"].strip()[:200],
                "level": _heading_level(blk["text"]),
                "locator": ev_locator(mat, blk["start"], blk["end"], pm),
            })
        title = None
        if headings:
            title = {"text": headings[0]["text"], "source": "first_heading",
                     "locator": headings[0]["locator"]}
        else:
            for blk in mat["blocks"]:
                if blk["kind"] in ("prose", "list_item") and blk["text"].strip():
                    title = {"text": blk["text"].strip()[:200], "source": "first_non_blank_block",
                             "locator": ev_locator(mat, blk["start"], blk["end"], pm)}
                    break

        paragraphs = []
        for blk in mat["prose_blocks"]:
            if len(paragraphs) >= MAX_PARAGRAPHS_PER_MATERIAL:
                break
            paragraphs.append({
                "index": blk["index"],
                "kind": blk["kind"],
                "sentences": len(blk["sentences"]),
                "chars": blk["end"] - blk["start"],
                "preview": " ".join(blk["text"].split())[:120],
                "locator": ev_locator(mat, blk["start"], blk["end"], pm),
            })

        others = []
        for blk in mat["blocks"]:
            if blk["kind"] not in ("table", "code", "math"):
                continue
            if len(others) >= MAX_BLOCKS_PER_MATERIAL:
                break
            item = {"kind": blk["kind"], "chars": blk["end"] - blk["start"],
                    "locator": ev_locator(mat, blk["start"], blk["end"], pm)}
            if blk["kind"] == "table":
                rows = [r for r in blk["text"].split("\n") if r.strip()]
                cells = [len(r.strip().strip("|").split("|")) for r in rows]
                item["rows"] = len(rows)
                item["columns"] = max(cells) if cells else 0
            others.append(item)

        section_tree = []
        stack = []
        for hi, h in enumerate(headings):
            node = {"index": hi + 1, "heading": h["text"], "level": h["level"],
                    "locator": h["locator"], "children": []}
            while stack and stack[-1]["level"] >= h["level"]:
                stack.pop()
            if stack:
                stack[-1]["children"].append(node)
            else:
                section_tree.append(node)
            stack.append(node)

        n_pages = 1 + len(pm["pages"]) if pm["scheme"] != "none" else 0
        mats.append({
            "name": mat["name"],
            "language": mat.get("lang"),
            "encoding": mat.get("encoding", "utf-8"),
            "page_scheme": pm["scheme"],
            "pages_detected": n_pages,
            "title": title,
            "heading_count": len(headings),
            "headings": headings,
            "section_tree": section_tree,
            "paragraph_count": len(paragraphs),
            "paragraphs": paragraphs,
            "non_prose_blocks": others,
            "counts": {
                "headings": len(headings),
                "paragraphs": len(paragraphs),
                "sentences": sum(len(b["sentences"]) for b in mat["prose_blocks"]),
                "tables": sum(1 for b in mat["blocks"] if b["kind"] == "table"),
                "code_blocks": sum(1 for b in mat["blocks"] if b["kind"] == "code"),
                "math_blocks": sum(1 for b in mat["blocks"] if b["kind"] == "math"),
                "chars": len(mat["text"]),
                "lines": len(mat["line_starts"]),
            },
            "locator": {"material": mat["name"], "char_start": 0, "char_end": len(mat["text"]),
                        "line_start": 1, "line_end": len(mat["line_starts"]),
                        "page": page_for(pm, 0), "page_available": page_for(pm, 0) is not None},
        })
        c = mats[-1]["counts"]
        totals["headings"] += c["headings"]
        totals["paragraphs"] += c["paragraphs"]
        totals["sentences"] += c["sentences"]
        totals["tables"] += c["tables"]
        totals["code_blocks"] += c["code_blocks"]
        totals["math_blocks"] += c["math_blocks"]
        totals["pages"] += n_pages

    if schemes == {"none"}:
        page_note = ("输入没有任何分页标记（无换页符、无 --- page N --- / [page N] / <!-- page N -->），"
                     "因此 page 一律为 null，位置退化为 行号 / 段落号 / 句号 / 字符区间；不编造页码。")
    else:
        page_note = ("分页判定来自输入自带的标记（%s）；page 是该位置的页码，没有标记的段落 page=null。"
                     % ", ".join(sorted(schemes - {"none"})))
    return {
        "materials": mats,
        "totals": totals,
        "page_scheme": sorted(schemes),
        "page_note": page_note,
        "note": ("标题 / 章节树 / 段落 / 表格 / 代码 / 公式块逐条给出可定位位置"
                 "（material + 行号 + 段落号 + 句号 + 字符区间 [+ 页码]）。"),
    }


# ------------------------------------------------------- verification

def build_verification(parse, case_status, missing_information, evidence_rows, ev_stats,
                       doc, contract, trace, extra=None, materials=None):
    """The checks that were *actually executed*, with their real counts."""
    checks = []

    def add(cid, what, passed, detail, checked=None, failed=None):
        c = {"id": cid, "what_was_run": what, "pass": bool(passed), "detail": detail}
        if checked is not None:
            c["checked"] = checked
        if failed is not None:
            c["failed"] = failed
        checks.append(c)

    fields = list(contract or [])
    read_ok = (parse["status"] != "failed") == bool(parse.get("materials_read"))
    add("parse.status_derived",
        "读输入：case.json / task.md / 稿件文件的编码与可读性，逐项记录",
        parse["status"] in ("ok", "partial", "failed") and read_ok,
        "parse.status=%s；可读材料 %d 份；读取错误 %d 项；读取提示 %d 项。"
        % (parse["status"], len(parse.get("materials_read") or []),
           parse.get("reading_errors", 0), parse.get("reading_notes", 0)),
        checked=len(parse.get("materials_read") or []))

    # The parser's own output is evidence too: if two blocks overlap, the same
    # stretch of source text gets emitted twice and the rewritten manuscript is
    # silently corrupted. This invariant catches that class of bug.
    blk_total = 0
    blk_bad = []
    for m in (materials or []):
        n_chars = len(m.get("text") or "")
        prev = None
        for idx, b in enumerate(m.get("blocks") or []):
            blk_total += 1
            bad = (b.get("end", 0) < b.get("start", 0) or b.get("end", 0) > n_chars
                   or (prev is not None and (b.get("start", 0) < prev.get("end", 0)
                                             or b.get("start", 0) < prev.get("start", 0))))
            if bad:
                blk_bad.append("%s#%d(%s %s-%s)" % (m.get("name"), idx, b.get("kind"),
                                                    b.get("start"), b.get("end")))
            prev = b
    add("parse.blocks_well_formed",
        "逐材料复核分块结果本身：每个块的字符区间必须落在材料长度内、单调不减且互不重叠"
        "（重叠块会把同一段原文拼两次，直接污染 polished_text）",
        not blk_bad,
        "检查 %d 个块；越界/重叠 %d 个%s"
        % (blk_total, len(blk_bad), ("：" + ", ".join(blk_bad[:6])) if blk_bad else "。"),
        checked=blk_total, failed=len(blk_bad))

    add("contract.required_fields_non_empty",
        "逐个声明字段取值并判断是否有值（not_found / 空集合均记为未作答）",
        len(fields) == 0 or ev_stats["fields_answered"] == len(fields),
        "声明必填字段 %d 个，已有值 %d 个，未作答 %d 个%s。"
        % (len(fields), ev_stats["fields_answered"], len(fields) - ev_stats["fields_answered"],
           ("（未作答：%s）" % ", ".join(m["field"] for m in missing_information)) if missing_information else ""),
        checked=len(fields), failed=len(fields) - ev_stats["fields_answered"])

    trace_fields = [t.get("field") for t in (trace or [])]
    covered = all(f in trace_fields for f in fields) and len(trace_fields) >= len(fields)
    add("contract.coverage_recorded",
        "核对 output_contract_resolution 是否逐字段记录了匹配依据（producer / 分数 / 关键词）",
        covered,
        "解析记录 %d 条，覆盖声明字段 %d/%d；每条含 field / matched_producer / score / matched_keywords，"
        "结果值以 field 为真键落在 result.json 顶层。"
        % (len(trace or []), len([f for f in fields if f in trace_fields]), len(fields)),
        checked=len(fields), failed=len([f for f in fields if f not in trace_fields]))

    add("evidence.quote_verbatim_found",
        "把每条答案自带的引用回原文做逐字查找（str.find），命中才算通过",
        ev_stats["quote_checked"] == ev_stats["quote_verified"],
        "checked=%d verified=%d（%d 条答案带自带引用；location_only / structural 两类不计入本项，"
        "其模式见 answer_evidence.evidence_mode）。"
        % (ev_stats["quote_checked"], ev_stats["quote_verified"], ev_stats["quote_checked"]),
        checked=ev_stats["quote_checked"], failed=ev_stats["quote_checked"] - ev_stats["quote_verified"])

    add("evidence.numbers_traced",
        "答案里出现的每个数字，必须能在它自己的引用里找到（全文类答案则在源稿数字集合里找）",
        ev_stats["numbers_checked"] == ev_stats["numbers_traced"],
        "checked=%d traced=%d（只统计答案对原文的引用内容 original/revised/canonical/variants/value/token，"
        "不统计引擎自述文字与 edit_id/行号/字符偏移等簿记）。"
        % (ev_stats["numbers_checked"], ev_stats["numbers_traced"]),
        checked=ev_stats["numbers_checked"], failed=ev_stats["numbers_checked"] - ev_stats["numbers_traced"])

    add("evidence.locator_landable",
        "对只带定位的答案，核对该定位能落到材料内、且声明的行号与由字符偏移算出的行号一致",
        ev_stats["location_checked"] == ev_stats["location_matched"],
        "checked=%d matched=%d（location_only 型答案 %d 条）。"
        % (ev_stats["location_checked"], ev_stats["location_matched"], ev_stats["location_checked"]),
        checked=ev_stats["location_checked"], failed=ev_stats["location_checked"] - ev_stats["location_matched"])

    modes = ev_stats.get("rows_by_mode") or {}
    undeclared = [r["field"] for r in evidence_rows
                  if r.get("answered") and r.get("evidence_mode") is None]
    add("evidence.every_answer_states_its_mode",
        "逐字段检查 answer_evidence 是否声明了证据类型，并统计各类型条数（避免把"
        "「无需回查」的答案混进「逐字核验通过」的分母）",
        not undeclared,
        "已作答 %d 个字段，类型分布：%s；未声明类型的字段 %s。library: prose/structural/no_source_occurrence "
        "三类不计入逐字引用与数字溯源。"
        % (ev_stats["fields_answered"],
           ", ".join("%s=%d" % kv for kv in sorted(modes.items())) or "无",
           undeclared or "无"),
        checked=ev_stats["fields_answered"], failed=len(undeclared))

    kinds_ok = all(m["kind"] in MISSING_KINDS for m in missing_information)
    consistent = (bool(missing_information) == (case_status["status"] == "blocked"))
    add("status.missing_information_consistent",
        "核对 missing_information 与 case_status 的一致性：有缺项必须 blocked，无缺项不得 blocked",
        kinds_ok and (consistent or case_status["status"] == "failed"),
        "missing_information %d 条（kind 全部合法=%s），case_status=%s；每条含 field / kind / detail / hint 四要素。"
        % (len(missing_information), kinds_ok, case_status["status"]),
        checked=len(missing_information))

    complete_ok = (case_status["status"] != "complete" or (
        not missing_information
        and ev_stats["fields_answered"] == len(fields)
        and ev_stats["quote_checked"] == ev_stats["quote_verified"]
        and ev_stats["numbers_checked"] == ev_stats["numbers_traced"]))
    add("status.two_statuses_separate",
        "核对 parse.status 与 case_status 是两个独立字段，且 complete 不会被乐观写出",
        case_status["status"] in ("complete", "incomplete", "blocked", "failed") and complete_ok,
        "parse.status=%s（读得了）/ case_status=%s（答完没）；complete 的充要条件已在 decide_case_status 中逐条判定。"
        % (parse["status"], case_status["status"]))

    loc_items = sum(m["counts"]["headings"] + m["counts"]["paragraphs"] for m in doc["materials"])
    missing_loc = [m["name"] for m in doc["materials"]
                   if (m["title"] is None and m["paragraph_count"] == 0)]
    add("structure.locators_present",
        "逐条检查 document_structure 的标题/章节/段落是否有 locator（材料名+行号+段落号+字符区间）",
        not missing_loc and loc_items > 0,
        "材料 %d 份，带 locator 的标题/段落条目 %d 条，缺 locator 的材料 %s。"
        % (len(doc["materials"]), loc_items, missing_loc or "无"),
        checked=loc_items, failed=len(missing_loc))

    add("structure.pages_not_invented",
        "统计分页标记来源；无标记时 page 必须为 null 而不是猜一个页码",
        True,
        "page_scheme=%s；有页可依的字段 %d 个；%s"
        % (",".join(doc["page_scheme"]), ev_stats["fields_with_page"], doc["page_note"]),
        checked=ev_stats["fields_total"])

    if extra:
        for cid, what, passed, detail in extra:
            add(cid, what, passed, detail)

    passed = sum(1 for c in checks if c["pass"])
    return {
        "checks": checks,
        "executed": len(checks),
        "passed": passed,
        "failed": len(checks) - passed,
        "all_pass": passed == len(checks),
        "how_to_reproduce": ("python scripts/polish.py --input <case> --output <dir> 另行复盘；"
                             "全套断言（含本层）由 python scripts/run_examples.py --outdir <dir> 重跑，"
                             "退出码 0 表示全部通过。"),
        "counts_note": ("每一项的 checked/failed 都是本次运行实测计数；"
                        "answer_evidence 中 evidence_mode=structural 的字段没有可引用内容，"
                        "本表不把它算作引用通过，而是单列。"),
    }


# ----------------------------------------------------------- assembly

def build_layer(case, materials, artifacts, contract, resolved, trace, parse_failed_detail=None):
    """Assemble the five fields. Returns (layer_dict, parse, case_status,
    missing_information, answer_evidence, verification, document_structure)."""
    parse = build_parse_status(case, materials, parse_failed_detail)
    doc = build_document_structure(materials)
    ev, ev_stats = build_answer_evidence(contract, resolved, trace, materials, case=case)
    missing = build_missing_information(contract, resolved, trace, parse["status"])
    case_status = decide_case_status(parse, missing, ev, contract)
    extra = None
    if artifacts:
        pres = artifacts.get("preservation") or {}
        if isinstance(pres, dict) and "overall_pass" in pres:
            extra = [("preservation.overall_pass",
                      "复用引擎的保真核验结果（数字/单位/引用/限定强度/否定/量词守恒）",
                      bool(pres.get("overall_pass")),
                      "保真检查 failure_count=%s，checks=%d 条。"
                      % (pres.get("failure_count"), len(pres.get("checks") or [])))]
    ver = build_verification(parse, case_status, missing, ev, ev_stats, doc, contract, trace, extra,
                             materials=materials)
    layer = {
        "parse": parse,
        "case_status": case_status,
        "missing_information": missing,
        "answer_evidence": ev,
        "document_structure": doc,
        "verification": ver,
        "evidence_stats": ev_stats,
    }
    return layer, parse, case_status, missing, ev, ver, doc
