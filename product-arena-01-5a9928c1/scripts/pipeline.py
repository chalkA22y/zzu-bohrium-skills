"""End-to-end pipeline for the literature-translation skill.

    python3 scripts/pipeline.py \
        --case /input/case.json \
        --out /app/output/result.json \
        [--translations TRANSLATIONS.json] \
        [--glossary GLOSSARY.tsv] \
        [--workdir /app/work]

Two modes:

* **scaffold mode** (no ``--translations``): read the case, extract the source,
  segment it, extract glossary candidates and emit a translation worksheet.
  ``status`` is ``needs_translation``; nothing is invented.
* **assemble mode** (``--translations`` given): verify the model's paragraph
  translations deterministically and write the final bilingual ``result.json``
  plus ``bilingual.md``.

The script never fabricates translations.  Missing material, scanned PDFs and
empty text all produce an honest ``status`` + ``uncertainty`` entry.
"""

from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pdftext  # noqa: E402
import segment as segment_mod  # noqa: E402
import glossary as glossary_mod  # noqa: E402
import protect as protect_mod  # noqa: E402
import verify as verify_mod  # noqa: E402

MATERIAL_KEYS = [
    "material", "document", "source", "sources", "file", "files", "pdf",
    "pdf_path", "input", "inputs", "paper", "article", "text_path",
]
TEXT_KEYS = ["text", "content", "raw_text", "body", "fulltext", "full_text"]


def _now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _rel(path, base):
    """Path relative to the case directory (portable, never absolute)."""
    try:
        if base:
            rp = os.path.relpath(path, base)
            if not rp.startswith(".."):
                return rp
    except Exception:
        pass
    return os.path.basename(path)


def _find_case_json(arg):
    if arg and os.path.exists(arg):
        return arg
    for cand in ("/input/case.json", "/app/work/case.json", "case.json",
                 os.path.join(os.getcwd(), "case.json")):
        if os.path.exists(cand):
            return cand
    return None


def _collect_materials(case, case_dir):
    """Return ordered list of candidate source file paths + inline text.

    Explicit references in the case win; a directory scan is only a fallback
    (and skips generated artifacts so re-runs do not swallow their own output).
    """
    files = []
    for key in MATERIAL_KEYS:
        val = case.get(key)
        files.extend(_flatten_paths(val))
    inline = ""
    for key in TEXT_KEYS:
        if isinstance(case.get(key), str) and case[key].strip():
            inline = case[key]
            break
    # Only fall back to a directory scan when nothing was referenced inline or
    # by path; otherwise our own emitted batch/answer files would be re-read as
    # source material on the next run.
    if not files and not inline and case_dir and os.path.isdir(case_dir):
        skip_dirs = {"output", "outputs", "out", "work", "evidence", "__pycache__",
                     "expected_output", "batches", ".git"}
        skip_names = {"case.json", "task.md", "config.json", "readme.md",
                      "skill.md", "bilingual.md",
                      "translation_worksheet.md", "result.json"}
        for root, dirs, names in os.walk(case_dir):
            dirs[:] = [d for d in dirs if d.lower() not in skip_dirs]
            for n in names:
                low = n.lower()
                if low in skip_names or low.startswith("batch_"):
                    continue
                if low.endswith((".pdf", ".txt", ".md", ".tex")):
                    files.append(os.path.join(root, n))
    # de-dup preserving order
    seen, out, missing = set(), [], []
    for f in files:
        f = f if os.path.isabs(f) else os.path.join(case_dir or ".", f)
        f = os.path.normpath(f)
        if f in seen:
            continue
        seen.add(f)
        if os.path.exists(f):
            out.append(f)
        else:
            missing.append(f)
    return out, inline, missing


def _flatten_paths(val):
    out = []
    if isinstance(val, str):
        out.append(val)
    elif isinstance(val, dict):
        for k in ("path", "file", "filename", "href"):
            if isinstance(val.get(k), str):
                out.append(val[k])
    elif isinstance(val, list):
        for v in val:
            out.extend(_flatten_paths(v))
    return out


def _load_material(case, case_dir):
    files, inline, missing = _collect_materials(case, case_dir)
    warnings = []
    sources = []
    pages = []
    for m in missing:
        warnings.append("material file referenced but not found: %s" % m)
        sources.append({"path": _rel(m, case_dir), "backend": None, "ok": False,
                        "pages": 0, "page_method": None, "error": "file_not_found"})
    for f in files:
        if f.lower().endswith(".pdf"):
            res = pdftext.extract_pdf(f)
        else:
            res = pdftext.extract_text_file(f)
        sources.append({
            "path": _rel(f, case_dir),
            "backend": res.get("backend"),
            "ok": res.get("ok"),
            "pages": len(res.get("pages", [])),
            "page_method": res.get("page_method"),
            "error": res.get("error"),
        })
        warnings.extend(res.get("warnings", []))
        if res.get("ok"):
            for p in res["pages"]:
                pages.append({"page": p["page"], "text": p["text"],
                              "file": os.path.basename(f)})
    if inline and not pages:
        pages = [{"page": 1, "text": inline, "file": "<inline>"}]
        sources.append({"path": "<inline case text>", "backend": "inline",
                        "ok": True, "pages": 1, "page_method": "inline",
                        "error": None})
    return files, pages, sources, warnings


