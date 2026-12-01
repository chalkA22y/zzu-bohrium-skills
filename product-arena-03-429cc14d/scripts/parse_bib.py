"""Bibliography parsing and normalization (BibTeX, RIS, CSL-JSON, plain text).

Every returned entry is a plain dict with a common schema; unparsable input is
reported in ``warnings`` instead of raising.
"""
import json
import re
import os

from textutil import (
    norm_ws, normalize_doi, fullwidth_to_halfwidth, find_dois, find_years,
    has_cjk, strip_punct,
)

TYPE_MAP_BIB = {
    "article": "article", "inproceedings": "inproceedings", "conference": "inproceedings",
    "book": "book", "incollection": "incollection", "phdthesis": "thesis",
    "mastersthesis": "thesis", "techreport": "report", "misc": "misc",
    "online": "web", "webpage": "web", "electronic": "web", "unpublished": "misc",
}
TYPE_MAP_RIS = {
    "JOUR": "article", "BOOK": "book", "CHAP": "incollection", "CPAPER": "inproceedings",
    "CONF": "inproceedings", "THES": "thesis", "RPRT": "report", "ELEC": "web",
    "WEB": "web", "GEN": "misc", "NEWS": "article", "MGZN": "article",
}
RIS_FIELD = {
    "TI": "title", "T1": "title", "JO": "journal", "JF": "journal", "T2": "journal",
    "PY": "year", "Y1": "year", "DA": "year", "AU": "authors", "A1": "authors",
    "A2": "editors", "VL": "volume", "IS": "issue", "SP": "sp", "EP": "ep",
    "DO": "doi", "AB": "abstract", "KW": "keywords", "PB": "publisher",
    "CY": "address", "UR": "url", "SN": "isbn", "BT": "booktitle", "CT": "booktitle",
}
# EndNote tagged export (.enw): "%0 Journal Article", "%A ...", ...
ENDNOTE_TYPE = {
    "journal article": "article", "book": "book", "book section": "incollection",
    "conference proceedings": "inproceedings", "conference paper": "inproceedings",
    "thesis": "thesis", "report": "report", "web page": "web",
    "electronic source": "web", "generic": "misc",
}
ENDNOTE_FIELD = {
    "%T": "title", "%J": "journal", "%B": "booktitle", "%D": "year",
    "%V": "volume", "%N": "issue", "%P": "pages", "%R": "doi", "%U": "url",
    "%X": "abstract", "%I": "publisher", "%C": "address", "%@": "isbn",
}
CJK_TYPE_MARK = {"J", "M", "C", "D", "R", "S", "P", "N", "Z", "A", "G", "EB", "DB", "CP"}


def _empty_entry():
    return {
        "id": "", "type": "misc", "authors": [], "editors": [], "title": "",
        "title_zh": "", "year": "", "journal": "", "booktitle": "", "publisher": "",
        "address": "", "volume": "", "issue": "", "pages": "", "doi": "", "url": "",
        "abstract": "", "keywords": [], "language": "en", "raw": "", "raw_fields": {},
        "source_format": "", "warnings": [],
    }


def _split_authors(text):
    text = norm_ws(text or "")
    if not text:
        return []
    parts = re.split(r"\s+and\s+|;\s*|\n", text)
    out = []
    for p in parts:
        p = p.strip().strip(",")
        if not p:
            continue
        if has_cjk(p):
            out.append({"family": p, "given": "", "raw": p})
            continue
        if "," in p:
            fam, giv = p.split(",", 1)
            out.append({"family": fam.strip(), "given": giv.strip(), "raw": p})
        else:
            toks = p.split()
            fam = toks[-1] if toks else p
            giv = " ".join(toks[:-1])
            out.append({"family": fam, "given": giv, "raw": p})
    return out


