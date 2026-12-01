"""Source metadata extraction with explicit 'not found' semantics."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

AFFIL_WORDS = ("university", "universiteit", "universitat", "université",
               "universidad", "universität", "department", "institute", "institut",
               "college", "school", "laboratory", "lab", "centre", "center",
               "hospital", "academy", "research", "faculty", "division", "campus",
               "street", "road", "avenue", "@", "http", "www.", "inc.", "ltd",
               "vrije", "computational", "biology", "engineering", "science",
               "sciences", "datafair")
FUNCTION_WORDS = {"of", "the", "and", "for", "in", "on", "at", "to", "a", "an",
                  "with", "by", "from", "as", "is", "are"}
PARTICLES = {"van", "von", "de", "der", "den", "da", "del", "la", "le", "di", "bin"}
LOCATION_STOP = {"chapel hill", "la jolla", "new york", "san francisco",
                 "los angeles", "oakland", "california", "spain", "switzerland",
                 "netherlands", "geneva", "barcelona", "amsterdam", "maastricht",
                 "leiden", "boston", "london", "paris", "berlin", "usa", "uk"}
LOCATION_WORDS = {"california", "spain", "switzerland", "netherlands", "geneva",
                  "barcelona", "amsterdam", "maastricht", "leiden", "oakland",
                  "jolla", "chapel", "hill", "bigcat", "nutrim", "usa", "uk",
                  "germany", "france", "italy", "canada", "australia", "japan",
                  "china", "texas", "york", "boston", "london"}
NAME_RE = re.compile(r"^[A-Z][A-Za-z'’\-]+(?: [A-Z]\.)?(?: [A-Z][A-Za-z'’\-]+)+$")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
ARXIV_RE = re.compile(r"arXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)
YEAR_RE = re.compile(r"\b(19[5-9]\d|20\d{2})\b")


def file_hash(path: Path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def _pdf_meta(path: Path):
    try:
        import pypdf  # type: ignore
        m = pypdf.PdfReader(str(path)).metadata or {}
        return {str(k).lstrip("/").lower(): str(v) for k, v in m.items() if v}
    except Exception:
        return {}


def _looks_name(line: str):
    line = line.strip()
    if not line or len(line) > 70 or any(c.isdigit() for c in line):
        return False
    low = line.lower()
    if any(w in low for w in AFFIL_WORDS):
        return False
    if low.replace(",", "").strip(" .") in LOCATION_STOP:
        return False
    words = [w for w in re.split(r"\s+", line) if w]
    if not (2 <= len(words) <= 4):
        return False
    caps = 0
    for w in words:
        w2 = w.strip(".,;:")
        if not w2:
            continue
        if w2.lower() in FUNCTION_WORDS:
            return False
        if w2.lower() in LOCATION_WORDS:
            return False
        if w2.lower() in PARTICLES:
            caps += 1
            continue
        if not w2[0].isupper():
            return False
        caps += 1
    return caps == len(words)


def _is_affiliation(line: str):
    low = line.lower()
    return any(w in low for w in AFFIL_WORDS) or low.strip(" .,") in LOCATION_STOP


def _title_from_text(pages):
    if not pages:
        return None
    lines = [ln.strip() for ln in pages[0].get("text", "").split("\n")]
    for ln in lines[:20]:
        m = re.match(r"^#{1,6}\s+(.+)$", ln)
        if m and 3 <= len(m.group(1).strip()) <= 300:
            return m.group(1).strip()
    lines = [ln for ln in lines if ln]
    buf = []
    for i, ln in enumerate(lines[:12]):
        low = ln.lower()
        if low.startswith(("abstract", "summary", "introduction")):
            break
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if (_looks_name(ln) and len(ln.split()) <= 3
                and (_is_affiliation(nxt) or _looks_name(nxt))):
            break
        if len(ln) >= 3:
            buf.append(ln)
        if len(" ".join(buf)) > 280:
            break
    title = " ".join(buf).strip(" .")
    if 8 <= len(title) <= 300:
        return title
    return None


def _authors_from_text(pages):
    if not pages:
        return []
    lines = [ln.strip() for ln in pages[0].get("text", "").split("\n")]
    lines = [ln for ln in lines if ln]
    cand = []
    for ln in lines[:140]:
        low = ln.lower()
        if low.startswith(("abstract", "summary", "introduction")):
            break
        if "@" in ln or len(ln) > 160:
            continue
        if _is_affiliation(ln):
            continue
        if _looks_name(ln) and len(ln.split()) <= 3:
            cand.append(ln)
    names = []
    for ln in cand:
        ln = re.sub(r"\d", "", ln)
        for part in re.split(r",|\band\b|;", ln):
            part = part.strip(" .")
            if 3 <= len(part) <= 60 and re.search(r"[A-Z][a-z]", part):
                names.append(part)
    # de-duplicate preserving order
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    return out[:25]


def extract_provenance(path: Path, pages, doc, case_id: str):
    meta = _pdf_meta(path) if path.suffix.lower() == ".pdf" else {}
    text0 = "\n".join(p.get("text", "") for p in pages[:2])
    all_text = doc.get("text", "")
    title = meta.get("title") or _title_from_text(pages)
    if title:
        title = re.sub(r"\s+", " ", title).strip()
    authors = []
    if meta.get("author"):
        authors = [a.strip() for a in re.split(r";|,| and ", meta["author"]) if a.strip()]
    if not authors:
        authors = _authors_from_text(pages)
    year = None
    for key in ("creationdate", "moddate"):
        m = YEAR_RE.search(meta.get(key, ""))
        if m:
            year = int(m.group(1))
            break
    if year is None:
        m = YEAR_RE.search(text0)
        if m:
            year = int(m.group(1))
    doi = None
    doi_scope = (pages[0].get("text", "") if pages else "") or all_text
    m = DOI_RE.search(doi_scope)
    if m:
        doi = m.group(1).rstrip(".,;")
    arxiv = None
    m = ARXIV_RE.search(all_text)
    if m:
        arxiv = m.group(1)
    venue = None
    for pat in (r"(Proceedings of [^\n.]{3,120})", r"(Journal of [^\n.]{3,120})",
                r"(Nature [A-Z][A-Za-z ]{2,40})", r"(Science [A-Z][A-Za-z ]{2,40})"):
        m = re.search(pat, text0)
        if m:
            venue = m.group(1).strip()
            break
    digest = file_hash(path)
    prov = {
        "case_id": case_id,
        "source_file": path.name,
        "source_kind": "pdf" if path.suffix.lower() == ".pdf" else "text",
        "source_sha256": digest,
        "version": ("sha256:" + digest[:12]) if digest else None,
        "title": title,
        "authors": authors,
        "year": year,
        "doi": doi,
        "arxiv_id": arxiv,
        "venue": venue,
        "publisher_metadata": {k: meta[k] for k in ("creator", "producer", "subject")
                               if k in meta},
    }
    missing = [k for k in ("title", "authors", "year", "doi") if not prov[k]]
    prov["not_reported"] = missing
    prov["note"] = ("Fields listed in not_reported could not be found in the "
                    "embedded PDF metadata or the first two pages; they are left "
                    "null rather than guessed.")
    return prov