def _clean_translation(v):
    """Coerce a JSON value to a translation string; null/empty -> ''."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return _clean_translation(v.get("translation") or v.get("text")
                                  or v.get("zh") or v.get("译文"))
    return str(v)


def _load_translations(path):
    if not path:
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict) and "paragraphs" in data:
        # accept either {pid: text} or [{"id":..,"translation":..}]
        paras = data["paragraphs"]
        if isinstance(paras, list):
            return {str(p["id"]): _clean_translation(p)
                    for p in paras if isinstance(p, dict) and "id" in p}
        if isinstance(paras, dict):
            return {str(k): _clean_translation(v) for k, v in paras.items()
                    if isinstance(v, (str, dict))}
        return {}
    if isinstance(data, dict):
        return {str(k): _clean_translation(v) for k, v in data.items()
                if isinstance(v, (str, dict)) or v is None}
    if isinstance(data, list):
        return {str(p["id"]): _clean_translation(p)
                for p in data if isinstance(p, dict) and "id" in p}
    return {}


def _load_translations_dir(path):
    """Merge the agent's batch answers under ``path``.

    Accepts the canonical ``batch_NN.translations.json`` plus the common
    variants an agent may write instead (``batch_NN.json``, a single
    ``translations.json``).  The generated ``batches_index.json`` and untouched
    ``*.todo.json`` templates are ignored so a placeholder never becomes the
    translation.
    """
    if not path or not os.path.isdir(path):
        return {}
    merged = {}
    seen_files = set()
    patterns = ("**/*.translations.json", "**/batch_*.json", "**/translations.json")
    for pat in patterns:
        for f in sorted(glob.glob(os.path.join(path, pat), recursive=True)):
            base = os.path.basename(f)
            if base == "batches_index.json" or base.endswith(".todo.json"):
                continue
            if f in seen_files:
                continue
            seen_files.add(f)
            try:
                part = _load_translations(f)
            except Exception as exc:  # a broken batch must not kill the run
                sys.stderr.write("warning: could not read %s: %r\n" % (f, exc))
                continue
            merged.update({k: v for k, v in part.items()})
    return merged


def _make_batches(segments, budget_chars, max_batches):
    """Group consecutive segments so each batch fits the char budget.

    The char budget is widened automatically when the document would need more
    than ``max_batches`` model requests, so a long paper still fits the
    platform's request budget instead of being silently truncated.  Returns
    ``(batches, effective_cap)``.
    """
    if not segments:
        return [], int(budget_chars)
    total = sum(len(s["text"]) for s in segments)
    max_batches = max(1, int(max_batches))
    cap = max(int(budget_chars), -(-total // max_batches))

    def pack(c):
        batches, cur, cur_len = [], [], 0
        for s in segments:
            n = len(s["text"])
            if cur and cur_len + n > c:
                batches.append(cur)
                cur, cur_len = [], 0
            cur.append(s)
            cur_len += n
        if cur:
            batches.append(cur)
        return batches

    batches = pack(cap)
    # Greedy packing with a single oversized segment per batch can still exceed
    # max_batches; widen the cap until the request budget is actually honoured.
    while len(batches) > max_batches and cap < total:
        cap = min(total, max(cap + 1, cap * 2))
        batches = pack(cap)
    return batches, cap


def _write_batches(batches_dir, case_id, segments, masked, locked, candidates,
                   budget_chars=3000, max_batches=48, context_chars=600):
    """Emit one prompt + one answer template per batch (the translate step).

    This is the concrete hand-off that makes the model's translation a required
    step rather than an optional note: the agent must fill every
    ``batch_NN.translations.json`` and the assembler reads them back.
    """
    os.makedirs(batches_dir, exist_ok=True)
    batches, effective_cap = _make_batches(segments, budget_chars, max_batches)
    index = []
    for i, batch in enumerate(batches, 1):
        name = "batch_%02d" % i
        ids = [s["id"] for s in batch]
        prev = None
        first_pos = segments.index(batch[0])
        if first_pos > 0:
            prev = segments[first_pos - 1]
        next_head = None
        for s in segments[first_pos + len(batch):]:
            if s["kind"] in ("heading", "title"):
                next_head = s
                break
        lines = [
            "# Translation batch %02d/%02d — %s" % (i, len(batches), case_id),
            "",
            "Translate EVERY segment below into Chinese (zh). Rules:",
            "1. Output one entry per id; never drop, merge or reorder a segment.",
            "2. Copy every sentinel (⟦Txxxx⟧) through unchanged, once each.",
            "3. Use the locked glossary target on every occurrence.",
            "4. Keep numbers, units, citations and equation numbers exactly.",
            "5. If a span cannot be translated faithfully, keep the source and",
            "   prefix the entry with [UNTRANSLATED] and a short reason.",
            "",
            "## Locked glossary (global, enforce everywhere)",
        ]
        if locked:
            for k, v in locked.items():
                lines.append("- %s → %s" % (k, v["target"]))
        else:
            lines.append("- (none supplied; see candidate terms)")
        lines += ["", "## Context"]
        if prev:
            lines.append("Previous segment [%s|p%s|%s]: %s" % (
                prev["id"], prev["page"], prev["kind"],
                prev["text"][:context_chars]))
        lines.append("Next heading: %s" % (
            next_head["text"] if next_head else "(end of document)"))
        lines += ["", "## Segments to translate (masked)"]
        for s in batch:
            lines.append("")
            lines.append("### [%s] p%s · %s" % (s["id"], s["page"], s["kind"]))
            lines.append(masked[s["id"]])
        lines.append("")
        with open(os.path.join(batches_dir, name + ".md"), "w",
                  encoding="utf-8") as fh:
            fh.write("\n".join(lines))
        with open(os.path.join(batches_dir, name + ".todo.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({pid: None for pid in ids}, fh, ensure_ascii=False, indent=2)
        index.append({"batch": name, "segments": ids, "chars":
                      sum(len(s["text"]) for s in batch),
                      "prompt": name + ".md",
                      "answer": name + ".translations.json"})
    with open(os.path.join(batches_dir, "batches_index.json"), "w",
              encoding="utf-8") as fh:
        json.dump({
            "case_id": case_id,
            "batches": len(batches),
            "budget_chars_per_batch": budget_chars,
            "effective_chars_per_batch": effective_cap,
            "max_batches": max_batches,
            "request_budget_ok": len(batches) <= max_batches,
            "model_requests_reserved": 64 - len(batches),
            "note": ("Translate each answer file, keep sentinels, then assemble "
                     "with --translations-dir %s" % batches_dir),
            "items": index,
        }, fh, ensure_ascii=False, indent=2)
    return index


def _sentence_spans(text):
    """Deterministic sentence offsets inside one segment (for traceability)."""
    spans = []
    start = 0
    for m in re.finditer(r"[^.!?。！？]+[.!?。！？]+[\"'”’)\]]*\s*|[^.!?。！？]+$",
                         text):
        piece = m.group(0)
        if piece.strip():
            spans.append({"start": start, "end": start + len(piece),
                          "text": piece.strip()})
        start += len(piece)
    return spans


_STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "of", "to",
    "in", "on", "for", "and", "or", "by", "with", "what", "which", "who",
    "how", "why", "when", "where", "did", "does", "do", "that", "this", "it",
    "as", "at", "from", "much", "many", "there", "their", "its", "has", "have",
    "had", "not", "no", "yes", "about", "into", "than", "then", "also",
}


def _tokens(text):
    return {t for t in re.findall(r"[A-Za-z0-9\u4e00-\u9fff]+",
                                  (text or "").lower()) if t not in _STOPWORDS}


def retrieve_evidence(segments, question, top_k=3):
    """Rank paragraphs by lexical overlap with a question (deterministic).

    This is the "也给出依据" half: for any question about the paper, the
    supporting paragraphs are recovered from the source, not invented.
    """
    q = _tokens(question)
    if not q or not segments:
        return []
    scored = []
    for s in segments:
        if s["kind"] == "reference":
            continue
        inter = len(q & _tokens(s["text"]))
        if inter:
            scored.append((-inter, len(s["text"]), s["id"], s["page"], inter))
    scored.sort()
    return [{"paragraph": sid, "page": page, "score": inter}
            for _, _, sid, page, inter in scored[:top_k]]


def _normalize_questions(case):
    raw = case.get("questions") or case.get("qas") or case.get("qa") or []
    if isinstance(raw, (str, dict)):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        raw = []
    out = []
    for i, q in enumerate(raw, 1):
        if isinstance(q, str):
            out.append({"id": "Q%03d" % i, "question": q})
        elif isinstance(q, dict):
            text = q.get("question") or q.get("q") or q.get("text") or ""
            out.append({"id": str(q.get("id") or "Q%03d" % i), "question": text})
    return [q for q in out if q["question"].strip()]


def _answer_value(a):
    if isinstance(a, dict):
        v = a.get("answer")
        if v is None:
            v = a.get("translation") or a.get("text") or a.get("zh")
        return _clean_translation(v)
    return _clean_translation(a)


def _load_answers(path):
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return {}
    if isinstance(data, dict) and isinstance(data.get("answers"), list):
        return {str(a.get("id")): _answer_value(a) for a in data["answers"]
                if isinstance(a, dict) and a.get("id")}
    if isinstance(data, dict):
        return {str(k): _clean_translation(v) for k, v in data.items()
                if k not in ("answers",)}
    if isinstance(data, list):
        return {str(a.get("id")): _answer_value(a) for a in data
                if isinstance(a, dict) and a.get("id")}
    return {}


def _apply_output_contract(contract, result):
    """Ensure every field the platform's output_contract asks for exists."""
    notes = []
    if not contract:
        return notes
    fields = []
    if isinstance(contract, dict):
        for key in ("fields", "required_fields", "output_fields", "properties"):
            v = contract.get(key)
            if isinstance(v, dict):
                fields = list(v.keys())
            elif isinstance(v, list):
                fields = v
            if fields:
                break
    elif isinstance(contract, list):
        fields = contract
    missing = []
    for f in fields:
        if isinstance(f, dict):
            f = f.get("name") or f.get("field")
        if not f:
            continue
        if f not in result or result.get(f) is None:
            result[f] = None
            notes.append("output_contract field %r not produced by pipeline; set null" % f)
            missing.append(f)
    if missing:
        result["missing_fields"] = sorted(set(result.get("missing_fields", []) + missing))
    return notes



