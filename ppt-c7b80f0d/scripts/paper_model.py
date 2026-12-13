# -*- coding: utf-8 -*-
"""paper_model.py -- turn one paper text into a structured, locatable PaperModel.

The PaperModel is the *ground truth* every slide later maps back to. It carries:

  * title / authors / abstract
  * sections (heading + the paragraphs that belong to each)
  * paragraphs with global char spans (so a locator can always be read back from text)
  * figures and tables with their caption and the section they occur in
  * references (bibliography entries)
  * every number + measurement with its char span and section

The model is built deterministic and read-only after construction (a small helper
`locate()` resolves a locator leaf back to a slice of the source text). Nothing here
invents content: it only reports what is literally present in the text string.
"""
from __future__ import annotations

import os
import re

from common import (
    extract_measurements,
    extract_numbers,
    inline_refs,
    parse_caption_line,
)

_HEADING_RE = re.compile(r"^\s{0,4}(#{1,6}|\*{1,3}|={1,6})\s*(.+)$")
# Numbered heading: "3.1 Method" / "1 Introduction" / "1、引言". The title must begin with
# an upper-case letter or a CJK char AFTER the separator, which stops the regex from
# backtracking a decimal like "8.2%" into "8" + ". 2%..." (heading false positive).
_NUMHEADING_RE = re.compile(
    r"^\s{0,4}(\d+(?:\.\d+)*)\s*[\.、:：．\-]*\s*(?=[A-Z\u4e00-\u9fff])(.{1,120})$")
_LABEL_SECTION_RE = re.compile(
    r"^\s{0,4}(abstract|introduction|method|methods|results?|discussion|conclusion|"
    r"references?|related work|background|appendix|figure|figures|table|tables)\b",
    re.IGNORECASE,
)
_TITLE_RE = re.compile(r"^\s{0,4}(#{1,6})\s*(.+)$")


def _split_reference_lines(lines, line_offsets, i0):
    """Split a References prose block into individual entries.

    An entry starts at a line matching "[N] ...", "N. ...", "N] ..." (a numbered
    bibliography item). Lines that carry no marker are folded into the previous entry
    (wrapped continuation). Returns [(text, char_start), ...].
    """
    marker = re.compile(r"^\[?\s*\d+\s*[\]\.]?\s+")
    entries = []
    cur_lines = []
    cur_start = None
    for k, ln in enumerate(lines):
        st = ln.strip()
        if marker.match(st):
            if cur_lines:
                entries.append((" ".join(cur_lines), cur_start))
            cur_lines = [st]
            cur_start = line_offsets[i0 + k] if i0 + k < len(line_offsets) else 0
        else:
            cur_lines.append(st)
    if cur_lines:
        entries.append((" ".join(cur_lines), cur_start))
    return entries


def _classify_heading(text: str):
    """Return (level, title) for a line that looks like a heading, else None."""
    m = _TITLE_RE.match(text)
    if m:
        title = m.group(2).strip()
        # skip markdown-hash comment lines (e.g. "# (SELF-MADE ...)" or "# NOTE ...")
        if title.startswith("(") and title.endswith(")"):
            return ("comment", title)
        return len(m.group(1)), title
    m = _HEADING_RE.match(text)
    if m:
        return len(m.group(1)) if m.group(1)[0] in "#" else 1, m.group(2).strip()
    m = _NUMHEADING_RE.match(text)
    if m:
        title = m.group(2).strip()
        # reject sentence-like titles that carry a sentence-terminal period
        if title and title[-1] in ".。":
            return None
        return 1 + m.group(1).count("."), title
    return None