def _norm_entry(d, source_format, idx):
    e = _empty_entry()
    e["source_format"] = source_format
    e["raw"] = d.get("raw", "")
    e["raw_fields"] = {k: v for k, v in d.items() if k not in ("raw",)}
    get = lambda *keys: next((d[k] for k in keys if d.get(k) not in (None, "")), "")
    e["id"] = norm_ws(str(get("id", "key", "ID") or ""))
    type_raw = str(get("type", "ENTRYTYPE") or "").lower()
    if source_format == "ris":
        e["type"] = TYPE_MAP_RIS.get(str(get("type")), str(get("type") or "misc").lower())
    elif source_format == "endnote":
        e["type"] = ENDNOTE_TYPE.get(type_raw, type_raw or "misc")
    else:
        e["type"] = TYPE_MAP_BIB.get(type_raw, type_raw or "misc")
    authors = d.get("authors") or d.get("author") or ""
    if isinstance(authors, list):
        if authors and isinstance(authors[0], dict):
            e["authors"] = [{"family": a.get("family", ""), "given": a.get("given", ""),
                             "raw": a.get("literal") or a.get("raw") or a.get("family", "")}
                            for a in authors]
        else:
            e["authors"] = _split_authors(" and ".join(map(str, authors)))
    else:
        e["authors"] = _split_authors(authors)
    e["editors"] = _split_authors(get("editors", "editor"))
    e["title"] = norm_ws(str(get("title", "TI", "T1") or ""))
    e["title_zh"] = norm_ws(str(get("title_zh", "title-cn") or ""))
    e["year"] = norm_ws(str(get("year", "issued", "PY") or ""))
    if isinstance(get("issued"), (dict, list)):
        try:
            parts = d["issued"]["date-parts"] if isinstance(d.get("issued"), dict) else d["issued"]
            e["year"] = str(parts[0][0])
        except Exception:
            pass
    e["journal"] = norm_ws(str(get("journal", "container-title", "JO") or ""))
    e["booktitle"] = norm_ws(str(get("booktitle", "container-title", "T2") or ""))
    e["publisher"] = norm_ws(str(get("publisher", "PB") or ""))
    e["address"] = norm_ws(str(get("address", "CY", "publisher-place") or ""))
    e["volume"] = norm_ws(str(get("volume", "VL") or ""))
    e["issue"] = norm_ws(str(get("issue", "IS", "number") or ""))
    pages = norm_ws(str(get("pages", "page", "SP") or ""))
    if d.get("sp") and d.get("ep"):
        pages = f"{d['sp']}-{d['ep']}"
    e["pages"] = pages
    e["doi"] = normalize_doi(str(get("doi", "DO", "DOI") or ""))
    e["url"] = norm_ws(str(get("url", "UR", "URL") or ""))
    e["abstract"] = norm_ws(str(get("abstract", "AB") or ""))
    kw = d.get("keywords", d.get("keyword", d.get("KW", [])))
    if isinstance(kw, str):
        kw = re.split(r"[;,]", kw)
    e["keywords"] = [k.strip() for k in (kw or []) if str(k).strip()]
    if not e["title"] and e["raw"]:
        # tolerate a bare reference string
        e["title"] = _guess_title(e["raw"])
    e["language"] = "zh" if has_cjk(e["title"] or e["raw"]) else "en"
    if not e["id"]:
        e["id"] = f"{source_format}_{idx + 1}"
    return e


def _parse_bibtex_body(body):
    """Parse the inside of one @type{...} block into a field dict."""
    fields = {}
    # locate first comma at brace depth 0 -> entry key
    depth = 0
    key = ""
    rest = body
    for i, ch in enumerate(body):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "," and depth == 0:
            key = body[:i].strip()
            rest = body[i + 1:]
            break
    else:
        return key.strip(), fields
    # split fields on commas at depth 0
    chunks, buf, depth, quote = [], [], 0, False
    for ch in rest:
        if ch == '"' and depth == 0:
            quote = not quote
        if ch == "{" and not quote:
            depth += 1
        elif ch == "}" and not quote:
            depth -= 1
        if ch == "," and depth == 0 and not quote:
            chunks.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        chunks.append("".join(buf))
    for chunk in chunks:
        if "=" not in chunk:
            continue
        name, val = chunk.split("=", 1)
        name = name.strip().lower()
        val = val.strip()
        if val.startswith("{") and val.endswith("}"):
            val = val[1:-1]
        elif val.startswith('"') and val.endswith('"'):
            val = val[1:-1]
        val = val.replace("{", "").replace("}", "")
        fields[name] = norm_ws(val)
    return key.strip(), fields


def parse_bibtex(text):
    entries, warnings = [], []
    i, n = 0, len(text)
    while i < n:
        at = text.find("@", i)
        if at < 0:
            break
        m = re.match(r"@\s*([A-Za-z]+)\s*([{(])", text[at:])
        if not m:
            i = at + 1
            continue
        etype = m.group(1).lower()
        open_ch = m.group(2)
        close_ch = "}" if open_ch == "{" else ")"
        start = at + m.end() - 1
        depth, j = 0, start
        while j < n:
            c = text[j]
            if c == open_ch:
                depth += 1
            elif c == close_ch:
                depth -= 1
                if depth == 0:
                    break
            j += 1
        if j >= n:
            warnings.append(f"unterminated BibTeX entry at offset {at}")
            break
        body = text[start + 1:j]
        key, fields = _parse_bibtex_body(body)
        d = dict(fields)
        d["id"] = key
        d["type"] = etype
        d["raw"] = text[at:j + 1]
        entries.append(_norm_entry(d, "bibtex", len(entries)))
        i = j + 1
    return entries, warnings


