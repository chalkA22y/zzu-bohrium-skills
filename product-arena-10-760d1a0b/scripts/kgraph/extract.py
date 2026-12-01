"""Span-anchored entity and relation extraction.

Design contract:
* An entity mention is only emitted when its surface string literally occurs in
  the paragraph text.  No world knowledge is injected.
* A relation edge is only emitted when a sentence contains an explicit relation
  cue (verb / comparative / support / contradiction phrase) AND both endpoints
  were found as genuine mentions in that same sentence.  Plain co-occurrence is
  never turned into an edge.
* Every mention / edge carries source_id, paragraph_id and a verbatim quote.
"""

from __future__ import annotations

import hashlib
import re

from . import lexicon


def _hash(text: str, n: int = 12) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:n]


def norm_key(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"[\u2010-\u2015]", "-", text)
    text = re.sub(r"[^a-z0-9\u4e00-\u9fff+\- ]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def split_sentences(text: str):
    """Return (start, end, sentence) with offsets into ``text``."""
    if not text:
        return []
    spans = []
    start = 0
    for match in re.finditer(r"(?<=[.!?])\s+(?=[A-Z0-9(])", text):
        end = match.start()
        sent = text[start:end].strip()
        if sent:
            lead = len(text[start:end]) - len(text[start:end].lstrip())
            spans.append((start + lead, end, sent))
        start = match.end()
    tail = text[start:].strip()
    if tail:
        lead = len(text[start:]) - len(text[start:].lstrip())
        spans.append((start + lead, len(text), tail))
    return spans


def _quote(sentence: str, limit: int = 320) -> str:
    sentence = sentence.strip()
    if len(sentence) <= limit:
        return sentence
    return sentence[: limit - 1].rstrip() + "\u2026"


_CITATION_RE = re.compile(
    r"(?:\[[0-9,;\s\u2013\u2014\-]+\]|"
    r"\bet al\.?|"
    r"\((?:[A-Z][A-Za-z\-]+(?:\s+(?:and|&)\s+[A-Z][A-Za-z\-]+)?(?:\s+et al\.?)?)"
    r",?\s*\d{4}[a-z]?\))"
)


def _attribution(sentence: str) -> str:
    """Distinguish an author's own statement from a reported/third-party claim."""
    if re.search(r"\b(?:we|our|us)\b", sentence or "", re.IGNORECASE):
        return "author_self"
    if _CITATION_RE.search(sentence or ""):
        return "reported_by_other"
    return "paper_statement"


_PASSIVE_CUE_RE = re.compile(
    r"\b(?:is|are|was|were|be|been|being|am)\s+"
    r"(?:\w+(?:ed|en)|known|shown|found|made|built|given|taken)\s*$",
    re.IGNORECASE,
)
# Only swap for relations whose cue's semantic agent is normally expressed by
# "by <agent>" in a passive sentence.  USES / BASED_ON / USED_FOR / EVALUATES_WITH
# are left in surface order to avoid inventing an agent that the text omits.
_SWAP_ON_PASSIVE = {"OUTPERFORMS", "SUPPORTS", "CONTRADICTS", "PROPOSES", "ACHIEVES"}

# A negated cue ("did not outperform", "failed to improve") must not be emitted
# as a positive relation; "not only" is an additive construction, not a negation.
_NEGATION_RE = re.compile(
    r"\b(?:not|never|no|neither|nor|without|fail(?:s|ed)?\s+to|unable\s+to|"
    r"did\s+not|does\s+not|do\s+not|isn'?t|aren'?t|wasn'?t|weren'?t|"
    r"cannot|can'?t|could\s+not|couldn'?t)\b",
    re.IGNORECASE,
)
_NOT_ONLY_RE = re.compile(r"\bnot\s+only\b", re.IGNORECASE)


def _find_surface(text: str, surface: str):
    pattern = r"(?<![A-Za-z0-9])" + re.escape(surface) + r"(?![A-Za-z0-9])"
    for m in re.finditer(pattern, text, re.IGNORECASE):
        yield m.start(), m.end(), m.group(0)


def _type_from_expansion(expansion: str, default="CONCEPT"):
    low = expansion.lower()
    for typ, cues in lexicon.TYPE_CUES.items():
        for cue in cues:
            if re.search(r"(?<![a-z])" + re.escape(cue) + r"(?![a-z])", low):
                return typ
    return default


def _clean_expansion(expansion: str) -> str:
    """Reduce a parenthetical expansion captured with leading clause noise."""
    exp = (expansion or "").strip().strip(",;:")
    # "the supervised learner was machine learning" -> "machine learning"
    exp = re.split(
        r"\b(?:was|were|is|are|denotes?|denoted|means?|meant|called|named|"
        r"refers to|stands for|represents|termed|known as|"
        r"us(?:e|es|ed|ing)|employ(?:s|ed|ing)?|propos(?:e|es|ed|ing)|"
        r"present(?:s|ed|ing)?|introduc(?:e|es|ed|ing)|develop(?:s|ed|ing)?|"
        r"appl(?:y|ies|ied|ying)|describ(?:e|es|ed|ing)|report(?:s|ed|ing)?|"
        r"adopt(?:s|ed|ing)?|construct(?:s|ed|ing)?|implement(?:s|ed|ing)?)\b",
        exp, flags=re.IGNORECASE)[-1].strip()
    exp = re.sub(
        r"^(?:(?:compared\s+(?:with|to)|such\s+as|as\s+well\s+as|"
        r"together\s+with|along\s+with|we|our|they|this|these|the authors?|"
        r"the|a|an|and|or|with|by|of|in|for)\s+)+",
        "", exp, flags=re.IGNORECASE).strip()
    exp = exp.strip(",;:")
    words = exp.split()
    if len(words) > 8:
        exp = " ".join(words[-6:])
    return exp


_PROPER_RE = re.compile(r"\b[A-Z][A-Za-z0-9\-]*[A-Z][A-Za-z0-9\-]*\b")
_ALLCAPS_RE = re.compile(r"\b[A-Z][A-Z0-9\-]{1,11}\b")
_PROPER_STOP = {
    "us", "usa", "uk", "eu", "doi", "pdf", "xml", "jats", "cc0", "ai", "ii",
    "iii", "iv", "id", "ids", "http", "https", "fig", "table", "eq", "ref",
    "mm", "nm", "cm", "kg", "mg", "ml", "gpu", "cpu", "api", "json", "csv",
}

def build_lexicon(extra=None):
    """Return {surface_lower: (TYPE, canonical)} sorted by surface length desc."""
    table = {}
    for surface, canonical in lexicon.METHODS.items():
        table[surface] = ("METHOD", canonical)
    for surface, canonical in lexicon.MATERIALS.items():
        table[surface] = ("MATERIAL", canonical)
    for surface, canonical in lexicon.TASKS.items():
        table[surface] = ("TASK", canonical)
    for surface, canonical in lexicon.METRICS.items():
        table[surface] = ("METRIC", canonical)
    if isinstance(extra, dict):
        for typ, entries in extra.items():
            typ = str(typ).upper()
            if typ not in ("METHOD", "MATERIAL", "TASK", "METRIC", "DATASET",
                           "RESEARCHER", "CONCEPT", "CONCLUSION"):
                continue
            if isinstance(entries, dict):
                for surface, canonical in entries.items():
                    table[str(surface).lower()] = (typ, str(canonical))
            elif isinstance(entries, list):
                for surface in entries:
                    table[str(surface).lower()] = (typ, str(surface))
    elif isinstance(extra, list):
        for item in extra:
            if isinstance(item, dict) and item.get("surface"):
                typ = str(item.get("type", "CONCEPT")).upper()
                canon = item.get("canonical") or item["surface"]
                table[str(item["surface"]).lower()] = (typ, str(canon))
    return dict(sorted(table.items(), key=lambda kv: len(kv[0]), reverse=True))


class PaperExtractor:
    def __init__(self, paper, lexicon_table):
        self.paper = paper
        self.lex = lexicon_table
        self.paper_id = paper["paper_id"]
        self.source_id = paper["source_id"]
        self.aliases = []          # (abbr, expansion, type, paragraph_id, quote)
        self.mentions = []         # dicts
        self.conclusions = []
        self.edges = []
        self.negated = []
        self._seen_node_mentions = set()
        self._seen_edges = set()
        self._seen_negated = set()

    # ---------------------------------------------------------------- mentions
    def _add_mention(self, *, typ, surface, canonical, start, end, para, sentence,
                     via, value=None):
        key = (typ, norm_key(canonical), para["paragraph_id"], start, end)
        if key in self._seen_node_mentions:
            return
        self._seen_node_mentions.add(key)
        self.mentions.append({
            "type": typ,
            "surface": surface,
            "canonical": canonical,
            "canonical_key": norm_key(canonical) or norm_key(surface),
            "start": start,
            "end": end,
            "paragraph_id": para["paragraph_id"],
            "id_source": para.get("id_source", "source"),
            "section": para.get("section", ""),
            "sentence": sentence,
            "via": via,
            "value": value,
            "paper_id": self.paper_id,
            "source_id": self.source_id,
        })

    def _lexicon_mentions(self, para):
        text = para["text"]
        taken = []
        for surface_lower, (typ, canonical) in self.lex.items():
            surface = surface_lower
            for start, end, actual in _find_surface(text, surface):
                if any(not (end <= s or start >= e) for s, e in taken):
                    continue
                taken.append((start, end))
                sent = self._sentence_at(text, start, end)
                self._add_mention(
                    typ=typ, surface=actual, canonical=canonical,
                    start=start, end=end, para=para, sentence=sent, via="lexicon")

    def _sentence_at(self, text, start, end):
        for s, e, sent in split_sentences(text):
            if s <= start and end <= e:
                return sent
        return text[max(0, start - 80): min(len(text), end + 80)]

    def _abbreviation_mentions(self, para):
        text = para["text"]
        for regex in lexicon.ABBREV_DEF_RES:
            for m in regex.finditer(text):
                first, second = m.group(1).strip(), m.group(2).strip()
                # Decide which is the abbreviation by casing / length.
                if first.isupper() or (len(first) <= 8 and first.upper() == first):
                    abbr, expansion = first, second
                else:
                    abbr, expansion = second, first
                expansion = _clean_expansion(expansion)
                if len(expansion.split()) < 1 or len(abbr) < 2:
                    continue
                typ = _type_from_expansion(expansion)
                canon = norm_key(expansion)
                if not canon:
                    continue
                sent = self._sentence_at(text, m.start(), m.end())
                self.aliases.append({
                    "abbreviation": abbr,
                    "expansion": expansion,
                    "type": typ,
                    "paragraph_id": para["paragraph_id"],
                    "quote": _quote(sent),
                    "paper_id": self.paper_id,
                    "source_id": self.source_id,
                })
                # expansion mention
                for s, e, actual in _find_surface(text, expansion):
                    self._add_mention(
                        typ=typ, surface=actual, canonical=expansion, start=s, end=e,
                        para=para, sentence=self._sentence_at(text, s, e),
                        via="abbreviation_definition")
                    break
                # abbreviation occurrences
                for s, e, actual in _find_surface(text, abbr):
                    self._add_mention(
                        typ=typ, surface=actual, canonical=expansion, start=s, end=e,
                        para=para, sentence=self._sentence_at(text, s, e),
                        via="abbreviation_use")
        return

    def _formula_mentions(self, para):
        text = para["text"]
        for m in lexicon.CHEM_FORMULA_RE.finditer(text):
            formula = m.group(0)
            if not re.search(r"\d", formula):
                continue
            groups = re.findall(r"[A-Z][a-z]?", formula)
            if len(groups) < 2:
                continue
            if len(formula) > 24:
                continue
            self._add_mention(
                typ="MATERIAL", surface=formula, canonical=formula,
                start=m.start(), end=m.end(), para=para,
                sentence=self._sentence_at(text, m.start(), m.end()),
                via="chemical_formula")

    def _phrase_mentions(self, para):
        """Capitalised technical noun phrases ending in a type cue word."""
        text = para["text"]
        cue_map = {
            "classifier": "METHOD", "model": "METHOD", "network": "METHOD",
            "method": "METHOD", "approach": "METHOD", "algorithm": "METHOD",
            "technique": "METHOD", "assay": "METHOD", "framework": "METHOD",
            "pipeline": "METHOD", "protocol": "METHOD",
            "dataset": "DATASET", "benchmark": "DATASET",
        }
        pattern = re.compile(
            r"\b([A-Z][A-Za-z0-9\-]+(?:\s+[A-Za-z0-9][A-Za-z0-9\-]+){0,3})\s+"
            r"(classifier|model|network|method|approach|algorithm|technique|assay|"
            r"framework|pipeline|protocol|dataset|benchmark)\b")
        for m in pattern.finditer(text):
            raw = m.group(1)
            words = raw.split()
            while words and words[0].lower() in self._PHRASE_STOP:
                words = words[1:]
            if not words:
                continue
            remain = " ".join(words)
            rel = raw.rfind(remain)
            start = m.start(1) + (rel if rel >= 0 else 0)
            phrase = (remain + " " + m.group(2)).strip()
            typ = cue_map[m.group(2).lower()]
            self._add_mention(
                typ=typ, surface=text[start:m.end()], canonical=phrase,
                start=start, end=m.end(), para=para,
                sentence=self._sentence_at(text, start, m.end()),
                via="capitalised_phrase")

    def _proper_name_mentions(self, para):
        """CamelCase / acronym tokens that are real spans (e.g. DesalNet).

        Every occurrence is recorded (deduplicated by span), so an entity that is
        mentioned in more than one sentence can carry relations from all of them.
        """
        text = para["text"]
        for regex, require_digit_false in ((_PROPER_RE, False), (_ALLCAPS_RE, False)):
            for m in regex.finditer(text):
                surface = m.group(0)
                key = norm_key(surface)
                if key in _PROPER_STOP:
                    continue
                if len(surface) < 3:
                    continue
                if key in self.lex:  # already handled by lexicon
                    continue
                after = text[m.end(): min(len(text), m.end() + 70)].lower()
                before = text[max(0, m.start() - 40): m.start()].lower()
                sentence = self._sentence_at(text, m.start(), m.end())
                if re.match(r"\s*(?:dataset|benchmark|corpus)\b", after):
                    typ = "DATASET"
                elif re.match(r"\s*(?:model|classifier|network|method|approach|"
                              r"algorithm|tool|framework|software|system)\b", after):
                    typ = "METHOD"
                elif re.match(r"\s*(?:material|sample|membrane|particle|"
                              r"crystal|compound|alloy)\b", after):
                    typ = "MATERIAL"
                elif re.search(r"\b(?:us(?:e|ed|ing)|employ(?:ed|ing)?|"
                               r"propos(?:e|ed)|present(?:ed)?|introduc(?:e|ed)|"
                               r"develop(?:ed)?|apply|applied)\b", sentence, re.IGNORECASE):
                    typ = "METHOD"
                elif re.search(r"\b(?:material|membrane|particle|crystal|"
                               r"compound|alloy)\b", before):
                    typ = "MATERIAL"
                else:
                    typ = "CONCEPT"
                self._add_mention(
                    typ=typ, surface=surface, canonical=surface,
                    start=m.start(), end=m.end(), para=para,
                    sentence=self._sentence_at(text, m.start(), m.end()),
                    via="proper_name")

    def _acronym_inference(self):
        """Map an undefined all-caps token to a unique same-paper full name.

        Example: if the paper mentions "support vector machine" and later uses
        "SVM" without a parenthetical definition, and no other mention shares the
        initials SVM, add SVM as an alias of that entity.  Ambiguous initials are
        left alone.
        """
        initials = {}
        for m in self.mentions:
            words = re.findall(r"[A-Za-z0-9]+", m.get("canonical") or "")
            if len(words) < 2:
                continue
            ini = "".join(w[0] for w in words).upper()
            if not (2 <= len(ini) <= 8):
                continue
            initials.setdefault(ini, set()).add((m["type"], m["canonical"]))
        if not initials:
            return
        existing = {norm_key(m["surface"]) for m in self.mentions}
        for para in self.paper.get("paragraphs", []):
            text = para["text"]
            for match in _ALLCAPS_RE.finditer(text):
                token = match.group(0)
                key = norm_key(token)
                if key in existing or key in self.lex or key in _PROPER_STOP:
                    continue
                candidates = initials.get(token.upper())
                if not candidates or len(candidates) != 1:
                    continue
                typ, canon = next(iter(candidates))
                self._add_mention(
                    typ=typ, surface=token, canonical=canon,
                    start=match.start(), end=match.end(), para=para,
                    sentence=self._sentence_at(text, match.start(), match.end()),
                    via="acronym_inference")
                self.aliases.append({
                    "abbreviation": token, "expansion": canon, "type": typ,
                    "paragraph_id": para["paragraph_id"],
                    "quote": _quote(self._sentence_at(text, match.start(), match.end())),
                    "paper_id": self.paper_id, "source_id": self.source_id,
                })
                existing.add(key)

    def _propagate_defined_aliases(self):
        """Apply a paper's own abbreviation definition to its later occurrences.

        If a paper defines exactly one expansion for an abbreviation, every later
        occurrence of that abbreviation is recorded as a mention of the same
        entity, so relations in later paragraphs are not lost.  Abbreviations with
        conflicting expansions in the same paper are left alone.
        """
        by_abbr = {}
        for a in self.aliases:
            ab = norm_key(a.get("abbreviation") or "")
            if not ab:
                continue
            by_abbr.setdefault(ab, set()).add(
                (a.get("type", "CONCEPT"), norm_key(a.get("expansion") or ""),
                 a.get("expansion") or ""))
        for ab, info in by_abbr.items():
            expansions = {(t, cn) for (t, cn, _) in info}
            if len(expansions) != 1:
                continue
            typ, canon_norm = next(iter(expansions))
            expansion = next(e for (t, cn, e) in info if t == typ and cn == canon_norm)
            pattern = re.compile(
                r"(?<![A-Za-z0-9])" + re.escape(ab) + r"(?![A-Za-z0-9])", re.IGNORECASE)
            for para in self.paper.get("paragraphs", []):
                text = para["text"]
                for m in pattern.finditer(text):
                    self._add_mention(
                        typ=typ, surface=m.group(0), canonical=expansion,
                        start=m.start(), end=m.end(), para=para,
                        sentence=self._sentence_at(text, m.start(), m.end()),
                        via="abbreviation_propagated")

    def _dedupe_mentions(self):
        """Remove overlapping duplicate mentions; high-precision spans win."""
        priority = {
            "lexicon": 0, "abbreviation_definition": 0, "abbreviation_use": 0,
            "chemical_formula": 0, "conclusion_cue": 0, "proper_name": 1,
            "capitalised_phrase": 2, "domain_phrase": 2,
            "abbreviation_propagated": 2, "first_person": 3,
        }
        by_para = {}
        for m in self.mentions:
            if m["start"] < 0:
                continue
            by_para.setdefault(m["paragraph_id"], []).append(m)
        kept = []
        for pid, items in by_para.items():
            items.sort(key=lambda m: (priority.get(m["via"], 5),
                                      -(m["end"] - m["start"]), m["start"]))
            spans = []
            for m in items:
                overlap = any(not (m["end"] <= s or m["start"] >= e) for s, e in spans)
                if overlap:
                    continue
                spans.append((m["start"], m["end"]))
                kept.append(m)
        researchers = [m for m in self.mentions if m["start"] < 0]
        self.mentions = researchers + kept

    _DOMAIN_HEADS = {
        "model": "METHOD", "algorithm": "METHOD", "network": "METHOD",
        "classifier": "METHOD", "method": "METHOD", "approach": "METHOD",
        "framework": "METHOD", "pipeline": "METHOD", "technique": "METHOD",
        "assay": "METHOD", "protocol": "METHOD", "architecture": "METHOD",
        "encoder": "METHOD", "decoder": "METHOD", "optimizer": "METHOD",
        "membrane": "MATERIAL", "film": "MATERIAL", "layer": "MATERIAL",
        "electrode": "MATERIAL", "catalyst": "MATERIAL", "nanoparticle": "MATERIAL",
        "nanowire": "MATERIAL", "nanosheet": "MATERIAL", "crystal": "MATERIAL",
        "alloy": "MATERIAL", "composite": "MATERIAL", "polymer": "MATERIAL",
        "electrolyte": "MATERIAL", "sample": "MATERIAL", "material": "MATERIAL",
        "compound": "MATERIAL", "molecule": "MATERIAL", "protein": "MATERIAL",
        "cell": "MATERIAL", "tissue": "MATERIAL", "substrate": "MATERIAL",
        "adsorbent": "MATERIAL", "solvent": "MATERIAL", "battery": "MATERIAL",
        "dataset": "DATASET", "benchmark": "DATASET", "corpus": "DATASET",
        "database": "DATASET",
        "accuracy": "METRIC", "precision": "METRIC", "recall": "METRIC",
        "score": "METRIC", "error": "METRIC", "auc": "METRIC",
        "rmse": "METRIC", "mae": "METRIC", "efficiency": "METRIC",
        "performance": "METRIC", "yield": "METRIC", "stability": "METRIC",
        "capacity": "METRIC", "task": "TASK",
    }
    _PHRASE_STOP = {
        "the", "a", "an", "this", "that", "these", "those", "our", "their",
        "its", "such", "same", "new", "any", "each", "every", "no", "all",
        "other", "another", "previous", "current", "proposed", "existing",
        "first", "second", "third", "was", "were", "is", "are", "be", "been",
        "used", "using", "based", "developed", "applied", "compared", "shown",
        "reported", "obtained", "high", "low", "large", "small", "different",
        "various", "several", "many", "more", "most", "less", "least",
        "separate", "individual", "single", "whole", "entire", "specific",
        "particular", "given", "corresponding", "respective", "additional",
        "further", "independent", "overall", "general", "typical", "normal",
    }

    def _domain_phrase_mentions(self, para):
        """Conservative multi-word technical phrase ending in a type head noun.

        Only literal spans are used.  Overlap resolution gives lexicon /
        abbreviation / formula matches priority, so known terms are not
        duplicated by this generic fallback.
        """
        text = para["text"]
        heads = sorted(self._DOMAIN_HEADS, key=len, reverse=True)
        pattern = re.compile(
            r"\b([A-Za-z][A-Za-z0-9\-]{2,}(?:\s+[A-Za-z][A-Za-z0-9\-]{2,}){0,2})\s+("
            + "|".join(re.escape(h) for h in heads) + r")\b", re.IGNORECASE)
        for m in pattern.finditer(text):
            raw = m.group(1)
            leading = raw.split()
            # Drop leading determiners / stopwords (e.g. "the interphase film")
            # instead of discarding the whole phrase; keep the real span offsets.
            while leading and leading[0].lower() in self._PHRASE_STOP:
                leading = leading[1:]
            head = m.group(2).lower()
            if not leading:
                continue
            remain = " ".join(leading)
            rel = raw.rfind(remain)
            start = m.start(1) + (rel if rel >= 0 else 0)
            phrase = (remain + " " + m.group(2)).strip()
            if len(phrase) > 70:
                continue
            canon = " ".join(phrase.lower().split())
            self._add_mention(
                typ=self._DOMAIN_HEADS[head], surface=text[start:m.end()],
                canonical=canon, start=start, end=m.end(), para=para,
                sentence=self._sentence_at(text, start, m.end()),
                via="domain_phrase")

    def _metric_values(self, para):
        text = para["text"]
        for mention in list(self.mentions):
            if mention["type"] != "METRIC" or mention["paragraph_id"] != para["paragraph_id"]:
                continue
            window = text[max(0, mention["start"] - 40): min(len(text), mention["end"] + 40)]
            vm = re.search(
                r"(\d+(?:\.\d+)?)\s*(%|percent|percentage points?|ms|s|minutes?|hours?)?",
                window)
            if vm:
                mention["value"] = (vm.group(1) + (" " + vm.group(2) if vm.group(2) else "")).strip()

    def _researcher_mentions(self):
        authors = self.paper.get("authors") or []
        for author in authors:
            if not author:
                continue
            self.mentions.append({
                "type": "RESEARCHER",
                "surface": author,
                "canonical": author,
                "canonical_key": norm_key(author),
                "start": -1,
                "end": -1,
                "paragraph_id": "manifest",
                "id_source": "manifest",
                "section": "authors",
                "sentence": author,
                "via": "corpus_manifest",
                "value": None,
                "paper_id": self.paper_id,
                "source_id": self.source_id,
            })

    # --------------------------------------------------------------- relations
    def _paper_mention(self, sentence, sent_start, para):
        """First-person statements are attributed to the paper itself."""
        m = re.search(r"\b(?:we|our)\b", sentence, re.IGNORECASE)
        if not m:
            return None
        return {
            "type": "PAPER",
            "surface": sentence[m.start():m.end()],
            "canonical": self.source_id,
            "canonical_key": "paper:" + self.source_id,
            "start": sent_start + m.start(),
            "end": sent_start + m.end(),
            "paragraph_id": para["paragraph_id"],
            "id_source": para.get("id_source", "source"),
            "section": para.get("section", ""),
            "sentence": sentence,
            "via": "first_person",
            "value": None,
            "paper_id": self.paper_id,
            "source_id": self.source_id,
        }

    def _build_edges(self, para):
        text = para["text"]
        mentions = [m for m in self.mentions if m["paragraph_id"] == para["paragraph_id"]]
        if not mentions:
            return
        for sent_start, sent_end, sentence in split_sentences(text):
            in_sent = [m for m in mentions if sent_start <= m["start"] < sent_end]
            if not in_sent:
                continue
            paper_m = self._paper_mention(sentence, sent_start, para)
            candidates = in_sent + ([paper_m] if paper_m else [])
            candidates.sort(key=lambda m: m["start"])
            strength_base = "weak" if lexicon.HEDGE_RE.search(sentence) else None
            for rel, cue_re, direction, cue_strength in lexicon.RELATION_CUES:
                for cue in re.finditer(cue_re, sentence, re.IGNORECASE):
                    cue_start = sent_start + cue.start()
                    cue_end = sent_start + cue.end()
                    before = [m for m in candidates if m["end"] <= cue_start]
                    after = [m for m in candidates if m["start"] >= cue_end]
                    if not before or not after:
                        continue
                    subject = max(before, key=lambda m: m["end"])
                    obj = min(after, key=lambda m: m["start"])
                    voice = "active"
                    if (rel in _SWAP_ON_PASSIVE
                            and _PASSIVE_CUE_RE.search(sentence[:cue.end()])
                            and re.search(r"\bby\b", sentence[cue.end():])):
                        # "A was outperformed by B" -> B OUTPERFORMS A
                        subject, obj = obj, subject
                        voice = "passive"
                    if subject["canonical_key"] == obj["canonical_key"]:
                        continue
                    if rel in ("EVALUATES_WITH", "ACHIEVES") and obj["type"] not in (
                            "METRIC", "DATASET"):
                        continue
                    if rel == "USES" and obj["type"] not in (
                            "METHOD", "MATERIAL", "TASK", "DATASET", "CONCEPT"):
                        continue
                    if rel == "ACHIEVES" and subject["type"] not in (
                            "METHOD", "PAPER", "DATASET", "CONCEPT"):
                        continue
                    if rel == "EVALUATES_WITH" and subject["type"] not in (
                            "METHOD", "PAPER", "DATASET", "CONCEPT"):
                        continue
                    neg_window = sentence[max(0, cue.start() - 40):cue.start()]
                    if _NEGATION_RE.search(neg_window) and not _NOT_ONLY_RE.search(neg_window):
                        nkey = (rel, norm_key(subject["canonical"]),
                                norm_key(obj["canonical"]), para["paragraph_id"],
                                _quote(sentence))
                        if nkey not in self._seen_negated:
                            self._seen_negated.add(nkey)
                            self.negated.append({
                                "type": rel,
                                "subject_canonical": subject["canonical"],
                                "object_canonical": obj["canonical"],
                                "subject_type": subject["type"],
                                "object_type": obj["type"],
                                "cue": cue.group(0),
                                "condition": self._condition(sentence, cue.end()),
                                "paper_id": self.paper_id,
                                "source_id": self.source_id,
                                "paragraph_id": para["paragraph_id"],
                                "id_source": para.get("id_source", "source"),
                                "section": para.get("section", ""),
                                "quote": _quote(sentence),
                                "reason": "句中出现否定词，未写入正向关系。",
                            })
                        continue
                    strength = strength_base or cue_strength
                    condition = self._condition(sentence, cue.end())
                    self._push_edge(
                        rel=rel, subject=subject, obj=obj, para=para,
                        sentence=sentence, condition=condition,
                        strength=strength, cue=cue.group(0), voice=voice)
            # method USED_FOR task: "for/to <task>"
            for cue in re.finditer(r"\b(?:for|to)\b", sentence, re.IGNORECASE):
                cue_start = sent_start + cue.start()
                before = [m for m in candidates if m["end"] <= cue_start]
                after = [m for m in candidates if m["start"] >= sent_start + cue.end()]
                if not before or not after:
                    continue
                subject = max(before, key=lambda m: m["end"])
                obj = min(after, key=lambda m: m["start"])
                if subject["type"] in ("METHOD", "PAPER") and obj["type"] == "TASK":
                    if subject["canonical_key"] == obj["canonical_key"]:
                        continue
                    self._push_edge(
                        rel="USED_FOR", subject=subject, obj=obj, para=para,
                        sentence=sentence, condition=self._condition(sentence, cue.end()),
                        strength=strength_base or "moderate", cue=cue.group(0))

    @staticmethod
    def _condition(sentence, from_index):
        tail = sentence[from_index:]
        m = re.search(
            r"\b(?:in|on|for|under|with|using|at|during|across|within)\s+"
            r"([^,;.]{3,90})", tail)
        if not m:
            return ""
        return m.group(0).strip()

    def _push_edge(self, *, rel, subject, obj, para, sentence, condition,
                   strength, cue, voice="active"):
        key = (rel, norm_key(subject["canonical"]), norm_key(obj["canonical"]),
               para["paragraph_id"], _quote(sentence))
        if key in self._seen_edges:
            return
        self._seen_edges.add(key)
        self.edges.append({
            "type": rel,
            "subject_canonical": subject["canonical"],
            "subject_key": subject["canonical_key"],
            "subject_type": subject["type"],
            "subject_surface": subject["surface"],
            "object_canonical": obj["canonical"],
            "object_key": obj["canonical_key"],
            "object_type": obj["type"],
            "object_surface": obj["surface"],
            "direction": "subject->object",
            "voice": voice,
            "cue": cue,
            "condition": condition,
            "attribution": _attribution(sentence),
            "paper_id": self.paper_id,
            "source_id": self.source_id,
            "paragraph_id": para["paragraph_id"],
            "id_source": para.get("id_source", "source"),
            "section": para.get("section", ""),
            "quote": _quote(sentence),
            "evidence_strength": strength,
            "value": obj.get("value") if rel == "ACHIEVES" else None,
        })

    def _conclusions(self, para):
        text = para["text"]
        for sent_start, sent_end, sentence in split_sentences(text):
            if not lexicon.CONCLUSION_CUES.search(sentence):
                continue
            if len(sentence.split()) < 6:
                continue
            label = sentence.strip()
            if len(label) > 220:
                label = label[:219].rstrip() + "\u2026"
            self.conclusions.append({
                "type": "CONCLUSION",
                "surface": label,
                "canonical": label,
                "canonical_key": "conclusion:" + _hash(label, 16),
                "start": sent_start,
                "end": sent_end,
                "paragraph_id": para["paragraph_id"],
                "id_source": para.get("id_source", "source"),
                "section": para.get("section", ""),
                "sentence": sentence,
                "attribution": _attribution(sentence),
                "via": "conclusion_cue",
                "value": None,
                "paper_id": self.paper_id,
                "source_id": self.source_id,
            })

    def run(self):
        self._researcher_mentions()
        for para in self.paper.get("paragraphs", []):
            self._lexicon_mentions(para)
            self._abbreviation_mentions(para)
            self._formula_mentions(para)
            self._phrase_mentions(para)
            self._domain_phrase_mentions(para)
            self._proper_name_mentions(para)
            self._metric_values(para)
            self._conclusions(para)
        self._propagate_defined_aliases()
        self._acronym_inference()
        self._dedupe_mentions()
        for para in self.paper.get("paragraphs", []):
            self._build_edges(para)
        return self