class PaperModel:
    def __init__(self, text: str, source_name: str = "paper"):
        self.text = text.lstrip("\ufeff")  # drop UTF-8 BOM (Windows editors write it)
        self.source_name = source_name
        self.title = ""
        self.authors: list[str] = []
        self.abstract = ""
        self.sections: list[dict] = []
        self.paragraphs: list[dict] = []
        self.figures: list[dict] = []
        self.tables: list[dict] = []
        self.references: list[dict] = []
        self.numbers: list[dict] = []
        self._build()

    # -- construction -------------------------------------------------------
    def _build(self):
        lines = self.text.split("\n")
        n = len(lines)

        # split into blocks: heading / caption / reference-entry / prose paragraph
        blocks: list[dict] = []  # {kind, heading, level, lines[i0:i1], i0}
        i = 0
        while i < n:
            line = lines[i].rstrip()
            stripped = line.strip()

            if not stripped:
                i += 1
                continue

            heading = _classify_heading(line)
            cap = parse_caption_line(line)
            if isinstance(heading, tuple) and heading[0] == "comment":
                i += 1
                continue
            if heading is not None:
                j = i + 1
                blocks.append({"kind": "heading", "level": heading[0],
                               "heading": heading[1], "lines": [stripped], "i0": i})
                i = j
                continue
            if cap is not None:
                # caption: this line plus following indented/continuation lines
                j = i + 1
                body = [stripped]
                while j < n and lines[j].strip() and not _classify_heading(lines[j]):
                    body.append(lines[j].strip())
                    j += 1
                blocks.append({"kind": "caption", "cap": cap, "lines": body, "i0": i})
                i = j
                continue
            # prose paragraph: accumulate until blank or next heading/caption
            j = i
            body = []
            while j < n and lines[j].strip():
                if _classify_heading(lines[j]) or parse_caption_line(lines[j]):
                    break
                body.append(lines[j].strip())
                j += 1
            blocks.append({"kind": "prose", "lines": body, "i0": i})
            i = j

        # walk blocks with char offsets computed across the original text
        pos = 0
        line_offsets = []
        for ln in lines:
            line_offsets.append(pos)
            pos += len(ln) + 1  # +1 for the newline

        # assign paragraphs & sections
        section = None
        ref_idx = 0
        pidx = 0
        for blk in blocks:
            full = "\n".join(blk["lines"])
            start = line_offsets[blk["i0"]] if blk["i0"] < len(line_offsets) else 0
            end = start + len(full)

            if blk["kind"] == "heading":
                lvl, title = blk["level"], blk["heading"]
                if self.title == "" and lvl == 1 and not section:
                    self.title = title
                    continue
                section = {"heading": title, "level": lvl, "paragraphs": [], "char_start": start}
                self.sections.append(section)
                continue

            if blk["kind"] == "caption":
                kind, number, cap_text = blk["cap"]
                rec = {
                    "kind": kind, "number": number,
                    "label": ("Table" if kind == "table" else "Figure") + " " + str(number),
                    "caption": cap_text,
                    "full_caption": full,
                    "section": section["heading"] if section else None,
                    "char_start": start,
                    "char_end": end,
                }
                (self.tables if kind == "table" else self.figures).append(rec)
                continue

            # prose block
            text0 = " ".join(blk["lines"])
            if self.abstract == "" and section is None and self.title != "":
                # first prose block after title, before any heading: likely abstract
                pass
            is_ref = section is not None and re.match(r"^(references?|参考文献)", section["heading"], re.IGNORECASE)
            if is_ref:
                # split a References block into individual entries by "[N]" / "N." markers
                entries = _split_reference_lines(blk["lines"], line_offsets, blk["i0"])
                for ent_text, ent_start in entries:
                    self.references.append({"index": ref_idx, "text": ent_text,
                                            "section": section["heading"],
                                            "char_start": ent_start})
                    ref_idx += 1
                continue
            para = {
                "index": pidx,
                "text": text0,
                "section": section["heading"] if section else None,
                "char_start": start,
                "char_end": end,
            }
            self.paragraphs.append(para)
            if section is not None:
                section["paragraphs"].append(pidx)
            pidx += 1

        # abstract heuristic: join prose under a section whose heading is "abstract"/"摘要";
        # fall back to the first paragraph before any numbered/labeled section.
        for para in self.paragraphs:
            sec = (para["section"] or "").lower()
            if sec.startswith("abstract") or sec.startswith("摘要"):
                self.abstract = (self.abstract + " " + para["text"]).strip()
        if not self.abstract and self.paragraphs:
            first = self.paragraphs[0]
            if first["section"] and (first["section"].lower().startswith("abstract") or first["section"].startswith("摘要")):
                self.abstract = first["text"]

        # authors: prose under a section whose heading is "author(s)"/"作者"
        for para in self.paragraphs[:4]:
            sec = (para["section"] or "").lower()
            t = para["text"]
            if (sec.startswith("author") or sec.startswith("作者")) and t and len(t) < 300:
                self.authors = [x.strip() for x in re.split(r",|\band\b|&|、", t) if x.strip()]
                break

        # numbers & measurements, each annotated with its section
        self.numbers = []
        for para in self.paragraphs:
            self._index_numbers(para["text"], para["section"], para["index"], para["char_start"])
        # references and captions are also part of the paper's fact set:
        # a slide may legitimately quote "arXiv 2022" or "18 layers (Table 1)".
        for ref in self.references:
            self._index_numbers(ref["text"], ref.get("section"), -1, ref.get("char_start", 0))
        for cap in self.figures + self.tables:
            self._index_numbers(cap["caption"], cap["section"], -1, cap.get("char_start", 0))

    def _index_numbers(self, text, section, para_idx, base):
        for num in extract_measurements(text):
            self.numbers.append({
                "kind": "measurement", "value": num["norm"], "unit": num["unit"],
                "display": num["display"], "raw": num["raw"],
                "section": section, "para": para_idx,
                "char_start": (base or 0) + num["start"],
            })
        for num in extract_numbers(text):
            self.numbers.append({
                "kind": "number", "value": num["norm"], "unit": None,
                "display": num["raw"], "raw": num["raw"],
                "section": section, "para": para_idx,
                "char_start": (base or 0) + num["start"],
            })

    # -- queries ------------------------------------------------------------
    _TOPIC_BY_NUM = {"1": "introduction", "2": "method", "3": "results",
                     "4": "discussion", "5": "conclusion"}
    _TOPIC_KEYWORDS = {
        "introduction": ["intro", "background", "related", "motivat", "引言", "绪论", "背景", "相关工作"],
        "method": ["method", "approach", "architecture", "formulation", "propos", "model design", "training",
                   "方法", "模型", "结构", "提出"],
        "results": ["result", "comparison", "ablation", "inferen", "evaluat", "experiment", "benchmark", "perform",
                    "结果", "实验", "性能", "对比"],
        "discussion": ["discuss", "limitation", "analysis", "conclusion and", "讨论", "局限", "分析"],
        "conclusion": ["conclusion", "summary", "future work", "结论", "总结", "未来"],
        "references": ["reference", "bibliograph", "参考文献"],
    }

    def topic_of_section(self, heading):
        if not heading:
            return None
        m = re.match(r"^(\d+)", heading)
        if m:
            return self._TOPIC_BY_NUM.get(m.group(1))
        h = heading.lower()
        for topic, kws in self._TOPIC_KEYWORDS.items():
            if any(k in h for k in kws):
                return topic
        return None

    def paragraphs_in(self, topic):
        return [p for p in self.paragraphs if self.topic_of_section(p["section"]) == topic]

    def all_numbers_norm(self) -> set[str]:
        return {x["value"] for x in self.numbers if x["kind"] == "number"}

    def all_measurements(self) -> set[tuple[str, str]]:
        return {(x["value"], x["unit"]) for x in self.numbers if x["kind"] == "measurement" and x["unit"]}

    def figure_by_number(self, num: int):
        for f in self.figures:
            if f["number"] == num:
                return f
        return None

    def table_by_number(self, num: int):
        for t in self.tables:
            if t["number"] == num:
                return t
        return None

    def figure_labels(self) -> set[str]:
        return {f["label"] for f in self.figures}

    def table_labels(self) -> set[str]:
        return {t["label"] for t in self.tables}

    def section_headings(self) -> list[str]:
        return [s["heading"] for s in self.sections]

    def paragraph_text(self, index: int) -> str:
        for p in self.paragraphs:
            if p["index"] == index:
                return p["text"]
        return ""

    def locate(self, locator: dict) -> dict:
        """Resolve a locator leaf to a slice of source text (for '核得回')."""
        if not isinstance(locator, dict):
            return {"ok": False, "reason": "locator not a dict"}
        kind = locator.get("kind")
        if kind == "figure":
            f = self.figure_by_number(locator.get("number"))
            if f:
                return {"ok": True, "text": f["full_caption"], "source": "caption",
                        "label": f["label"], "char_start": f["char_start"]}
            return {"ok": False, "reason": "figure %s not found" % locator.get("number")}
        if kind == "table":
            t = self.table_by_number(locator.get("number"))
            if t:
                return {"ok": True, "text": t["full_caption"], "source": "caption",
                        "label": t["label"], "char_start": t["char_start"]}
            return {"ok": False, "reason": "table %s not found" % locator.get("number")}
        if kind == "section":
            for s in self.sections:
                if s["heading"].lower() == str(locator.get("heading", "")).lower():
                    para_text = " ".join(self.paragraph_text(i) for i in s["paragraphs"])
                    return {"ok": True, "text": para_text, "source": "section",
                            "heading": s["heading"]}
            return {"ok": False, "reason": "section %s not found" % locator.get("heading")}
        if kind == "paragraph":
            t = self.paragraph_text(locator.get("index", -1))
            if t:
                return {"ok": True, "text": t, "source": "paragraph"}
            return {"ok": False, "reason": "paragraph not found"}
        return {"ok": False, "reason": "unknown locator kind %r" % kind}

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "authors": self.authors,
            "abstract": self.abstract,
            "sections": [s["heading"] for s in self.sections],
            "paragraph_count": len(self.paragraphs),
            "figures": [{"label": f["label"], "caption": f["caption"], "section": f["section"]}
                        for f in self.figures],
            "tables": [{"label": t["label"], "caption": t["caption"], "section": t["section"]}
                       for t in self.tables],
            "reference_count": len(self.references),
            "number_count": len(self.numbers),
        }


