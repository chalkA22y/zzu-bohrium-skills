"""pl_engine.py -- guarded, span-local editing engine.

Design contract
---------------
1. No global rewriting: every change is a single regex match inside one
   sentence, with an explicit rule id, an explicit reason, and an exact
   original character span.
2. Every candidate change passes six guards computed on the sentence before
   and after the change:
       protected tokens (citations / figure refs / DOI / URLs / math / LaTeX)
       measurements (numeric value + unit symbol, spacing-insensitive)
       hedges, boosters, negations, quantifiers (multiset equality)
       correlation -> causal upgrade (forbidden)
   A failing guard rejects the change and the rejection is logged.
3. Every change can be reverted: original span + original text are recorded,
   and applying `revert_edits` restores the input byte-for-byte. `polish.py`
   verifies that round-trip at the end of every run.
"""
from __future__ import annotations

import difflib
import json
import os
import re

import pl_util

# ------------------------------------------------------------------ loading

_REFDIR = None


def set_refdir(path):
    global _REFDIR
    _REFDIR = path


def refpath(name):
    return os.path.join(_REFDIR or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references"), name)


def load_json(name):
    with open(refpath(name), "r", encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------- protection

PROTECT_PATTERNS = [
    ("math", re.compile(r"\$\{[^$\n]{1,300}\}|\$[^$\n]{1,300}\$")),
    ("latex_math", re.compile(r"\\\((?:[^\\]|\\.)*?\\\)|\\\[(?:[^\\]|\\.)*?\\\]")),
    ("latex_cmd", re.compile(r"\\[A-Za-z]+\*?(?:\s*\[[^\]]{0,120}\])?(?:\s*\{[^{}]{0,200}\})*")),
    ("code_span", re.compile(r"`[^`\n]{1,300}`")),
    ("cite_bracket", re.compile(r"\[(?:\d{1,4}(?:\s*[-,–]\s*\d{1,4})*)(?:\s*[,;]\s*\d{1,4}(?:\s*[-,–]\s*\d{1,4})*)*\]")),
    ("cite_author_year", re.compile(
        r"\([A-Z][A-Za-z\-'’]+(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z\-'’]+(?:\s+et\s+al\.?)?))?"
        r"\s*,?\s*(?:19|20)\d{2}[a-z]?(?:\s*[,;]\s*(?:19|20)\d{2}[a-z]?)*\)")),
    ("cite_pandoc", re.compile(r"\[@[^\]]{1,160}\]|@[A-Za-z0-9_:.\-]{2,60}")),
    ("figref", re.compile(
        r"(?:Fig(?:ure)?s?|Tables?|Eqs?\.?|Equations?|Sect(?:ion)?s?|Appendix|Supplementary)"
        r"\s*\.?\s*[A-Z]?\d+(?:[.\-–]\d{0,3})*[a-z]?(?:\s*\([a-z]\))?(?:\s*[–\-]\s*\d+)?")),
    ("figref_zh", re.compile(r"(?:图|表|式|附录|章节)\s*[0-9一二三四五六七八九十]{1,3}(?:[.\-–][0-9]{1,3})*")),
    ("doi_url", re.compile(r"https?://[^\s<>\"）)]+|doi:\s*10\.\d{4,9}/[^\s\"，。；]+|10\.\d{4,9}/[A-Za-z0-9.\-_/]+")),
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
]


class Protector:
    """Locates spans that must not be semantically altered."""

    def __init__(self, units):
        self.units = units
        unit_alt = "|".join(sorted((re.escape(u) for u in units), key=len, reverse=True))
        self.measure_re = re.compile(
            r"(?<![\w.])(\d+(?:[.,]\d+)*)\s?(" + unit_alt + r")(?![\w])" if unit_alt else r"(?<![\w.])(\d+(?:[.,]\d+)*)")
        self.number_re = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*")

    def spans(self, text):
        found = []
        for kind, rx in PROTECT_PATTERNS:
            for m in rx.finditer(text):
                if m.end() > m.start():
                    found.append((m.start(), m.end(), kind, m.group(0)))
        found.sort(key=lambda x: (x[0], -(x[1] - x[0])))
        merged = []
        for s, e, kind, tok in found:
            if merged and s < merged[-1][1]:
                if e <= merged[-1][1]:
                    continue
                e = max(e, merged[-1][1])
                kind = merged[-1][2] + "+" + kind
                tok = text[merged[-1][0]:e]
                merged[-1] = (merged[-1][0], e, kind, tok)
            else:
                merged.append((s, e, kind, tok))
        return merged

    def exact_tokens(self, text):
        """Multiset of protected tokens whose identity must not change."""
        out = {}
        for s, e, kind, tok in self.spans(text):
            if kind in ("math", "latex_math"):
                key = (kind, re.sub(r"\s+", "", tok))
            elif kind.startswith("cite") or kind in ("figref", "figref_zh", "doi_url", "email"):
                key = (kind, re.sub(r"\s+", "", tok))
            elif kind == "latex_cmd":
                key = (kind, re.sub(r"\s+", "", tok))
            else:
                key = (kind, re.sub(r"\s+", "", tok))
            out[key] = out.get(key, 0) + 1
        return out

    def measurements(self, text):
        text = text.replace("℃", "°C").replace("℉", "°F").replace("µ", "μ")
        return [(re.sub(r"(?<=\d),(?=\d{3}\b)", "", a), b.replace("µ", "μ")) for a, b in self.measure_re.findall(text)]

    def numbers(self, text):
        return [re.sub(r"(?<=\d),(?=\d{3}\b)", "", n) for n in self.number_re.findall(text)]


# ------------------------------------------------------------- lexicons

class Lexicon:
    def __init__(self, data):
        self.hedges_en = [t for t in data["hedges"]["en"]]
        self.hedges_zh = [t for t in data["hedges"]["zh"]]
        self.boosters_en = data["boosters"]["en"]
        self.boosters_zh = data["boosters"]["zh"]
        self.degree_en = (data.get("degree_adverbs") or {}).get("en", [])
        self.degree_zh = (data.get("degree_adverbs") or {}).get("zh", [])
        self.neg_en = data["negations"]["en"]
        self.neg_zh = data["negations"]["zh"]
        self.quant_en = data["quantifiers"]["en"]
        self.quant_zh = data["quantifiers"]["zh"]
        self.causal_en = data["causal_markers"]["en"]
        self.causal_zh = data["causal_markers"]["zh"]
        self.corr_en = data["correlation_markers"]["en"]
        self.corr_zh = data["correlation_markers"]["zh"]
        self._rx_en = {}
        # Chinese has no word boundaries, so short entries ("非", "不") would be
        # counted inside unrelated words ("非常", "不断"). Longest-match counting
        # plus this exclusion list removes those false positives.
        self.exceptions_zh = data.get("exceptions_zh", [])
        self._zh_sorted = {}

    def _count_en(self, text, words):
        low = text.lower()
        total = 0
        for w in words:
            if " " in w:
                total += low.count(w)
            else:
                total += len(re.findall(r"\b" + re.escape(w) + r"\b", low))
        return total

    def _count_zh(self, text, words, mask=True):
        """Longest-match counting; excluded substrings are masked first."""
        masked = text
        if mask:
            for exc in self.exceptions_zh:
                if exc:
                    masked = masked.replace(exc, "\u3000" * len(exc))
        total = 0
        for w in sorted({w for w in words if w}, key=len, reverse=True):
            if " " in w or len(w) > 1:
                total += masked.count(w)
                masked = masked.replace(w, "\u3000" * len(w))
            else:
                total += masked.count(w)
        return total

    def counts(self, text, lang):
        low = text.lower()
        if lang == "zh":
            return {
                "hedge": self._count_zh(low, self.hedges_zh),
                # degree adverbs are counted WITHOUT the exceptions_zh mask:
                # masking "非常" is exactly what let a rule delete it unnoticed.
                "degree": self._count_zh(low, self.degree_zh, mask=False),
                "booster": self._count_zh(low, self.boosters_zh),
                "negation": self._count_zh(low, self.neg_zh),
                "quantifier": self._count_zh(low, self.quant_zh),
                "causal": self._count_zh(low, self.causal_zh),
                "correlation": self._count_zh(low, self.corr_zh),
            }
        return {
            "hedge": self._count_en(low, self.hedges_en),
            "degree": self._count_en(low, self.degree_en),
            "booster": self._count_en(low, self.boosters_en),
            "negation": self._count_en(low, self.neg_en),
            "quantifier": self._count_en(low, self.quant_en),
            "causal": self._count_en(low, self.causal_en),
            "correlation": self._count_en(low, self.corr_en),
        }

    def hits(self, text, lang):
        """Return explicit matched lexical items with positions (for evidence)."""
        out = []
        low = text.lower()
        table = [("hedge", self.hedges_zh if lang == "zh" else self.hedges_en),
                 ("degree", self.degree_zh if lang == "zh" else self.degree_en),
                 ("booster", self.boosters_zh if lang == "zh" else self.boosters_en),
                 ("negation", self.neg_zh if lang == "zh" else self.neg_en),
                 ("quantifier", self.quant_zh if lang == "zh" else self.quant_en),
                 ("causal", self.causal_zh if lang == "zh" else self.causal_en),
                 ("correlation", self.corr_zh if lang == "zh" else self.corr_en)]

        for cls, words in table:
            for w in words:
                if lang == "zh":
                    start = 0
                    while True:
                        idx = text.find(w, start)
                        if idx < 0:
                            break
                        out.append({"class": cls, "token": w, "start": idx, "end": idx + len(w)})
                        start = idx + 1
                else:
                    for m in re.finditer(r"\b" + re.escape(w) + r"\b", low):
                        out.append({"class": cls, "token": w, "start": m.start(), "end": m.end()})
        out.sort(key=lambda x: x["start"])
        return out


# ------------------------------------------------------------------ rules

class Rule:
    __slots__ = ("id", "category", "category_zh", "rx", "repl", "repl_map", "reason", "risk",
                 "confidence", "profiles", "touch_protected", "language", "enabled", "spec",
                 "guard_relax", "propose_only", "human_action")

    def __init__(self, spec, language):
        self.spec = spec
        self.enabled = spec.get("enabled", True)
        self.guard_relax = spec.get("guard_relax") or {}
        self.id = spec["id"]
        self.category = spec.get("category", "misc")
        self.category_zh = spec.get("category_zh", "其他")
        flags = re.IGNORECASE if spec.get("ignorecase", language == "en") else 0
        self.rx = re.compile(spec["pattern"], flags)
        self.repl = spec.get("repl", "")
        self.repl_map = spec.get("repl_map")
        self.reason = spec.get("reason_zh", "")
        self.risk = spec.get("risk", "medium")
        self.confidence = spec.get("confidence", "medium")
        self.profiles = spec.get("profiles")
        self.touch_protected = bool(spec.get("touch_protected"))
        self.language = language
        # propose_only: the candidate is generated and evaluated by the guards,
        # but never applied. It lands in rejected_edits with the guard's verdict
        # and is escalated to needs_human_confirmation for the author to decide.
        self.propose_only = bool(spec.get("propose_only"))
        self.human_action = spec.get("human_action_zh", "")


def _expand(rule, m, at_sentence_start):
    """Build the replacement text, supporting {n} groups, {mapN} lemmas and \\1 backrefs."""
    if rule.repl_map:
        out = rule.repl
        groups = m.groups() or ()
        for i in range(1, len(groups) + 1):
            g = m.group(i) or ""
            out = out.replace("{%d}" % i, g)
            key = "{map%d}" % i
            if key in out:
                out = out.replace(key, rule.repl_map.get(g.lower(), g))
    elif "{" in rule.repl:
        out = rule.repl
        for i in range(1, len(m.groups() or ()) + 1):
            out = out.replace("{%d}" % i, m.group(i) or "")
    else:
        out = m.expand(rule.repl)
    if at_sentence_start and out and out[0].islower():
        out = out[0].upper() + out[1:]
    return out


def load_rules(profile):
    rules = []
    for name, lang in (("rules_en.json", "en"), ("rules_zh.json", "zh")):
        data = load_json(name)
        for spec in data.get("rules", []):
            if spec.get("enabled") is False:
                continue
            profs = spec.get("profiles")
            if profs and profile not in profs:
                continue
            rules.append(Rule(spec, lang))
    return rules


# ------------------------------------------------------------ guard logic

GUARD_KEYS_STRICT = ("negation", "quantifier")


class Guards:
    def __init__(self, protector, lexicon):
        self.p = protector
        self.lex = lexicon

    def check(self, before, after, lang, relax=None):
        """Return (ok, reason_or_None, detail dict).

        Conservation policy (symmetric by design -- the task forbids both
        strengthening AND weakening a claim):
          * negation / quantifier counts must be identical;
          * hedge, degree-adverb and booster counts must all be identical:
            "删掉一个'非常'" and "加进一个'显著'" are the same kind of damage;
          * correlation must never be upgraded to causation.

        `relax` is an explicit, rule-declared exception (e.g. a redundant pair
        "大约…左右" collapsing to "约…"): it is only honoured for the key it
        names, only while the sentence still keeps a hedge, and every use is
        recorded on the edit and surfaced in the preservation report.
        """
        relax = relax or {}
        detail = {}
        relaxed_keys = []
        t0 = self.p.exact_tokens(before)
        t1 = self.p.exact_tokens(after)
        if t0 != t1:
            detail["protected_tokens"] = {"before": _tok_summary(t0), "after": _tok_summary(t1)}
            return False, "protected_token_changed", detail
        m0 = self.p.measurements(before)
        m1 = self.p.measurements(after)
        if m0 != m1:
            detail["measurements"] = {"before": m0, "after": m1}
            return False, "measurement_changed", detail
        c0 = self.lex.counts(before, lang)
        c1 = self.lex.counts(after, lang)
        for k in GUARD_KEYS_STRICT:
            if c0[k] != c1[k]:
                detail[k] = {"before": c0[k], "after": c1[k]}
                return False, "%s_count_changed" % k, detail
        if c1["hedge"] != c0["hedge"]:
            if (c1["hedge"] < c0["hedge"] and relax.get("hedge") == "allow_if_nonzero"
                    and c1["hedge"] >= 1):
                relaxed_keys.append("hedge")
                detail["hedge"] = {"before": c0["hedge"], "after": c1["hedge"],
                                   "relaxation": "rule-declared: 冗余双重约数合并，句内仍保留限定词"}
            else:
                detail["hedge"] = {"before": c0["hedge"], "after": c1["hedge"]}
                return False, ("hedge_weakened" if c1["hedge"] < c0["hedge"] else "hedge_added"), detail
        if c1["degree"] != c0["degree"]:
            detail["degree"] = {"before": c0["degree"], "after": c1["degree"],
                                "matched_before": [h["token"] for h in self.lex.hits(before, lang)
                                                   if h["class"] == "degree"]}
            return False, "degree_strength_changed", detail
        if c1["booster"] != c0["booster"]:
            if (c1["booster"] > c0["booster"] and relax.get("booster") == "allow_if_removed_booster_present"
                    and c0["booster"] >= 1):
                relaxed_keys.append("booster")
            else:
                detail["booster"] = {"before": c0["booster"], "after": c1["booster"]}
                return False, ("booster_strengthened" if c1["booster"] > c0["booster"]
                               else "booster_weakened"), detail
        if c1["causal"] > c0["causal"] and c1["correlation"] >= c0["correlation"]:
            detail["causal_upgrade"] = {"before": c0, "after": c1}
            return False, "correlation_to_causal_upgrade", detail
        if relaxed_keys:
            detail["guard_relax_applied"] = relaxed_keys
        return True, None, detail


def _tok_summary(tokens):
    pairs = sorted((k[0], k[1]) for k in tokens)
    return ["%s:%s" % (a, b) for a, b in pairs]


# ----------------------------------------------------------- apply on one sentence

def apply_rules(sentence, rules, guards, lang, ctx=None):
    """Apply rules to one sentence.

    Returns dict(polished, applied[], rejected[], working_map)
      applied entry: rule_id, category, category_zh, reason, risk, confidence,
                     orig_span(relative to sentence), original, revised, working_span
    """
    working = sentence
    # map[i] = index in the ORIGINAL sentence that working char i came from
    wmap = list(range(len(working)))
    applied = []
    rejected = []
    ctx = ctx or {}

    for rule in rules:
        if rule.language != lang and not (lang == "mixed" and rule.language == "en"):
            continue
        pos = 0
        guard_rounds = 0
        while pos <= len(working):
            m = rule.rx.search(working, pos)
            if not m:
                break
            if m.start() == m.end():
                pos = m.end() + 1
                continue
            orig_s = wmap[m.start()] if m.start() < len(wmap) else len(sentence)
            orig_e = (wmap[m.end() - 1] + 1) if (m.end() - 1) < len(wmap) else orig_s

            start, end = m.start(), m.end()
            replacement = _expand(rule, m, start == 0)
            # deleting a sentence-initial phrase: absorb and re-capitalise the
            # following letter so the sentence still starts with a capital and
            # the whole change stays ONE non-overlapping edit.
            if replacement == "" and start == 0 and end < len(working) and working[end].islower():
                replacement = working[end].upper()
                end = end + 1
                orig_e = (wmap[end - 1] + 1) if (end - 1) < len(wmap) else orig_e

            replacement = _tidy_repl(replacement, working[end] if end < len(working) else "")

            touch = _protected_overlap(guards.p, sentence, orig_s, orig_e)
            if touch and not rule.touch_protected:
                rejected.append({
                    "rule_id": rule.id, "reason": "would_edit_protected_span",
                    "protected": touch, "orig_span": [orig_s, orig_e],
                    "matched": sentence[orig_s:orig_e][:160],
                })
                pos = m.end()
                continue

            candidate = working[:start] + replacement + working[end:]
            if candidate == working:  # no-op rule hit: never record it as an edit
                pos = m.end()
                continue
            ok, why, detail = guards.check(sentence, candidate, lang, relax=rule.guard_relax)
            if rule.propose_only:
                # Two-channel design: the rewriting channel refuses, the review
                # channel reports. The refusal is evidence, not a silent skip.
                rejected.append({
                    "rule_id": rule.id,
                    "reason": why or "declared_propose_only",
                    "detail": detail,
                    "orig_span": [orig_s, orig_e],
                    "matched": sentence[orig_s:orig_e][:160],
                    "candidate": replacement[:160],
                    "propose_only": True,
                    "escalate": True,
                    "human_action": rule.human_action or rule.reason,
                })
                pos = m.end()
                continue
            if not ok:
                rejected.append({
                    "rule_id": rule.id, "reason": why, "detail": detail,
                    "orig_span": [orig_s, orig_e], "matched": sentence[orig_s:orig_e][:160],
                    "candidate": replacement[:160],
                })
                pos = m.end()
                continue

            applied.append({
                "rule_id": rule.id,
                "category": rule.category,
                "category_zh": rule.category_zh,
                "reason": rule.reason,
                "risk": rule.risk,
                "confidence": rule.confidence,
                "orig_span": [orig_s, orig_e],
                "original": sentence[orig_s:orig_e],
                "revised": replacement,
                "working_span": [start, start + len(replacement)],
            })
            if detail.get("guard_relax_applied"):
                applied[-1]["guard_relax_applied"] = detail["guard_relax_applied"]
                applied[-1]["guard_relax_detail"] = {
                    k: detail[k] for k in detail["guard_relax_applied"] if k in detail}
            working = candidate
            wmap = wmap[:start] + [orig_s] * len(replacement) + wmap[end:]
            pos = start + len(replacement)
            guard_rounds += 1
            if guard_rounds > 200:
                break

    return {"polished": working, "applied": applied, "rejected": rejected, "wmap": wmap}


_TRAIL_NOSPACE = set("，。；：、！？）】」』”’》,.;:!?)]}")


def _tidy_repl(replacement, nxt):
    """Drop a replacement's trailing space when Chinese punctuation / a CJK
    character follows, or at end of text. `约 12% 左右` → `约 12%` + `。`
    must not leave `约 12% 。` behind."""
    if replacement and replacement[-1] in " \t":
        if not nxt or nxt in _TRAIL_NOSPACE or ("\u4e00" <= nxt <= "\u9fff"):
            return replacement.rstrip(" \t")
    return replacement


def _protected_overlap(protector, text, s, e):
    for ps, pe, kind, tok in protector.spans(text):
        if ps < e and s < pe:
            return {"kind": kind, "token": tok[:120], "span": [ps, pe]}
    return None


# ------------------------------------------------------ terminology pass

SPELL_RX_CACHE = {}


def normalize_terminology(paragraph, groups, guards, lang, ctx=None):
    """Normalize intra-document terminology variants to the majority/canonical form.

    groups: list of dict(kind, canonical, variants, decision, basis)
    Applied one variant form at a time with the same guards; each accepted
    replacement is returned as an edit with category 'terminology'.
    """
    working = paragraph
    wmap = list(range(len(working)))
    applied = []
    rejected = []
    for g in groups:
        if not g.get("enforce"):
            continue
        canonical = g["canonical"]
        for variant in g.get("variants", []):
            if variant == canonical:
                continue
            rx = _variant_rx(variant, lang)
            pos = 0
            while True:
                m = rx.search(working, pos)
                if not m:
                    break
                orig_s = wmap[m.start()] if m.start() < len(wmap) else len(working)
                orig_e = (wmap[m.end() - 1] + 1) if (m.end() - 1) < len(wmap) else orig_s
                touch = _protected_overlap(guards.p, paragraph, orig_s, orig_e)
                if touch:
                    rejected.append({"rule_id": "TERM_%s" % g.get("group_id", "?"),
                                     "reason": "would_edit_protected_span", "match": m.group(0)[:80]})
                    pos = m.end()
                    continue
                replacement = _match_case(m.group(0), canonical)
                if replacement == m.group(0):
                    pos = m.end()
                    continue
                candidate = working[:m.start()] + replacement + working[m.end():]
                ok, why, detail = guards.check(paragraph, candidate, lang)
                if not ok:
                    rejected.append({"rule_id": "TERM_%s" % g.get("group_id", "?"), "reason": why, "detail": detail})
                    pos = m.end()
                    continue
                applied.append({
                    "rule_id": "TERM_%s" % g.get("group_id", canonical),
                    "category": "terminology",
                    "category_zh": "术语一致性",
                    "reason": "全篇统一为「%s」：原文存在 %s 与 %s 混用，按出现频次/术语表判定规范形式。" % (
                        canonical, m.group(0), canonical),
                    "risk": "low",
                    "confidence": "high",
                    "orig_span": [orig_s, orig_e],
                    "original": m.group(0),
                    "revised": replacement,
                    "working_span": [m.start(), m.start() + len(replacement)],
                })
                working = candidate
                wmap = wmap[:m.start()] + [orig_s] * len(replacement) + wmap[m.end():]
                pos = m.start() + len(replacement)
    return {"polished": working, "applied": applied, "rejected": rejected, "wmap": wmap}


def _variant_rx(variant, lang):
    key = (variant, lang)
    if key in SPELL_RX_CACHE:
        return SPELL_RX_CACHE[key]
    if re.match(r"^[A-Za-z][A-Za-z\-' ]*$", variant):
        parts = [re.escape(p) for p in variant.split(" ")]
        rx = re.compile(r"\b" + r"[ \-]".join(parts) + r"\b", re.IGNORECASE)
    else:
        rx = re.compile(re.escape(variant))
    SPELL_RX_CACHE[key] = rx
    return rx


def _match_case(original, canonical):
    """Preserve the original capitalisation shape where possible."""
    if original.isupper() and len(original) > 1:
        return canonical.upper()
    if original[:1].isupper() and canonical[:1].islower():
        return canonical[:1].upper() + canonical[1:]
    if original[:1].islower() and canonical[:1].isupper():
        return canonical[:1].lower() + canonical[1:]
    return canonical


# --------------------------------------------------- bracket-style pass

ASCII_PAIR_RX = re.compile(r"\(([^()\n]{0,38})\)")
FULL_PAIR_RX = re.compile(r"（([^（）\n]{0,38})）")
_CJKISH = "，。；：、！？（）【】「」『』“”‘’…—"


def _is_cjkish(ch):
    return ch in _CJKISH or ("\u4e00" <= ch <= "\u9fff")


def bracket_style_target(segment, lang):
    """Which parenthesis style a sentence should use.

    The decision is made ONCE per sentence and then applied to every bracket
    pair in that sentence. That is the whole point: converting only the pair
    whose left neighbour happens to be a Han character is what produced
    "其中（a） 为训练曲线，(b) 为混淆矩阵" -- half full-width, half ASCII,
    i.e. worse than the input.
    """
    if lang == "zh":
        return "fullwidth"
    if pl_util.cjk_ratio(segment) >= 0.25:
        return "fullwidth"
    return "ascii"


def normalize_bracket_style(paragraph, guards, lang, ctx=None):
    """Unify parenthesis style inside each sentence of one editable paragraph.

    Applied to a sentence only when it already contains a bracket pair: a
    sentence with no parentheses is left alone (so no bracket is ever added).
    Spaces that separate a converted full-width bracket from CJK neighbours are
    absorbed into the same edit, so "其中 (a) 为" becomes "其中（a）为" instead
    of leaving a stray space behind.
    """
    working = paragraph
    wmap = list(range(len(working)))
    applied = []
    rejected = []
    sent_spans = pl_util.split_sentences(paragraph)
    if not sent_spans:
        return {"polished": working, "applied": applied, "rejected": rejected, "wmap": wmap}
    targets = [(a, b, bracket_style_target(paragraph[a:b], lang)) for a, b in sent_spans]

    def target_of(orig_i):
        for a, b, t in targets:
            if a <= orig_i < b:
                return t
        return None

    pos = 0
    while pos <= len(working):
        m_ascii = ASCII_PAIR_RX.search(working, pos)
        m_full = FULL_PAIR_RX.search(working, pos)
        cands = [x for x in (m_ascii, m_full) if x]
        if not cands:
            break
        m = min(cands, key=lambda x: x.start())
        orig_s = wmap[m.start()] if m.start() < len(wmap) else len(working)
        orig_e = (wmap[m.end() - 1] + 1) if (m.end() - 1) < len(wmap) else orig_s
        target = target_of(orig_s)
        is_ascii = m.re is ASCII_PAIR_RX
        want_ascii = (target == "ascii")
        if target is None or is_ascii == want_ascii:
            pos = m.end()
            continue

        s, e = m.start(), m.end()
        if want_ascii:  # full-width -> ASCII: never touch spacing
            inner = m.group(1)
            replacement = "(" + inner + ")"
            reason = "该句无汉字/中文标点主导，统一为半角括注，与前文风格一致。"
        else:  # ASCII -> full-width: absorb separating spaces
            inner = m.group(1)
            while s > 0 and working[s - 1] in " \t" and s - 1 > 0 and _is_cjkish(working[s - 2]):
                s -= 1
            while e < len(working) and working[e] in " \t" and e + 1 < len(working) and _is_cjkish(working[e + 1]):
                e += 1
            replacement = "（" + inner + "）"
            reason = "中文句子统一使用全角括注：该句括号一律全角，并去掉括注两侧多余空格。"
        orig_s = wmap[s] if s < len(wmap) else orig_s
        orig_e = (wmap[e - 1] + 1) if (e - 1) < len(wmap) else orig_e

        touch = _protected_overlap(guards.p, paragraph, orig_s, orig_e)
        if touch:
            rejected.append({
                "rule_id": "ZH_BRACKET_STYLE",
                "reason": "would_edit_protected_span",
                "protected": touch,
                "orig_span": [orig_s, orig_e],
                "matched": paragraph[orig_s:orig_e][:160],
                "note": "括号内是受保护片段（引用/图表/公式等）：改风格会改变其标识，一律不改。",
            })
            pos = m.end()
            continue
        candidate = working[:s] + replacement + working[e:]
        if candidate == working:
            pos = m.end()
            continue
        ok, why, detail = guards.check(paragraph, candidate, lang)
        if not ok:
            rejected.append({"rule_id": "ZH_BRACKET_STYLE" if not want_ascii else "EN_BRACKET_STYLE",
                             "reason": why, "detail": detail,
                             "orig_span": [orig_s, orig_e], "matched": paragraph[orig_s:orig_e][:160]})
            pos = m.end()
            continue
        applied.append({
            "rule_id": "ZH_BRACKET_STYLE" if not want_ascii else "EN_BRACKET_STYLE",
            "category": "punctuation",
            "category_zh": "标点",
            "reason": reason,
            "risk": "low",
            "confidence": "high",
            "orig_span": [orig_s, orig_e],
            "original": paragraph[orig_s:orig_e],
            "revised": replacement,
        })
        working = candidate
        wmap = wmap[:s] + [orig_s] * len(replacement) + wmap[e:]
        pos = s + len(replacement)
    return {"polished": working, "applied": applied, "rejected": rejected, "wmap": wmap}


def bracket_style_mixes(text):
    """Sentences that mix ASCII and full-width bracket styles (the D2 defect)."""
    out = []
    for a, b in pl_util.split_sentences(text):
        seg = text[a:b]
        if ASCII_PAIR_RX.search(seg) and FULL_PAIR_RX.search(seg):
            out.append({"sentence": seg.strip()[:160], "char_span": [a, b]})
    return out



# --------------------------------------------------------------- verifying

def verify_spans(original_text, edits, material):
    """Every edit must point at the exact original text it claims to replace."""
    bad = []
    for ed in edits:
        if ed["material"] != material:
            continue
        s, e = ed["orig_span"]
        got = original_text[s:e]
        if got != ed["original"]:
            bad.append({"edit_id": ed.get("edit_id"), "span": [s, e],
                        "expected": ed["original"][:120], "found": got[:120]})
    return bad


# ---------------------------------------------------------------- diffing

def diff_ops(before, after):
    """Character-level opcodes for change reports."""
    sm = difflib.SequenceMatcher(None, before, after, autojunk=False)
    ops = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        ops.append({"op": tag, "before": [i1, i2], "after": [j1, j2],
                    "before_text": before[i1:i2][:200], "after_text": after[j1:j2][:200]})
    return ops