def parse_ris(text):
    entries, warnings = [], []
    records, cur = [], {}
    for line in text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])\s{2,}-\s?(.*)$", line)
        if not m:
            if line.strip() and cur:
                last = cur.get("_last")
                if last:
                    cur[last] = (cur[last] + " " + line.strip()).strip()
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur = {"type": val}
        elif tag == "ER":
            if cur:
                records.append(cur)
            cur = {}
        else:
            field = RIS_FIELD.get(tag)
            if field == "authors":
                cur.setdefault("authors", []).append(val)
            elif field == "keywords":
                cur.setdefault("keywords", []).append(val)
            elif field:
                cur[field] = val
                cur["_last"] = field
    if cur:
        records.append(cur)
    for idx, d in enumerate(records):
        d.setdefault("id", f"ris_{idx + 1}")
        d.pop("_last", None)
        d["raw"] = json.dumps(d, ensure_ascii=False)
        entries.append(_norm_entry(d, "ris", idx))
    return entries, warnings


def parse_endnote(text):
    """Parse an EndNote tagged export (``%0`` record, ``%A``/``%T``/... fields)."""
    entries, warnings = [], []
    records, cur = [], None
    for line in text.splitlines():
        m = re.match(r"^(%[0-9A-Za-z@])\s+(.*)$", line)
        if not m:
            if line.strip() and cur is not None:
                # continuation of the previous field
                last = cur.get("_last")
                if last:
                    cur[last] = (cur[last] + " " + line.strip()).strip()
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "%0":
            if cur is not None:
                records.append(cur)
            cur = {"type": val}
            continue
        if cur is None:
            cur = {}
        if tag == "%A":
            cur.setdefault("authors", []).append(val)
        elif tag == "%E":
            cur.setdefault("editors", []).append(val)
        elif tag == "%K":
            cur.setdefault("keywords", []).append(val)
        elif tag in ENDNOTE_FIELD:
            key = ENDNOTE_FIELD[tag]
            cur[key] = val
            cur["_last"] = key
        else:
            cur["_last"] = None
    if cur is not None:
        records.append(cur)
    for idx, d in enumerate(records):
        d = dict(d)
        d.pop("_last", None)
        d.setdefault("id", f"enw_{idx + 1}")
        d["raw"] = json.dumps(d, ensure_ascii=False)
        entries.append(_norm_entry(d, "endnote", idx))
    if not records and text.strip():
        warnings.append("EndNote text did not contain any %0 record")
    return entries, warnings


def parse_csl(data):
    entries, warnings = [], []
    items = data
    if isinstance(data, dict):
        if isinstance(data.get("items"), list):
            items = data["items"]
        else:
            items = list(data.values())
    for idx, d in enumerate(items):
        if not isinstance(d, dict):
            warnings.append(f"non-object CSL item at index {idx}")
            continue
        d = dict(d)
        d.setdefault("id", f"csl_{idx + 1}")
        d["raw"] = json.dumps({k: v for k, v in d.items() if k != "raw"}, ensure_ascii=False)
        entries.append(_norm_entry(d, "csl", idx))
    return entries, warnings


def _guess_title(raw):
    raw = norm_ws(raw)
    raw = re.sub(r"^\[\d+\]\s*|^\d+[\.\)]\s*", "", raw)
    parts = re.split(r"[.。]\s+", raw)
    for p in parts:
        p = p.strip()
        if len(p) > 8 and not re.fullmatch(r"[\d\s\-–,():]+", p):
            return p
    return ""


def parse_plain_text(text):
    """Best-effort parse of a plain reference list (e.g. CNKI text export)."""
    entries, warnings = [], []
    raw_lines = [ln for ln in text.splitlines() if ln.strip()]
    blocks, cur = [], []
    for ln in raw_lines:
        if re.match(r"^\s*(\[\d+\]|\d+[\.\)、])\s*", ln) and cur:
            blocks.append("\n".join(cur))
            cur = [ln]
        else:
            cur.append(ln)
    if cur:
        blocks.append("\n".join(cur))
    for idx, block in enumerate(blocks):
        raw = norm_ws(block.replace("\n", " "))
        d = {"id": f"txt_{idx + 1}", "raw": raw}
        m = re.match(r"^\s*(?:\[\d+\]|\d+[\.\)、])\s*", raw)
        if m:
            raw = raw[m.end():]
        # type marker like [J]
        tm = re.search(r"\[(J|M|C|D|R|S|P|N|Z|A|G|EB/OL|DB/OL|CP)\]", raw)
        if tm:
            code = tm.group(1).split("/")[0]
            d["type"] = {"J": "article", "M": "book", "C": "inproceedings",
                         "D": "thesis", "R": "report", "S": "misc", "P": "misc",
                         "EB": "web", "DB": "web"}.get(code, "misc")
        years = find_years(raw)
        if years:
            d["year"] = years[0]
        dois = find_dois(raw)
        if dois:
            d["doi"] = dois[0]
        title = ""
        if tm:
            before = raw[:tm.start()].strip()
            # authors are text before the first ". " ; title follows
            segs = re.split(r"[.。]\s+", before)
            if len(segs) >= 2:
                d["authors"] = segs[0]
                title = segs[-1]
            else:
                title = before
            after = raw[tm.end():]
            if d.get("type") == "article":
                jm = re.search(r"[.。]\s*([^.。]+?)[,，]\s*(?:19|20)\d{2}", after)
                if jm:
                    d["journal"] = jm.group(1).strip()
        else:
            segs = re.split(r"[.。]\s+", raw)
            if len(segs) >= 2:
                d["authors"] = segs[0]
                title = segs[1]
        d["title"] = strip_punct(title)
        if not d["title"]:
            d["title"] = _guess_title(raw)
            d["warnings"] = ["title inferred heuristically; verify manually"]
        entries.append(_norm_entry(d, "text", idx))
    for e in entries:
        e["warnings"] = list(dict.fromkeys(e.get("warnings", [])))
    return entries, warnings


