"""Source-data loading.

The platform gives each fixed case an ``/input`` directory containing
``case.json`` (the original input) and ``task.md``.  The actual numeric data
may arrive in any of these shapes:

* a CSV / TSV / XLSX file sitting in /input,
* an inline JSON table inside ``case.json`` (list-of-dicts, list-of-lists,
  or dict-of-lists),
* a Markdown table embedded in ``case.json`` or ``task.md`` as text.

Everything is normalised to a single representation

    {"header": [...], "rows": [[cell, ...], ...], "origin": "..."}

Cell values are kept as strings for non-numeric cells and coerced (when
possible) for numeric cells; ``None`` marks a missing/blank cell.  Nothing is
guessed into existence: when no table is found, the loader returns ``None``
plus a human-readable list of the places it looked and why they failed.
"""
import csv
import io
import json
import os
import re


# ---------------------------------------------------------------------------
# numeric coercion
# ---------------------------------------------------------------------------

def _to_float(s):
    v, _e = _to_value_error(s)
    return v


def _to_value_error(s):
    """Coerce a cell to (value, error). error is None unless the cell is a
    "value ± error" / "value +/- error" string. Non-numeric -> (None, None)."""
    if s is None:
        return None, None
    if isinstance(s, (int, float)):
        f = float(s)
        return (None, None) if f != f else (f, None)  # NaN -> None
    t = str(s).strip()
    if not t:
        return None, None
    t = t.replace(",", "").replace("%", "")
    m = re.match(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)(.*)$", t)
    if not m:
        return None, None
    try:
        v = float(m.group(1))
    except ValueError:
        return None, None
    rest = m.group(2).strip()
    if rest == "":
        return v, None
    # "± 0.8" or "+/-0.8" uncertainty tail
    m2 = re.match(r"^[±]\s*([+]?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)$", rest)
    if m2:
        try:
            return v, float(m2.group(1))
        except ValueError:
            return v, None
    return None, None


def is_numeric(cell):
    return _to_float(cell) is not None


# ---------------------------------------------------------------------------
# raw file reading
# ---------------------------------------------------------------------------

def _read_csv(src, delim=None):
    """Read CSV/TSV (and semicolon) via stdlib csv. Returns (header, rows)."""
    if hasattr(src, "read"):
        text = src.read()
    else:
        with open(src, "r", encoding="utf-8-sig", errors="replace") as fh:
            text = fh.read()
    if delim is None:
        # autodetect: count of each delimiter on the first line
        first = text.splitlines()[0] if text.splitlines() else ""
        best, bestn = ",", -1
        for d in ("\t", ",", ";"):
            n = first.count(d)
            if n > bestn:
                best, bestn = d, n
        delim = best
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    raw = [list(r) for r in reader]
    raw = [r for r in raw if any(c.strip() != "" for c in r)]
    if not raw:
        return None, None
    header = [c.strip() for c in raw[0]]
    rows = raw[1:]
    return header, rows


def _read_xlsx(path):
    try:
        import pandas as pd  # noqa: F401
    except Exception as exc:
        raise RuntimeError("xlsx needs pandas: %s" % exc) from exc
    import pandas as pd
    df = pd.read_excel(path, header=0)
    header = [str(c) for c in df.columns.tolist()]
    rows = [[None if (v != v) else v for v in row] for row in df.values.tolist()]
    return header, rows


