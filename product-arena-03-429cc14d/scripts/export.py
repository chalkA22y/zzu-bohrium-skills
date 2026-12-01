"""Export normalized entries back to BibTeX and RIS."""
import re

BIB_TYPE = {
    "article": "article", "book": "book", "inproceedings": "inproceedings",
    "incollection": "incollection", "thesis": "phdthesis", "report": "techreport",
    "web": "online", "misc": "misc",
}
RIS_TYPE = {
    "article": "JOUR", "book": "BOOK", "inproceedings": "CPAPER",
    "incollection": "CHAP", "thesis": "THES", "report": "RPRT", "web": "ELEC",
    "misc": "GEN",
}
ENDNOTE_TYPE = {
    "article": "Journal Article", "book": "Book", "inproceedings": "Conference Proceedings",
    "incollection": "Book Section", "thesis": "Thesis", "report": "Report",
    "web": "Web Page", "misc": "Generic",
}


def _bib_id(entry, i):
    raw = entry.get("id") or f"ref{i + 1}"
    return re.sub(r"[^A-Za-z0-9_:.\-]", "_", str(raw)) or f"ref{i + 1}"


def _author_bib(entry):
    parts = []
    for a in entry.get("authors") or []:
        fam = a.get("family") or a.get("raw") or ""
        giv = a.get("given") or ""
        if not fam:
            continue
        parts.append(f"{fam}, {giv}" if giv else fam)
    return " and ".join(parts)


def _esc(s):
    return (s or "").replace("{", "").replace("}", "")


def to_bibtex(entries):
    out = []
    for i, e in enumerate(entries):
        typ = BIB_TYPE.get(e.get("type"), "misc")
        fields = [
            ("author", _author_bib(e)), ("title", e.get("title")),
            ("journal", e.get("journal")), ("booktitle", e.get("booktitle")),
            ("year", e.get("year")), ("volume", e.get("volume")),
            ("number", e.get("issue")), ("pages", e.get("pages")),
            ("publisher", e.get("publisher")), ("address", e.get("address")),
            ("doi", e.get("doi")), ("url", e.get("url")),
            ("keywords", ", ".join(e.get("keywords") or [])),
        ]
        body = [f"  {k} = {{{_esc(v)}}}" for k, v in fields if v]
        out.append(f"@{typ}{{{_bib_id(e, i)},\n" + ",\n".join(body) + "\n}")
    return "\n\n".join(out) + ("\n" if out else "")


def to_ris(entries):
    out = []
    for e in entries:
        lines = [f"TY  - {RIS_TYPE.get(e.get('type'), 'GEN')}"]
        for a in e.get("authors") or []:
            fam = a.get("family") or a.get("raw") or ""
            giv = a.get("given") or ""
            lines.append(f"AU  - {fam}, {giv}".rstrip(", "))
        def add(tag, key):
            if e.get(key):
                lines.append(f"{tag}  - {e[key]}")
        add("TI", "title")
        add("JO", "journal")
        add("T2", "booktitle")
        add("PY", "year")
        add("VL", "volume")
        add("IS", "issue")
        if e.get("pages"):
            lines.append(f"SP  - {e['pages']}")
        add("PB", "publisher")
        add("CY", "address")
        add("DO", "doi")
        add("UR", "url")
        for k in e.get("keywords") or []:
            lines.append(f"KW  - {k}")
        if e.get("abstract"):
            lines.append(f"AB  - {e['abstract']}")
        lines.append("ER  - ")
        out.append("\n".join(lines))
    return "\n\n".join(out) + ("\n" if out else "")


def to_endnote(entries):
    """Export normalized entries to the EndNote tagged (.enw) format."""
    out = []
    for e in entries:
        lines = [f"%0 {ENDNOTE_TYPE.get(e.get('type'), 'Generic')}"]
        for a in e.get("authors") or []:
            fam = a.get("family") or a.get("raw") or ""
            giv = a.get("given") or ""
            if fam:
                lines.append(f"%A {fam}, {giv}".rstrip(", "))
        def add(tag, key):
            if e.get(key):
                lines.append(f"{tag} {e[key]}")
        add("%T", "title")
        add("%J", "journal")
        add("%B", "booktitle")
        add("%D", "year")
        add("%V", "volume")
        add("%N", "issue")
        add("%P", "pages")
        add("%I", "publisher")
        add("%C", "address")
        add("%R", "doi")
        add("%U", "url")
        add("%X", "abstract")
        for k in e.get("keywords") or []:
            lines.append(f"%K {k}")
        out.append("\n".join(lines))
    return "\n\n".join(out) + ("\n" if out else "")
