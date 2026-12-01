"""pl_case.py -- defensive loader for the evaluation input contract.

The evaluator's case.json shape is not published, so this loader accepts many
plausible shapes and records exactly what it found. Anything it cannot find is
reported as a material gap instead of being guessed.
"""
from __future__ import annotations

import json
import os
import re

import pl_util

TEXT_EXTS = (".md", ".txt", ".tex", ".rst", ".csv", ".tsv", ".json", ".yaml", ".yml", ".bib", ".markdown")
SKIP_FILES = {"case.json", "task.md", "task.txt", "readme.md", "instruction.md"}
CONTRACT_KEYS = ("output_contract", "outputcontract", "output_schema", "outputs_contract", "contract")
CASE_ID_KEYS = ("case_id", "caseid", "id", "case", "task_id", "taskid", "name")
GLOSSARY_KEYS = ("glossary", "terminology", "term_table", "terms", "lexicon", "terminology_table")
INSTRUCTION_KEYS = ("task", "instruction", "instructions", "prompt", "requirements", "question", "brief", "request")
MATERIAL_KEYS = ("material", "materials", "source", "sources", "text", "input", "inputs", "draft", "manuscript",
                 "document", "documents", "content", "body", "passage", "section", "sections", "paragraph", "paragraphs")
# A key carrying any of these tokens is task/contract metadata, never manuscript
# text, even when it also carries a material token (e.g. `task_text`).
_NOT_MATERIAL_TOKENS = {"task", "instruction", "instructions", "prompt", "requirement", "requirements",
                        "contract", "schema", "output", "outputs", "label", "labels", "note", "notes",
                        "description", "reason", "rationale", "title", "name", "id", "constraint",
                        "constraints", "glossary", "terminology", "term", "terms", "meta", "metadata"}


