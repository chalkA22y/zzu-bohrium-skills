"""Load and normalize an evaluation case from /input (or an example dir).

The hidden cases are not assumed to have a fixed schema. We search for the
manuscript, bibliography, target style, language and any explicit claim/source
requests by key-name heuristics, and we fall back to files present in the input
directory. Missing inputs are reported, never fabricated.
"""
import json
import os
import re

from parse_bib import parse_bibliography, parse_bibliography_file
from docio import extract_text_file

MANU_KEYS = ["manuscript", "manuscript_text", "draft", "draft_text", "paper",
             "paper_text", "article_text", "source_text", "source_document",
             "input_text", "text", "content", "body", "document", "full_text",
             "main_text", "main_document", "raw_text", "manuscript_file",
             "manuscript_path", "draft_file", "paper_file", "article_file",
             "source_document_file", "paper_path"]
BIB_KEYS = ["references", "bibliography", "reference_list", "ref_list", "refs",
            "literature", "literature_list", "sources", "library",
            "reference_library", "reference_database", "bib", "bibtex", "bib_entries",
            "ris", "citations", "reference_entries", "endnote", "zotero",
            "references_file", "bibliography_file", "bibtex_file", "ris_file",
            "refs_file", "literature_file", "reference_file", "library_file"]
STYLE_KEYS = ["target_style", "citation_style", "style", "reference_style",
              "citation_format", "target_format", "format", "standard", "output_style",
              "citation_system", "referencing_style", "citation_standard"]
LANG_KEYS = ["language", "lang", "manuscript_language", "locale"]
CASE_KEYS = ["case_id", "caseId", "task_id", "case_name", "experiment_id"]
CLAIM_KEYS = ["claims", "citation_requests", "sentences_to_cite", "assertions",
              "evidence_requests", "citations_to_insert", "cite_requests",
              "sentence_claims", "cite_sources", "citation_needs"]
CONTRACT_KEYS = ["output_contract", "output_schema", "result_contract"]