_KNOWN_SEMANTIC = {
    "case_id", "status", "language_pair", "paragraphs", "glossary",
    "verification", "sources", "uncertainty", "questions", "traceability",
    "efficiency", "document_structure", "protected_tokens", "source", "task",
    "answer_evidence", "missing_information", "output_contract_resolution",
}

_DEFAULT_CONTRACT = [
    "case_id", "status", "language_pair", "paragraphs", "glossary",
    "verification", "sources", "uncertainty",
]

_SEMANTIC_KEYWORDS = [
    ("translation", ("translat", "bilingual", "target_text", "译文", "翻译", "双语")),
    ("glossary", ("glossar", "terminolog", "term list", "术语")),
    ("questions", ("question", "answer", "q&a", "qa", "问答", "答案")),
    ("document_structure", ("structure", "section", "caption", "equation",
                            "reference", "标题", "章节", "图表", "公式", "参考文献", "结构")),
    ("verification", ("verif", "evidence", "quote", "citation", "校验", "核验", "证据", "引用")),
    ("paragraphs", ("paragraph", "段")),
    ("uncertainty", ("uncertain", "not reported", "未报告", "不确定")),
    ("sources", ("source", "file", "来源", "文件")),
    ("language_pair", ("language", "lang", "语言")),
    ("status", ("status", "状态")),
]


