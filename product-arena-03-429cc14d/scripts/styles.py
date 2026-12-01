"""Reference formatting for GB/T 7714-2015 and APA 7, plus in-text markers."""
import re
from textutil import has_cjk


def _fam(a):
    return (a.get("family") or a.get("raw") or "").strip()


def _initials(given):
    parts = re.split(r"[\s\-\.]+", given or "")
    out = []
    for p in parts:
        p = p.strip()
        if p:
            out.append(p[0].upper())
    return " ".join(out)


def _is_latin(name):
    return bool(re.search(r"[A-Za-z]", name or ""))


def format_authors_gb(entry, max_n=3):
    authors = entry.get("authors") or []
    names = []
    for a in authors:
        fam = _fam(a)
        if not fam:
            continue
        if has_cjk(fam):
            names.append(fam)
        else:
            ini = _initials(a.get("given", ""))
            names.append((fam.upper() + (" " + ini if ini else "")).strip())
    if not names:
        return ""
    if len(names) > max_n:
        suffix = "等" if entry.get("language") == "zh" else "et al"
        return ", ".join(names[:max_n]) + ", " + suffix
    return ", ".join(names)


def format_authors_apa(entry, max_n=20):
    authors = entry.get("authors") or []
    names = []
    for a in authors:
        fam = _fam(a)
        if not fam:
            continue
        if has_cjk(fam):
            names.append(fam)
        else:
            ini = _initials(a.get("given", ""))
            ini = ini.replace(" ", ". ")
            names.append(f"{fam}, {ini}." if ini else fam)
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) > max_n:
        return ", ".join(names[:max_n - 1]) + ", ... " + names[-1]
    return ", ".join(names[:-1]) + ", & " + names[-1]


def _pages(p):
    p = (p or "").strip()
    p = p.replace("--", "-").replace("—", "-")
    return p


def _doi_tail(entry):
    d = entry.get("doi")
    if d:
        return f" DOI: {d}." if entry.get("language") == "zh" else f" https://doi.org/{d}"
    return ""


TYPE_TAG = {
    "article": "J", "book": "M", "inproceedings": "C", "incollection": "M",
    "thesis": "D", "report": "R", "web": "EB/OL", "misc": "Z",
}


def format_entry_gb(entry, number=None):
    tag = TYPE_TAG.get(entry.get("type"), "Z")
    au = format_authors_gb(entry)
    title = entry.get("title") or "(untitled)"
    year = entry.get("year") or "n.d."
    head = f"{au}. " if au else ""
    if entry.get("type") == "article":
        venue = entry.get("journal") or ""
        vol = entry.get("volume") or ""
        iss = entry.get("issue") or ""
        pages = _pages(entry.get("pages"))
        vi = vol
        if iss:
            vi += f"({iss})"
        tail = venue
        if year:
            tail += f", {year}" if tail else year
        if vi:
            tail += f", {vi}"
        if pages:
            tail += f": {pages}"
        body = f"{head}{title}[{tag}]. {tail}.{_doi_tail(entry)}"
    elif entry.get("type") in ("book", "incollection"):
        pub = entry.get("publisher") or ""
        addr = entry.get("address") or ""
        place = f"{addr}: {pub}" if addr and pub else (pub or addr)
        tail = ", ".join(x for x in (place, year) if x)
        body = f"{head}{title}[{tag}]. {tail}."
    elif entry.get("type") == "inproceedings":
        bt = entry.get("booktitle") or ""
        pages = _pages(entry.get("pages"))
        pub = entry.get("publisher") or ""
        addr = entry.get("address") or ""
        place = f"{addr}: {pub}" if addr and pub else (pub or addr)
        tail = f"{bt}."
        if place:
            tail += f" {place},"
        tail += f" {year}"
        if pages:
            tail += f": {pages}"
        body = f"{head}{title}[{tag}]//{tail}." + _doi_tail(entry)
    elif entry.get("type") == "thesis":
        pub = entry.get("publisher") or entry.get("address") or ""
        tail = ", ".join(x for x in (pub, year) if x)
        body = f"{head}{title}[{tag}]. {tail}."
    elif entry.get("type") == "web":
        body = f"{head}{title}[{tag}]. ({year}). {entry.get('url','')}."
    else:
        venue = entry.get("journal") or entry.get("publisher") or ""
        tail = ", ".join(x for x in (venue, year) if x)
        body = f"{head}{title}[{tag}]. {tail}.{_doi_tail(entry)}"
    body = re.sub(r"\s+", " ", body).replace(" .", ".").strip()
    return body


def format_entry_apa(entry):
    au = format_authors_apa(entry)
    year = entry.get("year") or "n.d."
    title = entry.get("title") or "(untitled)"
    head = f"{au} ({year}). " if au else f"({year}). "
    if entry.get("type") == "article":
        venue = entry.get("journal") or ""
        vol = entry.get("volume") or ""
        iss = entry.get("issue") or ""
        pages = _pages(entry.get("pages"))
        vi = vol + (f"({iss})" if iss else "")
        tail = venue
        if vi:
            tail += f", {vi}"
        if pages:
            tail += f", {pages}"
        body = f"{head}{title}. {tail}."
        if entry.get("doi"):
            body += f" https://doi.org/{entry['doi']}"
    elif entry.get("type") in ("book", "incollection"):
        body = f"{head}{title}. {entry.get('publisher','')}."
    elif entry.get("type") == "inproceedings":
        bt = entry.get("booktitle") or ""
        pages = _pages(entry.get("pages"))
        body = f"{head}{title}. In {bt}"
        if pages:
            body += f" (pp. {pages})"
        body += f". {entry.get('publisher','')}."
    elif entry.get("type") == "web":
        body = f"{head}{title}. {entry.get('url','')}"
    else:
        body = f"{head}{title}."
    body = re.sub(r"\s+", " ", body).replace(" .", ".").strip()
    return body


def format_reference(entry, style, number=None):
    if style == "apa":
        return format_entry_apa(entry)
    return format_entry_gb(entry, number)


def _short_author(entry):
    authors = entry.get("authors") or []
    fams = [_fam(a) for a in authors if _fam(a)]
    if not fams:
        t = (entry.get("title") or "Anon").strip()
        return t.split()[0] if t else "Anon"
    if len(fams) == 1:
        return fams[0]
    if len(fams) == 2:
        sep = "和" if has_cjk(fams[0]) else " & "
        return f"{fams[0]}{sep}{fams[1]}"
    sep = "等" if has_cjk(fams[0]) else " et al."
    return f"{fams[0]}{sep}"


def intext_marker(entry, style, number):
    if style in ("gb7714", "numeric", "footnote") or style not in ("apa", "author_year"):
        return f"[{number}]"
    year = entry.get("year") or "n.d."
    return f"({_short_author(entry)}, {year})"


def format_numeric_marker(nums):
    nums = sorted(set(nums))
    if not nums:
        return ""
    parts, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        if j - i >= 2:
            parts.append(f"{nums[i]}-{nums[j]}")
        elif j > i:
            parts.append(f"{nums[i]},{nums[j]}")
        else:
            parts.append(str(nums[i]))
        i = j + 1
    return "[" + ",".join(parts) + "]"