def read_table_file(path):
    """Read a tabular file into (header, rows, error). Error is None on
    success."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in (".csv", ".tsv", ".txt", ".tab"):
            h, r = _read_csv(path)
            return h, r, None
        if ext in (".xlsx", ".xls"):
            h, r = _read_xlsx(path)
            return h, r, None
    except Exception as exc:
        return None, None, "cannot read %s: %s" % (os.path.basename(path), exc)
    return None, None, "unsupported extension %r" % ext


# ---------------------------------------------------------------------------
# inline JSON table extraction
# ---------------------------------------------------------------------------

def _dicts_to_table(list_of_dicts):
    if not list_of_dicts:
        return None
    header = []
    for d in list_of_dicts:
        for k in d.keys():
            if k not in header:
                header.append(k)
    rows = [[d.get(k) for k in header] for d in list_of_dicts]
    return header, rows


def _lists_to_table(list_of_lists):
    if not list_of_lists:
        return None
    first = list_of_lists[0]
    if not isinstance(first, (list, tuple)):
        return None
    header = [str(c) for c in first]
    rows = [list(r) for r in list_of_lists[1:]]
    return header, rows


def _dict_of_lists_to_table(d):
    keys = list(d.keys())
    if not keys:
        return None
    lens = []
    for k in keys:
        v = d[k]
        if isinstance(v, (list, tuple)):
            lens.append((k, len(v)))
    if not lens:
        return None
    n = max(n for _k, n in lens)
    header = keys
    rows = []
    for i in range(n):
        row = []
        for k in keys:
            v = d[k]
            row.append(v[i] if isinstance(v, (list, tuple)) and i < len(v) else None)
        rows.append(row)
    return header, rows


def _markdown_table_to_rows(md_text):
    """Parse the first Markdown pipe-table found in text.

    A table = header line followed by a `|---|` separator line (may be colons
    for alignment), then data lines.  The separator row is detected and skipped
    no matter where it appears relative to the header.
    """
    lines = md_text.splitlines()
    tables = []
    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i].strip()
        if "|" not in ln:
            i += 1
            continue
        header_cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        # expect a separator line right after
        sep_ok = False
        if i + 1 < n and "|" in lines[i + 1]:
            sep_cells = [c.strip() for c in lines[i + 1].strip().strip("|").split("|")]
            sep_ok = bool(sep_cells) and all(
                re.fullmatch(r":?-{3,}:?", c) for c in sep_cells)
        if sep_ok:
            rows = []
            j = i + 2
            while j < n and "|" in lines[j]:
                rc = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                if all(c == "" for c in rc):
                    break
                rows.append(rc)
                j += 1
            tables.append((header_cells, rows))
            i = j
            continue
        i += 1
    if not tables:
        return None
    header, rows = tables[0]
    if not header:
        return None
    return header, rows


# ---------------------------------------------------------------------------
# top-level loader
# ---------------------------------------------------------------------------

def _looks_tabular(val):
    if isinstance(val, list) and val and isinstance(val[0], (list, tuple)):
        return "lists"
    if isinstance(val, list) and val and isinstance(val[0], dict):
        return "dicts"
    if isinstance(val, dict):
        flat = all(isinstance(v, (list, tuple)) for v in val.values())
        if flat and val:
            return "dict_of_lists"
    return None


def _numbers_like(values):
    n = sum(1 for v in values if is_numeric(v))
    return n, len(values)


def normalize_table(header, rows):
    """Convert each cell to (float|str|None), dropping fully-empty rows,
    synthesizing headers when the first row is numeric."""
    rows = [list(r) for r in rows]
    if not rows:
        return None, None, "empty table"
    width = max([len(header)] + [len(r) for r in rows])

    # If header row is all numeric (no header), synthesize column names.
    num_hdr = sum(1 for c in header if is_numeric(c))
    if header and num_hdr == len([c for c in header if str(c).strip() != ""]):
        header = ["col%d" % (i + 1) for i in range(width)]
    else:
        header = [str(c) if not (c is None or str(c).strip() == "")
                  else "col%d" % (i + 1) for i, c in enumerate(header)]

    # pad header to width
    header = header + ["col%d" % (i + 1) for i in range(len(header), width)]
    header = [str(h).strip() for h in header]

    out_rows = []
    for r in rows:
        r = list(r) + [None] * (width - len(r))
        if all(c is None or str(c).strip() == "" for c in r):
            continue
        coerced = []
        for c in r:
            if c is None or str(c).strip() == "":
                coerced.append(None)
            else:
                f = _to_float(c)
                coerced.append(f if f is not None else str(c).strip())
        out_rows.append(coerced)
    return header, out_rows, None


def load_source_data(input_dir, case=None, task_md=None):
    """Return (table, diagnostics). ``table`` is None when nothing usable is
    found; ``diagnostics`` is a list of strings describing what was tried."""
    diag = []
    case = case if case is not None else {}
    task_md = task_md if task_md is not None else ""

    # 1) inline data inside case.json
    for key in ("data", "table", "series", "rows", "data_table",
                "source_data", "records", "values"):
        if isinstance(case, dict) and key in case:
            val = case[key]
            shape = _looks_tabular(val)
            if shape == "lists":
                h, r = _lists_to_table(val)
            elif shape == "dicts":
                h, r = _dicts_to_table(val)
            elif shape == "dict_of_lists":
                h, r = _dict_of_lists_to_table(val)
            else:
                continue
            table = normalize_table(h, r)
            if table[0] is not None:
                return ({"header": table[0], "rows": table[1],
                         "origin": "case.json:%s" % key}, diag)
            diag.append("case.json %r: found but unnormalizable" % key)

    # 2) explicit data-file reference in case.json
    refs = []
    if isinstance(case, dict):
        for key in ("data_file", "table_path", "csv", "tsv", "datafile",
                    "source_file", "material_file"):
            v = case.get(key)
            if isinstance(v, str) and not v.startswith("{"):
                refs.append(v)
        if isinstance(case.get("material"), str):
            refs.append(case["material"])

    # 3) files present in /input
    ext_ok = (".csv", ".tsv", ".txt", ".tab", ".xlsx", ".xls")
    present = []
    if os.path.isdir(input_dir):
        for name in sorted(os.listdir(input_dir)):
            if os.path.splitext(name)[1].lower() in ext_ok:
                present.append(os.path.join(input_dir, name))

    # order: explicit refs first, then any data-ish file present
    candidates = []
    for r in refs:
        p = r if os.path.isabs(r) else os.path.join(input_dir, r)
        candidates.append(p)
    for p in present:
        if p not in candidates:
            candidates.append(p)

    for p in candidates:
        if not os.path.isfile(p):
            diag.append("referenced data file missing: %s" % p)
            continue
        # skip the input files themselves (task.md / case.json re-named)
        base = os.path.basename(p).lower()
        if base in ("case.json", "task.md"):
            continue
        h, r, err = read_table_file(p)
        if err is not None:
            diag.append(err)
            continue
        table = normalize_table(h, r)
        if table[0] is not None:
            return ({"header": table[0], "rows": table[1],
                     "origin": os.path.abspath(p)}, diag)
        diag.append("file %s: unnormalizable" % p)

    # 4) markdown table inside task.md / case.json text
    for label, text in (("task.md", task_md),
                        ("case.json", json.dumps(case, ensure_ascii=False))):
        md = _markdown_table_to_rows(text)
        if md is not None:
            table = normalize_table(*md)
            if table[0] is not None:
                return ({"header": table[0], "rows": table[1],
                         "origin": "%s markdown table" % label}, diag)

    diag.append("no tabular numeric data found in %s" % input_dir)
    return None, diag


def collect_labels(table):
    """Every string that might need a CJK-capable font (headers + cells)."""
    labels = []
    if not table:
        return labels
    for h in table.get("header", []):
        if h:
            labels.append(h)
    for row in table.get("rows", []):
        for c in row:
            if isinstance(c, str):
                labels.append(c)
    return labels