def _semantic_of(field, description, result_keys):
    """Resolve a contract field's meaning from explicit text, never from its name.

    Only two safe sources are used: (a) the field is already an exact output key
    we produce, or (b) the contract supplies a description whose wording names a
    capability.  An ambiguous name alone stays unresolved.
    """
    if field in result_keys and field in _KNOWN_SEMANTIC:
        return field, "exact_output_key"
    text = (description or "").lower()
    for sem, words in _SEMANTIC_KEYWORDS:
        if any(w.lower() in text for w in words):
            return sem, "description"
    return None, "unresolved"


def _normalize_contract_item(item):
    if isinstance(item, str):
        return {"field": item, "description": ""}
    if isinstance(item, dict):
        field = (item.get("field") or item.get("name") or item.get("key")
                 or item.get("json_key"))
        desc = (item.get("description") or item.get("semantic")
                or item.get("role") or item.get("meaning") or "")
        return {"field": field, "description": desc}
    return {"field": None, "description": ""}


def _contract_items(case):
    res = case.get("output_contract_resolution")
    items = []
    if isinstance(res, list):
        items = [_normalize_contract_item(x) for x in res]
    elif isinstance(res, dict):
        for k, v in res.items():
            d = _normalize_contract_item(v) if isinstance(v, dict) else {"field": k, "description": ""}
            d["field"] = d.get("field") or k
            items.append(d)
    if not items:
        contract = case.get("output_contract")
        fields = []
        if isinstance(contract, list):
            fields = contract
        elif isinstance(contract, dict):
            for key in ("fields", "required_fields", "output_fields", "properties"):
                val = contract.get(key)
                if isinstance(val, list):
                    fields = val
                    break
                if isinstance(val, dict):
                    fields = [dict(v, field=k) if isinstance(v, dict) else k
                              for k, v in val.items()]
                    break
            if not fields:
                fields = list(contract.keys())
        items = [_normalize_contract_item(x) for x in fields]
    items = [x for x in items if x.get("field")]
    if not items:
        items = [{"field": f, "description": ""} for f in _DEFAULT_CONTRACT]
    # de-duplicate by field, keep order
    seen, out = set(), []
    for it in items:
        if it["field"] in seen:
            continue
        seen.add(it["field"])
        out.append(it)
    return out


def _semantic_value(sem, result):
    if sem is None:
        return None
    if sem == "translation":
        return [{"id": p["id"], "page": p["page"], "quote": p["source"],
                 "translation": p["translation"]}
                for p in result["paragraphs"]]
    if sem == "status":
        return None  # filled after case_status is known
    return result.get(sem)


def _annotate_tables(segments, paragraphs):
    """Attach {table,row,column,value} to table header/row paragraphs."""
    table_id = None
    columns = []
    row_no = 0
    for s in segments:
        p = next(x for x in paragraphs if x["id"] == s["id"])
        if s["kind"] == "caption" and s["text"].strip().lower().startswith("table"):
            table_id = s["id"]
            columns = []
            row_no = 0
            continue
        if s["kind"] == "table_header":
            columns = [c.strip() for c in re.split(r"\s{2,}|\t+", s["text"].strip()) if c.strip()]
            p["table"] = table_id or s["id"]
            p["row"] = "header"
            p["column"] = columns
            p["value"] = columns
            continue
        if s["kind"] == "table_row":
            cells = [c.strip() for c in re.split(r"\s{2,}|\t+", s["text"].strip()) if c.strip()]
            row_no += 1
            p["table"] = table_id or s["id"]
            p["row"] = row_no
            p["column"] = columns if columns else ["c%d" % (i + 1) for i in range(len(cells))]
            p["value"] = cells
            continue
        if s["kind"] not in ("paragraph",):
            table_id = None
            columns = []


def _document_structure(segments, pages):
    def ref(s):
        return {"id": s["id"], "page": s["page"], "text": s["text"]}

    title = [ref(s) for s in segments if s["kind"] == "title"]
    headings = [ref(s) for s in segments if s["kind"] == "heading"]
    captions = [ref(s) for s in segments if s["kind"] == "caption"]
    equations = []
    for s in segments:
        if s["kind"] == "equation":
            m = re.search(r"\(\s*(\d+[a-z]?)\s*\)\s*$|\\tag\*?\{([^}]*)\}", s["text"])
            num = (m.group(1) or m.group(2)) if m else None
            e = ref(s)
            e["number"] = num
            equations.append(e)
    refs = [s for s in segments if s["kind"] == "reference"]
    # front matter between title and the Abstract heading (candidate authors)
    front = []
    abstract = []
    seen_abstract = False
    title_ids = {t["id"] for t in title}
    for s in segments:
        if s["kind"] == "heading" and s["text"].strip().lower() == "abstract":
            seen_abstract = True
            abstract.append(ref(s))
            continue
        if seen_abstract:
            if s["kind"] in ("heading",) and abstract:
                break
            if s["kind"] in ("paragraph",) and len(abstract) < 4:
                abstract.append(ref(s))
            continue
        if s["id"] not in title_ids and s["kind"] == "paragraph" and not front:
            front.append(ref(s))
    return {
        "page_count": len(pages),
        "title": title,
        "authors_candidates": front,
        "abstract": abstract,
        "sections": headings,
        "captions": captions,
        "equations": equations,
        "references": {"count": len(refs), "pages": sorted({s["page"] for s in refs}),
                       "entries": [ref(s) for s in refs[:20]]},
        "page_headers_footers": [],
        "notes": ("authors_candidates is the front-matter text between title and "
                  "Abstract (heuristic, not a claim); page headers/footers are not "
                  "separately extracted."),
    }


def _norm_text(t):
    return re.sub(r"\s+", " ", (t or "").replace("\u00ad", "")).strip()