def load_paper_text(case: dict, work_dir: str) -> tuple[str, str]:
    """Extract paper text from a case dict, from many possible field shapes.

    Returns (text, source_name). Looks in, in order:
      * case["text"], case["paper_text"], case["paper"], case["content"], case["full_text"]
      * case["material"]["text"] / case["materials"][0]["text"]
      * case["material"] / case["materials"][0] holding a plain string
      * a .txt/.md paper file referenced by case["paper_file"] / case["material"]
    """
    for key in ("text", "paper_text", "paper", "content", "full_text", "body", "abstract_full"):
        v = case.get(key)
        if isinstance(v, str) and len(v.strip()) > 40:
            return v, key

    material = case.get("material") or case.get("materials") or case.get("input")
    if isinstance(material, dict):
        for key in ("text", "content", "paper_text", "body"):
            v = material.get(key)
            if isinstance(v, str) and len(v.strip()) > 40:
                return v, key
        fn = material.get("file") or material.get("path") or material.get("filename")
        if fn:
            p = os.path.join(work_dir, fn) if not os.path.isabs(fn) else fn
            if os.path.isfile(p):
                with open(p, "r", encoding="utf-8", errors="replace") as fh:
                    return fh.read(), fn
    if isinstance(material, str) and len(material.strip()) > 40:
        # could be inline text or a filename
        if "\n" in material or len(material) > 200:
            return material, "material"
        p = os.path.join(work_dir, material) if not os.path.isabs(material) else material
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read(), material
    if isinstance(material, list):
        for item in material:
            if isinstance(item, dict):
                v = item.get("text") or item.get("content")
                if isinstance(v, str) and len(v.strip()) > 40:
                    return v, item.get("name", "material")
    return "", ""


def build_model(text: str, source_name: str = "paper") -> PaperModel:
    return PaperModel(text, source_name)