def _tokenize_key(key):
    """Split a JSON key into lower-case word tokens (snake / kebab / camel case)."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", key or "")
    return [t for t in re.split(r"[^A-Za-z0-9\u4e00-\u9fff]+", s.lower()) if t]


def _key_matches(leaf, group):
    """True when `leaf` is a member of `group`, or contains every token of one.

    Exact membership alone silently misses realistic third-party keys such as
    `manuscript_text`, `caseId`, `output_contract_spec` or `materials_list`.
    """
    if leaf in group:
        return True
    toks = set(_tokenize_key(leaf))
    if not toks:
        return False
    for g in group:
        gt = set(_tokenize_key(g))
        if gt and gt <= toks:
            return True
    return False


def _is_material_key(leaf):
    if not _key_matches(leaf, MATERIAL_KEYS):
        return False
    return not (set(_tokenize_key(leaf)) & _NOT_MATERIAL_TOKENS)


def _value_span(s, start):
    """(start, end) of the JSON object/array literal that begins at s[start]."""
    open_ch = s[start]
    close_ch = "}" if open_ch == "{" else "]"
    depth = 0
    i = start
    in_str = False
    esc = False
    while i < len(s):
        c = s[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == open_ch:
                depth += 1
            elif c == close_ch:
                depth -= 1
                if depth == 0:
                    return start, i + 1
        i += 1
    return None


def _salvage_blocks(raw, keys):
    """Best-effort recovery of specific top-level blocks from a broken case.json.

    When case.json is truncated or otherwise unparsable, the whole run would
    otherwise proceed with no contract at all -- every declared output field
    disappears from the deliverable even though the declaration is right there in
    the bytes we were handed. Each block is recovered independently by locating
    its key and bracket-matching the literal, then parsed on its own. Only
    complete, individually-valid literals are recovered; nothing is invented.
    """
    out = {}
    for key in keys:
        m = re.search(r'"%s"\s*:\s*([\[{])' % re.escape(key), raw)
        if not m:
            continue
        start = m.start(1)
        span = _value_span(raw, start)
        if not span:
            continue
        try:
            out[key] = json.loads(raw[span[0]:span[1]])
        except Exception:  # noqa: BLE001
            continue
    return out


def _walk(obj, path=""):
    yield path, obj
    if isinstance(obj, dict):
        for k, v in obj.items():
            for item in _walk(v, (path + "." if path else "") + str(k)):
                yield item
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            for item in _walk(v, "%s[%d]" % (path, i)):
                yield item


def _leaf_key(path):
    return path.split(".")[-1].split("[")[0].lower()


def load_case(input_dir):
    info = {"input_dir": input_dir, "warnings": [], "files": []}
    case = None
    case_raw = ""
    case_path = os.path.join(input_dir, "case.json")
    if os.path.isfile(case_path):
        case_raw, enc = pl_util.read_text(case_path)
        info["files"].append({"name": "case.json", "bytes": os.path.getsize(case_path), "encoding": enc})
        try:
            case = json.loads(case_raw)
        except Exception as exc:  # noqa: BLE001
            info["warnings"].append({"level": "error", "message": "case.json 不是合法 JSON：%s" % exc})
    else:
        info["warnings"].append({"level": "warn", "message": "未找到 /input/case.json"})

    task_text = ""
    for name in ("task.md", "task.txt", "instruction.md"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            task_text, enc = pl_util.read_text(p)
            info["files"].append({"name": name, "bytes": os.path.getsize(p), "encoding": enc})
            break
    if not task_text:
        info["warnings"].append({"level": "warn", "message": "未找到 /input/task.md；任务要求仅为尽力推断"})

    case_id = None
    contract = {}
    glossary = []
    instructions = []

    if isinstance(case, dict):
        for key in CASE_ID_KEYS:
            v = case.get(key)
            if isinstance(v, (str, int)) and str(v).strip():
                case_id = str(v).strip()
                break
        if case_id is None:
            for path, obj in _walk(case):
                if _key_matches(_leaf_key(path), CASE_ID_KEYS) and isinstance(obj, (str, int)) and len(str(obj)) < 120:
                    case_id = str(obj).strip()
                    info["case_id_source"] = "case.json:" + path
                    break
        # NOTE: the contract search must stop at the first contract, but it must
        # NOT abort the walk -- a glossary or instruction block declared after
        # `output_contract` would otherwise be silently dropped.
        contract_done = False
        for path, obj in _walk(case):
            lk = _leaf_key(path)
            if not contract_done and _key_matches(lk, CONTRACT_KEYS) and isinstance(obj, (dict, list)) and obj:
                contract = normalize_contract(obj)
                info["contract_source"] = path
                contract_done = True
                continue
            if _key_matches(lk, GLOSSARY_KEYS) and isinstance(obj, list) and obj:
                glossary = parse_glossary(obj)
                info["glossary_source"] = path
            if _key_matches(lk, INSTRUCTION_KEYS) and isinstance(obj, str) and len(obj) > 40:
                instructions.append(obj)
    elif case is not None:
        info["warnings"].append({"level": "warn", "message": "case.json 顶层不是对象，按键值扫描处理"})

    if case_id is None and case_raw:
        # case.json may be malformed (truncated / mixed encoding). The task still
        # has to report the case_id it was given, so salvage it from the raw text
        # rather than dropping it -- and record that this is what happened.
        m = re.search(r'"case[_]?id"\s*:\s*"([^"]{1,120})"', case_raw, re.IGNORECASE)
        if m:
            case_id = m.group(1).strip()
            info["case_id_source"] = "正则抢救自 case.json 原文（JSON 未成功解析）"
            info["warnings"].append({"level": "warn",
                                     "message": "case.json 未能解析为 JSON，case_id 由原文正则抢救得到：%s" % case_id})

    if case_raw and (not contract or not glossary) and (case is None or not isinstance(case, dict)):
        salv = _salvage_blocks(case_raw, tuple(CONTRACT_KEYS) + tuple(GLOSSARY_KEYS))
        for key, val in salv.items():
            kl = key.lower()
            if not contract and _key_matches(kl, CONTRACT_KEYS) and isinstance(val, (dict, list)) and val:
                contract = normalize_contract(val)
                info["contract_source"] = "正则抢救自 case.json 原文（键 %s）" % key
                info["warnings"].append({"level": "warn",
                                         "message": "case.json 未能整体解析，output_contract 由原文抢救得到（%d 个字段）。" % len(contract)})
            elif not glossary and _key_matches(kl, GLOSSARY_KEYS) and isinstance(val, list) and val:
                glossary = parse_glossary(val)
                info["glossary_source"] = "正则抢救自 case.json 原文（键 %s）" % key

    if not contract and isinstance(case, dict):
        # last resort: any dict value shaped {field: description}
        for path, obj in _walk(case):
            if isinstance(obj, dict) and obj and all(isinstance(k, str) for k in obj):
                vals = list(obj.values())
                if vals and sum(1 for v in vals if isinstance(v, (str, dict))) == len(vals) and \
                        any(_looks_like_contract_key(k) for k in obj):
                    contract = normalize_contract(obj)
                    info["contract_source"] = path + " (heuristic)"
                    break

    materials = []
    added = set()

    def add_material(name, text, origin):
        text = text.replace("\r\n", "\n")
        if not text.strip():
            return
        h = pl_util.sha256_text(text)
        if h in added:
            return
        added.add(h)
        materials.append({"name": name, "text": text, "origin": origin, "sha256": h[:16]})

    # 1) explicit file references in case.json
    if isinstance(case, dict):
        for path, obj in _walk(case):
            if isinstance(obj, str) and len(obj) < 300 and _looks_like_filename(obj):
                p = _resolve(obj, input_dir)
                if p:
                    txt, enc = pl_util.read_text(p)
                    add_material(os.path.basename(p), txt, "case.json:%s (%s)" % (path, enc))
            elif isinstance(obj, dict) and ("path" in obj or "file" in obj or "name" in obj):
                p = _resolve(str(obj.get("path") or obj.get("file") or ""), input_dir)
                if p and os.path.isfile(p):
                    txt, enc = pl_util.read_text(p)
                    add_material(os.path.basename(p), txt, "case.json:%s (%s)" % (path, enc))

    # 2) inline text values
    if isinstance(case, dict):
        for path, obj in _walk(case):
            if isinstance(obj, str) and len(obj) >= 120 and _is_material_key(_leaf_key(path)):
                add_material(_name_for(path), obj, "case.json:%s" % path)
        # a materials/sections list of bare strings is common: case.json may hold
        # the manuscript inline under a list key rather than a *_text key.
        for path, obj in _walk(case):
            if isinstance(obj, list) and len(obj) >= 1 and _is_material_key(_leaf_key(path)):
                strs = [x for x in obj if isinstance(x, str) and len(x) >= 120]
                if strs and len(strs) == len(obj):
                    for i, s in enumerate(strs):
                        add_material(_name_for(path) + ("_%d" % (i + 1) if len(strs) > 1 else ""), s,
                                     "case.json:%s[%d]" % (path, i))
    # glossary files are term lists, not manuscript material: load them first so
    # the directory scan below can skip them.
    glossary_files = set()
    for fn in ("glossary.tsv", "glossary.csv", "glossary.md", "glossary.json", "glossary.txt",
               "terms.tsv", "terms.csv", "terminology.tsv", "术语表.tsv", "术语表.csv", "术语表.md"):
        if os.path.isfile(os.path.join(input_dir, fn)):
            glossary_files.add(fn.lower())
    if not glossary:
        for fn in sorted(glossary_files):
            p = os.path.join(input_dir, fn)
            txt, _ = pl_util.read_text(p)
            if fn.endswith(".json"):
                try:
                    blob = json.loads(txt)
                except Exception:  # noqa: BLE001
                    blob = None
                parsed = parse_glossary(blob if isinstance(blob, list) else
                                        (blob.get("glossary") or blob.get("terms") or [] if isinstance(blob, dict) else []))
            else:
                parsed = parse_glossary_text(txt)
            if parsed:
                glossary = parsed
                info["glossary_source"] = fn
                break
    for fn in sorted(glossary_files):
        p = os.path.join(input_dir, fn)
        info["files"].append({"name": fn, "bytes": os.path.getsize(p), "encoding": "term-list",
                              "role": "glossary"})

    # 3) any other text file dropped next to task.md
    try:
        for fn in sorted(os.listdir(input_dir)):
            p = os.path.join(input_dir, fn)
            if not os.path.isfile(p) or fn.lower() in SKIP_FILES or fn.lower() in glossary_files:
                continue
            if not fn.lower().endswith(TEXT_EXTS):
                continue
            if os.path.getsize(p) > 2_000_000:
                info["warnings"].append({"level": "warn", "message": "%s 超过 2MB，已跳过" % fn})
                continue
            txt, enc = pl_util.read_text(p)
            if fn.lower().endswith((".bib", ".json", ".yaml", ".yml")):
                continue
            add_material(fn, txt, "input-dir scan (%s)" % enc)
    except OSError as exc:
        info["warnings"].append({"level": "warn", "message": "无法枚举输入目录：%s" % exc})

    # 3b) text files below the input directory. A case may ship ms/section1.md or
    #     drafts/ch1.tex and reference them only from task.md, never from
    #     case.json; the top-level scan alone would miss them entirely.
    scanned_dirs = []
    try:
        for dirpath, dirnames, filenames in os.walk(input_dir):
            rel = os.path.relpath(dirpath, input_dir)
            if rel == ".":
                continue
            if rel.count(os.sep) >= 3:
                dirnames[:] = []
                continue
            dirnames[:] = sorted(d for d in dirnames
                                 if not d.startswith(".") and d not in ("__pycache__", "node_modules"))
            scanned_dirs.append(rel)
            for fn in sorted(filenames):
                p = os.path.join(dirpath, fn)
                low = fn.lower()
                if low in SKIP_FILES or low in glossary_files or not low.endswith(TEXT_EXTS):
                    continue
                if low.endswith((".bib", ".json", ".yaml", ".yml")):
                    continue
                try:
                    if os.path.getsize(p) > 2_000_000:
                        info["warnings"].append({"level": "warn",
                                                 "message": "%s 超过 2MB，已跳过" % os.path.join(rel, fn)})
                        continue
                except OSError:
                    continue
                txt, enc = pl_util.read_text(p)
                add_material(os.path.join(rel, fn), txt, "input-dir scan:%s (%s)" % (rel, enc))
    except OSError as exc:
        info["warnings"].append({"level": "warn", "message": "无法递归枚举输入目录：%s" % exc})
    if scanned_dirs:
        info["scanned_subdirs"] = scanned_dirs

    if not materials:
        info["warnings"].append({
            "level": "warn",
            "message": "在输入目录与 case.json 中都没有找到可识别的正文材料（已检查 %s）；未把 case.json 原文当作稿件处理。" % (
                ", ".join(f["name"] for f in info["files"]) or "无文件"),
        })

    info.update({
        "case_id": case_id,
        "contract": contract,
        "glossary": glossary,
        "materials": materials,
        "task_text": task_text,
        "instructions": instructions,
        "case_json_present": case is not None,
    })
    return info


def _looks_like_filename(s):
    return bool(re.match(r"^[\w\-. /\\]+\.(md|txt|tex|docx?|pdf|csv|tsv|json|yaml|yml|rst|bib)$", s.strip(), re.IGNORECASE))


def _looks_like_contract_key(k):
    kl = re.sub(r"[^a-z_]", "", k.lower())
    return any(t in kl for t in ("text", "edit", "term", "source", "status", "summary", "uncertain",
                                 "preserv", "evidence", "location", "polished", "result", "glossary"))


def _resolve(name, input_dir):
    if not name:
        return None
    name = name.strip()
    for cand in (os.path.join(input_dir, name), os.path.join(input_dir, os.path.basename(name)),
                 os.path.join(os.path.dirname(input_dir), name)):
        if os.path.isfile(cand):
            return cand
    return None


def _name_for(path):
    leaf = path.split(".")[-1].split("[")[0]
    return leaf + ".md"


def normalize_contract(obj):
    """Normalise output_contract into an ordered {field: description} dict."""
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out[str(k).strip()] = _describe(v)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            if isinstance(item, str):
                out["field_%d" % (i + 1)] = item
            elif isinstance(item, dict):
                name = None
                for nk in ("name", "field", "key", "id", "property"):
                    if isinstance(item.get(nk), str) and item[nk].strip():
                        name = item[nk].strip()
                        break
                if not name:
                    name = "field_%d" % (i + 1)
                desc_parts = []
                for dk in ("description", "desc", "requirement", "requirement_zh", "note", "type", "required"):
                    if dk in item:
                        desc_parts.append("%s: %s" % (dk, _describe(item[dk])))
                out[name] = "; ".join(desc_parts) or _describe(item)
    return out


def _describe(v):
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float, bool)):
        return str(v)
    if isinstance(v, dict):
        parts = []
        for k, vv in v.items():
            parts.append("%s: %s" % (k, _describe(vv)))
        return "; ".join(parts)
    if isinstance(v, list):
        return "; ".join(_describe(x) for x in v)
    return str(v)


def parse_glossary(obj):
    rows = []
    for item in obj:
        if isinstance(item, dict):
            src = item.get("source") or item.get("from") or item.get("src") or item.get("zh") or item.get("cn") or item.get("term")
            tgt = item.get("target") or item.get("to") or item.get("dst") or item.get("en") or item.get("canonical")
            if src and tgt:
                rows.append({"source": str(src), "target": str(tgt), "note": str(item.get("note", ""))})
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            rows.append({"source": str(item[0]), "target": str(item[1]),
                         "note": str(item[2]) if len(item) > 2 else ""})
        elif isinstance(item, str) and ("=" in item or "\t" in item):
            parts = re.split(r"[=\t]|  +", item, maxsplit=1)
            if len(parts) == 2 and parts[0].strip() and parts[1].strip():
                rows.append({"source": parts[0].strip(), "target": parts[1].strip(), "note": ""})
    return rows


def parse_glossary_text(text):
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "|" in line:
            cells = [c.strip() for c in line.strip("|").split("|")]
        else:
            cells = [c.strip() for c in re.split(r"\t|,|=", line) if c.strip()]
        if len(cells) >= 2 and cells[0] and cells[1] and not cells[0].lower() in ("source", "zh", "term", "中文"):
            rows.append({"source": cells[0], "target": cells[1], "note": cells[2] if len(cells) > 2 else ""})
    return rows