def _answer_evidence(paragraphs, pages):
    page_text = {}
    for p in pages:
        page_text[p["page"]] = _norm_text(p["text"])
    full = _norm_text(" ".join(p["text"] for p in pages))
    checked = verified = 0
    quote_failures = []
    num_checked = num_verified = 0
    num_failures = []
    table_checked = table_verified = 0
    table_failures = []
    for p in paragraphs:
        if not (p.get("translation") or "").strip():
            continue
        checked += 1
        quote = _norm_text(p.get("source"))
        page = p.get("page")
        hay = page_text.get(page, "")
        if quote and (quote in hay or quote in full):
            verified += 1
        else:
            quote_failures.append({"id": p["id"], "page": page})
        nums = re.findall(r"[-+\u2212]?\d[\d,]*(?:\.\d+)?(?:[eE][-+\u2212]?\d+)?",
                          p.get("translation") or "")
        for n in nums:
            nn = n.replace("\u2212", "-").replace(",", "")
            num_checked += 1
            if nn and nn in quote.replace(",", ""):
                num_verified += 1
            else:
                num_failures.append({"id": p["id"], "number": n})
        if p.get("table") is not None:
            table_checked += 1
            cols = p.get("column") or []
            vals = p.get("value") or []
            ok = (len(cols) == len(vals) and p.get("row") is not None
                  and p.get("table") is not None)
            if ok:
                table_verified += 1
            else:
                table_failures.append({"id": p["id"], "column": cols, "value": vals})
    return {
        "checked": checked, "verified": verified,
        "quote_failures": quote_failures,
        "numbers_checked": num_checked, "numbers_verified": num_verified,
        "number_failures": num_failures,
        "table_checked": table_checked, "table_verified": table_verified,
        "table_failures": table_failures,
    }