def parse_bibliography(value, input_dir="."):
    """Parse any supported bibliography representation into normalized entries."""
    warnings = []
    raw_text = ""
    if value is None:
        return [], ["no bibliography provided"]
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return [], ["empty bibliography string"]
        if s.startswith("{") or s.startswith("["):
            try:
                data = json.loads(s)
                if isinstance(data, list) and data and isinstance(data[0], dict):
                    return parse_csl(data)
            except Exception:
                pass
        if "@" in s and re.search(r"@\s*\w+\s*[{(]", s):
            return parse_bibtex(s)
        if re.search(r"^TY\s{2,}-", s, re.M):
            return parse_ris(s)
        if re.search(r"^%0\s+", s, re.M):
            return parse_endnote(s)
        # maybe a file path
        cand = os.path.join(input_dir, s)
        if "\n" not in s and os.path.isfile(cand):
            return parse_bibliography_file(cand)
        return parse_plain_text(s)
    if isinstance(value, list):
        if not value:
            return [], ["bibliography list is empty"]
        if all(isinstance(x, dict) for x in value):
            return parse_csl(value)
        if all(isinstance(x, str) for x in value):
            joined = "\n".join(value)
            if "@" in joined and re.search(r"@\s*\w+\s*[{(]", joined):
                return parse_bibtex(joined)
            if re.search(r"^TY\s{2,}-", joined, re.M):
                return parse_ris(joined)
            if re.search(r"^%0\s+", joined, re.M):
                return parse_endnote(joined)
            return parse_plain_text(joined)
        # mixed: parse dicts, stringify others
        dicts = [x for x in value if isinstance(x, dict)]
        entries, w = parse_csl(dicts) if dicts else ([], [])
        rest = [x for x in value if isinstance(x, str)]
        if rest:
            e2, w2 = parse_plain_text("\n".join(rest))
            entries += e2
            w += w2
        warnings += w
        return entries, warnings
    if isinstance(value, dict):
        if isinstance(value.get("entries"), list):
            return parse_csl(value["entries"])
        if isinstance(value.get("items"), list):
            return parse_csl(value["items"])
        # mapping key -> entry dict
        if all(isinstance(v, dict) for v in value.values()):
            items = []
            for k, v in value.items():
                v = dict(v)
                v.setdefault("id", k)
                items.append(v)
            return parse_csl(items)
        return parse_csl([value])
    return [], [f"unsupported bibliography type: {type(value).__name__}"]


def parse_bibliography_file(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:
        return [], [f"cannot read bibliography file {path}: {exc}"]
    ext = os.path.splitext(path)[1].lower()
    if ext == ".bib":
        return parse_bibtex(text)
    if ext == ".ris":
        return parse_ris(text)
    if ext == ".enw":
        return parse_endnote(text)
    if ext == ".json":
        try:
            return parse_csl(json.loads(text))
        except Exception as exc:
            return [], [f"invalid JSON bibliography {path}: {exc}"]
    return parse_plain_text(text)


def merge_fields(primary, secondary):
    """Fill empty fields of primary from secondary; keep primary identity."""
    out = dict(primary)
    for k in ("title", "year", "journal", "booktitle", "publisher", "address",
              "volume", "issue", "pages", "doi", "url", "abstract"):
        if not out.get(k) and secondary.get(k):
            out[k] = secondary[k]
    if not out.get("authors") and secondary.get("authors"):
        out["authors"] = secondary["authors"]
    if not out.get("keywords") and secondary.get("keywords"):
        out["keywords"] = secondary["keywords"]
    out["warnings"] = list(dict.fromkeys((primary.get("warnings") or []) +
                                         (secondary.get("warnings") or [])))
    return out