def _read(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _walk(obj, path=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield path + (str(k),), k, v
            yield from _walk(v, path + (str(k),))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield path + (f"[{i}]",), str(i), v
            yield from _walk(v, path + (f"[{i}]",))


def _find_all(raw, key_names):
    names = {n.lower() for n in key_names}
    hits = []
    for path, key, value in _walk(raw):
        if str(key).lower() in names and value not in (None, "", [], {}):
            hits.append((path, value))
    return hits


def _read_any(path):
    low = path.lower()
    try:
        if low.endswith((".pdf", ".docx", ".doc", ".html", ".htm")):
            return extract_text_file(path)[0]
        return _read(path)
    except OSError:
        return ""


def _text_from_value(value, input_dir):
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return ""
        cand = os.path.join(input_dir, s)
        if "\n" not in s and len(s) < 300 and os.path.isfile(cand):
            return _read_any(cand)
        return value
    if isinstance(value, dict):
        for k in ("text", "content", "body", "raw_text", "full_text", "value"):
            if isinstance(value.get(k), str):
                return value[k]
        for k in ("path", "file", "filename", "source_file"):
            if isinstance(value.get(k), str):
                cand = os.path.join(input_dir, value[k])
                if os.path.isfile(cand):
                    return _read_any(cand)
        if isinstance(value.get("paragraphs"), list):
            return "\n\n".join(str(p) for p in value["paragraphs"])
        # join all string leaves
        parts = [v for _, k, v in _walk(value) if isinstance(v, str) and len(v) > 40]
        return "\n\n".join(parts)
    if isinstance(value, list):
        if all(isinstance(x, str) for x in value):
            return "\n\n".join(value)
        parts = []
        for item in value:
            t = _text_from_value(item, input_dir)
            if t:
                parts.append(t)
        return "\n\n".join(parts)
    return ""


def _find_manuscript(raw, input_dir):
    # Explicit manuscript keys win over generic text/body keys regardless of
    # where they appear in the JSON tree (avoids picking a reference's text field).
    strong = [k for k in MANU_KEYS if k not in ("text", "content", "body", "full_text")]
    generic = ["text", "content", "body", "full_text"]
    for group in (strong, generic):
        for key in group:
            for path, value in _find_all(raw, [key]):
                text = _text_from_value(value, input_dir)
                if text and len(text.strip()) >= 20:
                    return text, ".".join(path)
    # fallback: file in input dir
    if not os.path.isdir(input_dir):
        return "", ""
    for name in sorted(os.listdir(input_dir)):
        low = name.lower()
        if any(t in low for t in ("manuscript", "draft", "paper", "article")) and \
                low.endswith((".md", ".txt", ".tex", ".html", ".pdf", ".docx")):
            return _read_any(os.path.join(input_dir, name)), name
    for name in sorted(os.listdir(input_dir)):
        if name.lower().endswith((".md", ".txt", ".pdf", ".docx")) and name.lower() not in ("task.md",):
            return _read_any(os.path.join(input_dir, name)), name
    return "", ""


def _find_bibliography(raw, input_dir):
    collected = []
    strong = [k for k in BIB_KEYS if k not in ("sources", "citations")]
    generic = ["sources", "citations"]
    for group in (strong, generic):
        for key in group:
            for path, value in _find_all(raw, [key]):
                entries, warnings = parse_bibliography(value, input_dir)
                collected += warnings
                if entries:
                    return entries, collected, ".".join(path)
    # fallback: bibliography files
    priority = [".bib", ".ris", ".json"]
    if not os.path.isdir(input_dir):
        if not collected:
            collected = ["input directory does not exist"]
        return [], collected, ""
    files = sorted(os.listdir(input_dir))
    for ext in priority:
        for name in files:
            low = name.lower()
            if low.endswith(ext) and any(t in low for t in ("ref", "bib", "literature", "source")):
                entries, warnings = parse_bibliography_file(os.path.join(input_dir, name))
                collected += warnings
                if entries:
                    return entries, collected, name
    if not collected:
        collected = ["no bibliography found in case.json or input directory"]
    return [], collected, ""


def _find_scalar(raw, keys):
    for path, value in _find_all(raw, keys):
        if isinstance(value, (str, int, float)):
            return str(value), ".".join(path)
        if isinstance(value, dict):
            for k in ("name", "value", "style", "standard"):
                if isinstance(value.get(k), str):
                    return value[k], ".".join(path) + "." + k
    return "", ""


def _find_claims(raw):
    claims, provenance = [], ""
    for path, value in _find_all(raw, CLAIM_KEYS):
        provenance = ".".join(path)
        if isinstance(value, list):
            for i, item in enumerate(value):
                if isinstance(item, dict):
                    sent = next((item.get(k) for k in
                                 ("sentence", "text", "claim", "quote", "span") if item.get(k)), "")
                    src = next((item.get(k) for k in
                                ("source", "sources", "source_ids", "ref", "refs", "key",
                                 "reference", "cite", "target") if item.get(k)), "")
                    if sent:
                        claims.append({"text": str(sent), "source": src if src else "",
                                       "index": i})
                elif isinstance(item, str):
                    claims.append({"text": item, "source": "", "index": i})
        elif isinstance(value, dict):
            for sent, src in value.items():
                claims.append({"text": str(sent), "source": src if src else "",
                               "index": len(claims)})
        break
    return claims, provenance


def _find_contract(raw):
    for path, value in _find_all(raw, CONTRACT_KEYS):
        return value, ".".join(path)
    return None, ""


def infer_style(target_style, task_text, manuscript, language):
    blob = (target_style + " " + (task_text or "")).lower()
    if re.search(r"gb/?t\s*7714|国标|顺序编码|numeric|数字编号|温哥华|vancouver", blob):
        return "gb7714"
    if re.search(r"\bapa\b", blob):
        return "apa"
    if re.search(r"author[- ]?year|著者[-—]?出版年|著者年|harvard|哈佛", blob):
        return "author_year"
    if re.search(r"footnote|脚注|尾注|endnote", blob):
        return "footnote"
    m = re.search(r"chicago|mla|ieee|acs|nature", blob)
    if m:
        # an unsupported named style: echo only the style token (rendered with
        # the GB/T layout), never the whole task/manuscript blob
        return m.group(0)
    if language == "zh":
        return "gb7714"
    return "apa"


def load_case(input_dir):
    """Return a normalized case dict plus a list of load warnings."""
    warnings = []
    case_path = os.path.join(input_dir, "case.json")
    raw = {}
    if os.path.isfile(case_path):
        try:
            raw = json.loads(_read(case_path))
        except Exception as exc:
            warnings.append(f"case.json is not valid JSON: {exc}")
    else:
        warnings.append("case.json not found in input directory")
    task_text = ""
    for name in ("task.md", "TASK.md", "task.txt"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            task_text = _read(p)
            break
    if not task_text:
        warnings.append("task.md not found in input directory")

    case_id, case_id_path = _find_scalar(raw, CASE_KEYS)
    if not case_id and isinstance(raw, dict):
        for k in ("id", "name", "title"):
            if isinstance(raw.get(k), (str, int, float)) and str(raw.get(k)).strip():
                case_id, case_id_path = str(raw[k]), k
                break
    if not case_id:
        case_id = os.path.basename(os.path.abspath(input_dir)) or "case"

    manuscript, manuscript_source = _find_manuscript(raw, input_dir)
    if manuscript_source.lower().endswith(".pdf") and len(manuscript.strip()) < 80:
        warnings.append("PDF manuscript yielded little text; it may be scanned or use CID fonts. Review/OCR is required.")
    references, bib_warnings, bib_source = _find_bibliography(raw, input_dir)
    warnings += bib_warnings
    target_style, style_path = _find_scalar(raw, STYLE_KEYS)
    language, _ = _find_scalar(raw, LANG_KEYS)
    claims, claims_source = _find_claims(raw)
    contract, contract_path = _find_contract(raw)

    if not language:
        from textutil import cjk_ratio
        language = "zh" if cjk_ratio(manuscript) >= 0.10 else "en"
    style = infer_style(target_style, task_text, manuscript, language)

    return {
        "raw": raw,
        "case_id": case_id,
        "case_id_path": case_id_path,
        "manuscript": manuscript,
        "manuscript_source": manuscript_source,
        "references": references,
        "bib_source": bib_source,
        "claims": claims,
        "claims_source": claims_source,
        "target_style_raw": target_style,
        "target_style_path": style_path,
        "style": style,
        "language": language,
        "task_text": task_text,
        "output_contract": contract,
        "output_contract_path": contract_path,
        "warnings": warnings,
        "input_dir": input_dir,
    }