def run(case_path, out_path, translations_path=None, glossary_path=None, workdir=None,
        batches_dir=None, translations_dir=None, batch_chars=3000, max_batches=48,
        answers_path=None):
    case_path = _find_case_json(case_path)
    case_dir = os.path.dirname(os.path.abspath(case_path)) if case_path else os.getcwd()
    case = {}
    case_error = None
    if case_path:
        try:
            with open(case_path, "r", encoding="utf-8") as fh:
                case = json.load(fh)
            if not isinstance(case, dict):
                case_error = ("case.json root is %s, expected a JSON object"
                              % type(case).__name__)
                case = {}
        except Exception as exc:
            case_error = "case.json could not be parsed: %r" % (exc,)
            case = {}
    task_md = None
    for cand in ("/input/task.md", os.path.join(case_dir, "task.md")):
        if os.path.exists(cand):
            try:
                with open(cand, "r", encoding="utf-8") as fh:
                    task_md = fh.read()
            except Exception:
                task_md = None
            break

    # Write a partial placeholder before any heavy extraction so a timeout or
    # kill still leaves a valid result on disk (overwritten on completion).
    early_id = case.get("case_id") or case.get("id") or (
        os.path.splitext(os.path.basename(case_path))[0] if case_path else "unknown")
    try:
        early_dir = os.path.dirname(os.path.abspath(out_path)) or "."
        os.makedirs(early_dir, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump({"case_id": early_id, "status": "partial",
                       "language_pair": _language_pair(case),
                       "paragraphs": [], "verification": None,
                       "missing_fields": [],
                       "uncertainty": ["partial placeholder written before "
                                       "extraction; overwritten on completion"],
                       "sources": [],
                       "run": {"pipeline": "literature-translation-skill",
                               "mode": "early_partial"}},
                      fh, ensure_ascii=False, indent=2)
    except Exception:
        pass

    if case_error:
        files, pages, sources, warnings = [], [], [], []
    else:
        files, pages, sources, warnings = _load_material(case, case_dir)
    segments = segment_mod.segment_pages(pages)

    # glossary: accept a path string, an inline dict, or an inline list of
    # {"source","target"} objects; never call os.path.exists on a non-path.
    user_glossary = {}
    source = glossary_path
    if source is None:
        source = case.get("glossary_path")
    if source is None:
        source = case.get("glossary")
    if isinstance(source, (dict, list)):
        user_glossary = glossary_mod._coerce_mapping(source)
    elif isinstance(source, str) and source and os.path.exists(source):
        user_glossary = glossary_mod.load_glossary(source)
    elif source and not isinstance(source, (str, dict, list)):
        warnings.append("ignored glossary of unsupported type %r" % type(source).__name__)
    if not user_glossary:
        for cand in ("/input/glossary.tsv", os.path.join(case_dir, "glossary.tsv"),
                     os.path.join(case_dir, "glossary.json")):
            if os.path.exists(cand):
                user_glossary = glossary_mod.load_glossary(cand)
                break
    locked = glossary_mod.lock_terms(user_glossary, segments) if user_glossary else {}
    candidates = glossary_mod.extract_candidates(segments)

    # protect / mask every segment
    masked_segments = {}
    mapping_all = {}
    counter = 0
    for s in segments:
        masked, mapping, counter = protect_mod.protect(s["text"], counter)
        masked_segments[s["id"]] = masked
        for k, v in mapping.items():
            mapping_all[k] = {"original": v, "segment": s["id"]}

    case_id = case.get("case_id") or case.get("id") or (
        os.path.splitext(os.path.basename(case_path))[0] if case_path else "unknown")

    batch_index = None
    if batches_dir:
        batch_index = _write_batches(batches_dir, case_id, segments,
                                     masked_segments, locked, candidates,
                                     budget_chars=batch_chars,
                                     max_batches=max_batches)

    if translations_dir:
        translations = _load_translations_dir(translations_dir)
    else:
        translations = _load_translations(translations_path)

    status = "success"
    uncertainty = []
    if case_error:
        uncertainty.append(case_error)

    # optional Q&A ("回答问题，也给出依据"): answers supplied by the agent, the
    # supporting paragraphs retrieved deterministically from the source.
    questions = _normalize_questions(case)
    if not answers_path and translations_dir:
        cand = os.path.join(translations_dir, "answers.json")
        if os.path.exists(cand):
            answers_path = cand
    answers = _load_answers(answers_path)
    if not answers and isinstance(case.get("answers"), dict):
        answers = {str(k): _clean_translation(v)
                   for k, v in case["answers"].items()}
    questions_out = []
    for q in questions:
        ev = retrieve_evidence(segments, q["question"], top_k=3)
        ans = (answers.get(q["id"]) or "").strip()
        questions_out.append({
            "id": q["id"],
            "question": q["question"],
            "answer": ans or None,
            "answered": bool(ans),
            "evidence": {"paragraphs": [e["paragraph"] for e in ev],
                         "pages": sorted({e["page"] for e in ev}),
                         "matches": ev},
        })
    if questions_out:
        unanswered = [q["id"] for q in questions_out if not q["answered"]]
        if unanswered:
            uncertainty.append("questions without an answer: %s" %
                               ", ".join(unanswered))
        for q in questions_out:
            if not q["evidence"]["paragraphs"]:
                uncertainty.append("question %s: no source paragraph matched" % q["id"])
            ans = (q.get("answer") or "")
            if q["answered"] and ("[UNTRANSLATED]" in ans.upper()
                                  or "[未译]" in ans):
                uncertainty.append("question %s: answer marked untranslated" % q["id"])

    if not segments:
        status = "unable"
        failed = [s for s in sources if not s.get("ok")]
        if failed and all(s.get("error") == "file_not_found" for s in failed):
            uncertainty.append("no readable text: material file(s) not found: %s" %
                               ", ".join(s["path"] for s in failed))
        elif failed:
            uncertainty.append("no text layer recovered from %s (possible scanned/"
                               "image-only PDF); OCR or a text copy is required "
                               "before translation" % ", ".join(s["path"] for s in failed))
        else:
            uncertainty.append("no readable text was extracted: material file missing "
                               "or empty")
    elif not translations:
        status = "needs_translation"
        uncertainty.append("translations not supplied yet; this is the scaffold output "
                           "produced before the model translates")
    if case_error:
        status = "unable"
    if any(not p["text"].strip() for p in pages) and pages:
        uncertainty.append("some pages had an empty text layer (possible scan); "
                           "those pages were skipped")

    restored = {}
    for pid, t in translations.items():
        restored[pid] = protect_mod.restore(t, {k: v["original"] for k, v in mapping_all.items()})

    verification = None
    if translations and segments:
        verification = verify_mod.verify(segments, translations, restored, locked, masked_segments)
        if verification["completeness"]["missing"]:
            status = "partial"
        # segments the model itself flagged as uncertain (or whose sentinel
        # could not be restored).  Sentinels in the *masked* input are expected;
        # only a sentinel left in the restored text is a real problem.
        for pid, t in translations.items():
            rt = restored.get(pid, "")
            if "⟦" in rt or "[未译]" in t or "[UNTRANSLATED]" in t.upper():
                uncertainty.append("segment %s carries an unresolved/uncertain marker" % pid)

    tokens_by_seg = {}
    for tid, info in mapping_all.items():
        tokens_by_seg.setdefault(info["segment"], []).append(tid)
    paragraphs = []
    for s in segments:
        pid = s["id"]
        basis = []
        for term, info in locked.items():
            if pid in info["paragraphs"]:
                basis.append("glossary: %s -> %s" % (term, info["target"]))
        for tid in tokens_by_seg.get(pid, []):
            basis.append("token: %s=%s" % (tid, mapping_all[tid]["original"]))
        basis.append("alignment: %s, page %s, chars %s-%s" % (
            pid, s["page"], s["char_start"], s["char_end"]))
        tr = restored.get(pid) or ""
        untranslated = (not tr.strip() or "[UNTRANSLATED]" in tr.upper()
                        or "[未译]" in tr or "⟦" in tr)
        para = {
            "id": pid,
            "page": s["page"],
            "kind": s["kind"],
            "source": s["text"],
            "source_masked": masked_segments[pid],
            "translation": restored.get(pid),
            "translation_masked": translations.get(pid),
            "untranslated": untranslated,
            "evidence": {"page": s["page"], "char_start": s["char_start"],
                         "char_end": s["char_end"], "kind": s["kind"],
                         "sentence_spans": _sentence_spans(s["text"]),
                         "translation_basis": basis},
        }
        paragraphs.append(para)

    def _has_spans(p):
        ev = p["evidence"]
        return (p.get("page") is not None and ev.get("char_start") is not None
                and len(ev.get("sentence_spans") or []) >= 1
                and len(ev.get("translation_basis") or []) >= 1)

    traceable = sum(1 for p in paragraphs if _has_spans(p))
    traceability = {
        "paragraphs": len(paragraphs),
        "traceable_paragraphs": traceable,
        "coverage_rate": round(traceable / len(paragraphs), 4) if paragraphs else None,
        "definition": ("page + char span + sentence spans + translation basis "
                       "all present"),
    }
    efficiency = {
        "deterministic_model_requests": 0,
        "locked_term_occurrences": sum(v.get("occurrences", 0) for v in locked.values()),
        "protected_tokens": len(mapping_all),
        "segments": len(segments),
        "batches": (len(batch_index) if batch_index is not None else None),
        "manual_review_items": (verification or {}).get("manual_review_count", 0),
        "note": ("terms and tokens the agent does not have to re-enter by hand; "
                 "the deterministic layer needs no model request"),
    }

    # parse.status answers "can the input be read?"; case_status answers
    # "did we answer the contract?" -- never the same thing.
    parse_status = "ok"
    if not segments:
        parse_status = "failed"
    elif (warnings or any(not p["text"].strip() for p in pages)
          or any((s.get("error") and s.get("ok") is False) for s in sources)):
        parse_status = "partial"

    _annotate_tables(segments, paragraphs)
    document_structure = _document_structure(segments, pages)
    answer_evidence = _answer_evidence(paragraphs, pages)
    completeness_rate = (verification or {}).get("completeness", {}).get(
        "completeness_rate")
    all_translated = bool(segments) and completeness_rate == 1.0
    evidence_ok = (not answer_evidence["quote_failures"]
                   and not answer_evidence["number_failures"]
                   and not answer_evidence["table_failures"])
    no_translations = not translations

    result = {
        "case_id": case_id,
        "status": status,          # legacy human status; recomputed below
        "case_status": "incomplete",
        "parse": {"status": parse_status, "page_count": len(pages),
                  "segment_count": len(segments),
                  "engine": next((x.get("backend") for x in sources
                                  if x.get("ok") and x.get("backend")), None)},
        "task": (task_md or "")[:200],
        "language_pair": _language_pair(case),
        "source": {
            "files": sources,
            "page_count": len(pages),
            "segment_count": len(segments),
            "char_count": sum(len(s["text"]) for s in segments),
            "pdf_engine": next((x.get("backend") for x in sources
                                if x.get("ok") and x.get("backend")), None),
        },
        "glossary": {
            "locked": locked,
            "candidates": candidates,
            "used_user_glossary": bool(user_glossary),
        },
        "paragraphs": paragraphs,
        "questions": questions_out,
        "traceability": traceability,
        "efficiency": efficiency,
        "document_structure": document_structure,
        "answer_evidence": answer_evidence,
        "missing_information": [],
        "output_contract_resolution": [],
        "protected_tokens": mapping_all,
        "verification": verification,
        "uncertainty": uncertainty,
        "warnings": warnings,
        "sources": sources,
        "run": {
            "pipeline": "literature-translation-skill",
            "version": "1.3.0",
            "started_at": _now(),
            "mode": "assemble" if translations else "scaffold",
            "batches": (len(batch_index) if batch_index is not None else None),
        },
    }

    # Resolve every contract field from explicit semantics, never from its name.
    result_keys = set(result)
    contract_items = _contract_items(case)
    resolutions, missing, values = [], [], {}
    empty_ok = {"uncertainty", "warnings", "questions", "missing_information",
                "glossary"}
    for it in contract_items:
        field = it["field"]
        sem, how = _semantic_of(field, it.get("description"), result_keys)
        if sem == "status":
            val = "__STATUS__"
            ok = True
        else:
            val = _semantic_value(sem, result)
            if sem in ("translation", "paragraphs"):
                ok = bool(val) and all((p.get("translation") or "").strip()
                                       for p in result["paragraphs"]) and all_translated
            elif sem in empty_ok:
                ok = val is not None
            else:
                ok = val not in (None, "", [], {})
        resolutions.append({"field": field, "semantic": sem, "resolved_by": how,
                            "status": "resolved" if ok else "unresolved",
                            "has_value": ok})
        if ok:
            values[field] = val
        else:
            if parse_status == "failed":
                mtype = "parse_failed"
            elif sem is None:
                mtype = "object_not_present"
            else:
                mtype = "not_reported_in_source"
            missing.append({"field": field, "semantic": sem, "type": mtype,
                            "detail": ("no explicit semantic in the contract; "
                                       "refusing to guess from the field name"
                                       if sem is None else
                                       "required value not available from the source")})

    pending_sem = {"translation", "paragraphs", "verification",
                   "answer_evidence", "document_structure"}
    pending = [m for m in missing if no_translations and m.get("semantic") in pending_sem]
    hard_missing = [m for m in missing if m not in pending]
    if parse_status == "failed":
        case_status = "failed"
    elif hard_missing:
        case_status = "blocked"
    elif no_translations:
        case_status = "incomplete"
    elif missing or not all_translated or not evidence_ok:
        case_status = "blocked"
    else:
        case_status = "complete"

    for it, resol in zip(contract_items, resolutions):
        field = it["field"]
        if resol["semantic"] == "status":
            result[field] = case_status
            resol["has_value"] = True
            resol["status"] = "resolved"
            continue
        val = values.get(field)
        if val is not None or field not in result:
            result[field] = val
        # keep the pass-1 resolution (empty list is valid for uncertainty etc.)
    result["missing_information"] = missing
    result["output_contract_resolution"] = resolutions
    result["case_status"] = case_status

    if parse_status == "failed":
        result["status"] = "unable"
    elif case_status == "complete":
        result["status"] = "success"
    elif no_translations:
        result["status"] = "needs_translation"
    else:
        result["status"] = "partial"

    page_ok = all(1 <= p.get("page", 0) <= len(pages) for p in paragraphs)
    unresolved = [r["field"] for r in resolutions if r["status"] != "resolved"]
    checks = [
        {"check": "required_fields_nonempty",
         "status": "pass" if not missing else "fail",
         "detail": "%d missing required field(s)" % len(missing)},
        {"check": "contract_coverage",
         "status": "pass" if not unresolved else "fail",
         "detail": "unresolved: %s" % (unresolved or "none")},
        {"check": "quote_verbatim",
         "status": "pass" if not answer_evidence["quote_failures"] else "fail",
         "detail": "%d/%d answers have a verbatim source quote" % (
             answer_evidence["verified"], answer_evidence["checked"])},
        {"check": "number_grounding",
         "status": "pass" if not answer_evidence["number_failures"] else "fail",
         "detail": "%d/%d answer numbers found in the quote" % (
             answer_evidence["numbers_verified"], answer_evidence["numbers_checked"])},
        {"check": "table_consistency",
         "status": "pass" if not answer_evidence["table_failures"] else "fail",
         "detail": "%d/%d table rows have table/row/column/value" % (
             answer_evidence["table_verified"], answer_evidence["table_checked"])},
        {"check": "page_range",
         "status": "pass" if page_ok else "fail",
         "detail": "all page numbers within 1..%d" % len(pages)},
        {"check": "missing_information_declared",
         "status": "pass" if (not missing or all(m.get("type") for m in missing)) else "fail",
         "detail": "declared %d missing item(s)" % len(missing)},
        {"check": "translation_completeness",
         "status": "pass" if all_translated else "fail",
         "detail": "completeness_rate=%s" % completeness_rate},
    ]
    if result.get("verification") is None:
        result["verification"] = {}
    result["verification"]["checks"] = checks
    result["verification"]["answer_evidence"] = answer_evidence
    result["verification"]["all_pass"] = all(c["status"] == "pass" for c in checks)

    out_dir = os.path.dirname(os.path.abspath(out_path)) or "."
    os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    # editable bilingual artifact + worksheet
    _write_bilingual(os.path.join(out_dir, "bilingual.md"), result, segments)
    if not translations:
        _write_worksheet(os.path.join(out_dir, "translation_worksheet.md"), segments,
                         masked_segments, locked, candidates)
    if questions_out:
        _write_questions(os.path.join(out_dir, "questions_worksheet.md"), questions_out)
    return result, out_path


def _language_pair(case):
    lp = case.get("language_pair")
    if isinstance(lp, str) and lp.strip():
        return lp.strip()
    src = case.get("source_language") or case.get("source_lang")
    tgt = case.get("target_language") or case.get("target_lang")
    if src and tgt:
        return "%s->%s" % (src, tgt)
    for k in ("language", "lang"):
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, dict) and v.get("source") and v.get("target"):
            return "%s->%s" % (v["source"], v["target"])
    return "auto->zh"


def _write_bilingual(path, result, segments):
    lines = ["# %s — bilingual alignment" % result["case_id"], ""]
    for p in result["paragraphs"]:
        lines.append("### [%s] p%s · %s" % (p["id"], p["page"], p["kind"]))
        lines.append("")
        lines.append("**EN:** %s" % p["source"])
        lines.append("")
        lines.append("**ZH:** %s" % (p["translation"] if p["translation"] else "_（未译 / pending）_"))
        lines.append("")
        lines.append("<sub>evidence: page %s, chars %s–%s, sentences %s</sub>" %
                     (p["evidence"]["page"], p["evidence"]["char_start"],
                      p["evidence"]["char_end"],
                      len(p["evidence"].get("sentence_spans", []))))
        basis = p["evidence"].get("translation_basis") or []
        if basis:
            lines.append("<sub>basis: %s</sub>" % "; ".join(basis))
        lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def _write_worksheet(path, segments, masked, locked, candidates):
    lines = ["# Translation worksheet (scaffold)", "",
             "Translate the masked text, KEEP every ⟦Txxxx⟧ sentinel unchanged.",
             "Write results to a JSON file: {\"P0001\": \"...\", ...} then run pipeline "
             "with --translations.", ""]
    if locked:
        lines.append("## Locked glossary (enforce the target for every occurrence)")
        for k, v in locked.items():
            lines.append("- **%s** → %s  _(x%s, %s)_" %
                         (k, v["target"], v["occurrences"], ", ".join(v["paragraphs"])))
        lines.append("")
    lines.append("## Candidate terms (confirm a target before locking)")
    for c in candidates[:60]:
        lines.append("- %s (x%s)" % (c["term"], c["count"]))
    lines.append("")
    lines.append("## Segments")
    for s in segments:
        lines.append("### [%s] p%s · %s" % (s["id"], s["page"], s["kind"]))
        lines.append(masked[s["id"]])
        lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def _write_questions(path, questions_out):
    lines = ["# Questions worksheet (answer with source evidence)", "",
             "Write {\"Q001\": \"answer…\", ...} to answers.json.",
             "Each question already lists the paragraphs retrieved from the source;",
             "cite them in your answer instead of guessing.", ""]
    for q in questions_out:
        lines.append("## [%s] %s" % (q["id"], q["question"]))
        ev = q["evidence"]
        if ev["paragraphs"]:
            lines.append("Candidate evidence: %s (pages %s)" %
                         (", ".join(ev["paragraphs"]), ev["pages"]))
            for m in ev["matches"]:
                lines.append("- %s p%s score=%s" % (m["paragraph"], m["page"], m["score"]))
        else:
            lines.append("Candidate evidence: (no paragraph matched; state this honestly)")
        lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def main(argv=None):
    ap = argparse.ArgumentParser(description="literature translation pipeline")
    ap.add_argument("--case", default=None)
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--translations", default=None)
    ap.add_argument("--translations-dir", default=None,
                    help="directory of *.translations.json batch answers")
    ap.add_argument("--batches", default=None,
                    help="emit per-batch translation prompts/answer templates here")
    ap.add_argument("--batch-chars", type=int, default=3000)
    ap.add_argument("--max-batches", type=int, default=48)
    ap.add_argument("--glossary", default=None)
    ap.add_argument("--answers", default=None,
                    help="JSON {Qid: answer} for the optional Q&A part")
    ap.add_argument("--workdir", default=None)
    args = ap.parse_args(argv)
    result, out_path = run(args.case, args.out, args.translations, args.glossary,
                           args.workdir, batches_dir=args.batches,
                           translations_dir=args.translations_dir,
                           batch_chars=args.batch_chars,
                           max_batches=args.max_batches,
                           answers_path=args.answers)
    print(json.dumps({
        "out": out_path,
        "case_id": result["case_id"],
        "status": result["status"],
        "segments": result["source"]["segment_count"],
        "questions": len(result.get("questions") or []),
        "verification": (result["verification"] or {}).get("overall_pass_rate"),
        "manual_review": (result["verification"] or {}).get("manual_review_count"),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
