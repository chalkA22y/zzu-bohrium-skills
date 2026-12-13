"""Figure specification.

Decides *what* to draw (chart type, which column is x, which columns are
series, labels/units, error columns) from three sources, in priority order:

1. an explicit spec object in ``case.json`` (keys ``figure_spec`` /
   ``chart_spec`` / ``figure`` / ``spec`` / ``plot``) or an explicit
   ``spec.json`` file in ``/input``;
2. heuristic auto-detection from ``task.md`` keywords and the data table
   (chart type, x column, series columns, unit suffixes, error columns).

The canonical ``spec`` dict is:

    {
      "chart_type": "bar|line|scatter|errorbar|box",
      "x_column": "group", "x_label": "...", "x_unit": "",
      "y_label": "...", "y_unit": "...",
      "title": "...",
      "series": [
        {"column": "control", "label": "Control", "color": "#4472C4",
         "error_column": "control_sem", "error_kind": "sem"}, ...
      ]
    }

Auto-detection is intentionally conservative: it only ever selects columns
that actually exist and are numeric; when it cannot decide it returns a spec
with explicit ``warnings`` and lets the chart engine record the uncertainty
rather than inventing a plot.
"""
import json
import os
import re

from data_loader import is_numeric, _to_float  # noqa: F401  (re-export used)

CHART_KEYWORDS = {
    "errorbar": ["error bar", "errorbar", "误差棒", "误差线", "mean ±",
                 "+/-", "\u00b1", "sem", "sd bars", "with error"],
    "scatter": ["scatter", "散点", "correlation", "x-y plot", "xy plot"],
    "line": ["line", "curve", "折线", "曲线", "trajectory", "time course",
             "timecourse", "kinetics", "trend"],
    "bar": ["bar", "柱状", "column", "柱形", "histogram-ish", "bars"],
    "box": ["box", "boxplot", "箱线", "箱形", "whisker", "violin", "小提琴"],
}

_ERR_HINT = re.compile(r"err(or)?|sd\b|se\b|sem\b|ci\b|ci95|stdev|sd_error|"
                       r"误差|标准差|标准误", re.IGNORECASE)

_UNIT_PAREN = re.compile(r"^\s*(.+?)\s*\(\s*([^()]*)\s*\)\s*$")
_UNIT_BRACKET = re.compile(r"^\s*(.+?)\s*\[\s*([^\[\]]*)\s*\]\s*$")

DEFAULT_COLORS = ["#4C72B0", "#DD8452", "#55A868", "#C44E52", "#8172B3",
                  "#937860", "#DA8BC3", "#8C8C8C", "#CCB974", "#64B5CD"]


def _parse_label_unit(name):
    m = _UNIT_PAREN.match(name) or _UNIT_BRACKET.match(name)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return name.strip(), ""


def _is_error_column(name):
    return bool(_ERR_HINT.search(name))


def _series_base(error_name, all_cols):
    """Given an error column name, guess its value column.

    Handles ``control_sem`` -> ``control_mean`` (prefix after dropping the
    error suffix) and ``control_sem`` -> ``control`` (exact base) and
    ``err_value`` / ``sd_value`` prefix styles.
    """
    seen = set(all_cols)
    bases = []
    low = error_name.lower()
    for suffix in ("_err", "_error", "_sd", "_se", "_sem", "_ci", "_ci95",
                   "_stdev", "_std", "_se_m", "_s_e_m"):
        if low.endswith(suffix):
            bases.append(error_name[:-len(suffix)])
    for pre in ("err_", "sd_", "se_", "sem_", "ci_", "stdev_"):
        if low.startswith(pre):
            bases.append(error_name[len(pre):])
    for base in bases:
        if not base:
            continue
        if base in seen:
            return base
        # prefix match: base="control" matches "control_mean"
        match = [c for c in seen if c != error_name and c.startswith(base)]
        if len(match) == 1:
            return match[0]
    return None


def _detect_chart_type(task_md, case_text, header):
    text = ((task_md or "") + " " + (case_text or "") + " " + " ".join(header or [])).lower()
    scored = {}
    for ctype, kws in CHART_KEYWORDS.items():
        score = sum(3 if kw in text else 0 for kw in kws)
        if score:
            scored[ctype] = score
    if not scored:
        return None, None
    best = max(scored.items(), key=lambda kv: kv[1])
    return best[0], "keyword hit on " + ", ".join(
        kw for kw in CHART_KEYWORDS[best[0]] if kw in text)


def _detect_columns(table):
    header = table["header"]
    rows = table["rows"]
    numeric = []
    categorical = []
    for j, h in enumerate(header):
        colvals = [r[j] if j < len(r) else None for r in rows]
        nnum = sum(1 for v in colvals if is_numeric(v))
        if nnum == len([v for v in colvals if v is not None]) and nnum > 0:
            numeric.append((j, h))
        else:
            categorical.append((j, h))
    return numeric, categorical, {h: j for j, h in enumerate(header)}


def infer_spec(table, task_md="", case_text=""):
    """Best-effort spec from data + text.  Always returns (spec, warnings)."""
    warnings = []
    header = table["header"]
    rows = table["rows"]
    numeric, categorical, _ = _detect_columns(table)

    chart_type, why = _detect_chart_type(task_md, case_text, header)
    if chart_type is None:
        # fall back: error columns => errorbar/bar, otherwise bar
        has_err = any(_is_error_column(h) for h in header)
        chart_type = "bar"
        why = "default (no keyword; %serror columns)" % ("" if has_err else "no ")

    # x column: first categorical column, else first column
    x_col, x_label, x_unit = None, None, ""
    if categorical:
        x_col = categorical[0][1]
        x_label, x_unit = _parse_label_unit(categorical[0][1])
    else:
        x_col = header[0]
        x_label, x_unit = _parse_label_unit(header[0])
    if chart_type == "scatter" and len(numeric) >= 2:
        # scatter: first numeric column is x, rest are y series
        x_col = numeric[0][1]
        x_label, x_unit = _parse_label_unit(numeric[0][1])

    # split columns into value columns vs error columns
    value_cols = []
    error_cols = []
    for j, h in numeric:
        if _is_error_column(h):
            error_cols.append(h)
        else:
            value_cols.append(h)
    if not value_cols and error_cols:
        value_cols = error_cols
        error_cols = []

    # skip the x column if it is numeric (e.g. scatter x)
    value_cols = [h for h in value_cols if h != x_col]

    series = []
    # pair error columns with value columns
    paired = set()
    all_cols = set(header)
    for h in value_cols:
        err = None
        for e in error_cols:
            if e not in paired and _series_base(e, all_cols) == h:
                err = e
                paired.add(e)
                break
        series.append({"column": h, "label": h, "error_column": err,
                       "error_kind": "auto"})

    if not series:
        # nothing numeric at all -> can't chart
        return (
            {"chart_type": chart_type, "x_column": x_col, "series": [],
             "warnings": warnings},
            ["no numeric value column found; header=%r" % header])

    # labels + colors
    for si, s in enumerate(series):
        lab, unit = _parse_label_unit(s["column"])
        s["label"] = lab
        s["color"] = DEFAULT_COLORS[si % len(DEFAULT_COLORS)]
        if s["error_column"] is None and si == 0:
            pass

    # y label/unit: from first series column, unless already a unit
    y_label, y_unit = _parse_label_unit(series[0]["column"])

    spec = {
        "chart_type": chart_type,
        "x_column": x_col,
        "x_label": x_label,
        "x_unit": x_unit,
        "y_label": y_label,
        "y_unit": y_unit,
        "title": "",
        "series": series,
        "detection": why,
    }
    return spec, warnings + ([] if series else ["no series columns detected"])


def _coerce_spec(obj, header):
    """Validate/normalise a user-supplied spec object against the table."""
    if not isinstance(obj, dict):
        return None, "spec is not a dict"
    chart_type = str(obj.get("chart_type", "bar")).lower()
    if chart_type not in ("bar", "line", "scatter", "errorbar", "box"):
        return None, "unknown chart_type %r" % obj.get("chart_type")

    x_column = obj.get("x_column") or obj.get("x") or obj.get("category_column")
    series_raw = obj.get("series") or obj.get("y") or obj.get("values")
    if not series_raw:
        return None, "spec missing 'series'"

    # normalise series: accept list of column names or list of dicts
    series = []
    if isinstance(series_raw, (list, tuple)) and not series_raw:
        return None, "spec 'series' is empty"
    if isinstance(series_raw, (list, tuple)):
        for i, item in enumerate(series_raw):
            if isinstance(item, str):
                series.append({"column": item, "label": item,
                               "color": DEFAULT_COLORS[i % len(DEFAULT_COLORS)]})
            elif isinstance(item, dict):
                col = item.get("column") or item.get("name")
                if not col:
                    return None, "series[%d] missing column" % i
                series.append({
                    "column": col,
                    "label": item.get("label", col),
                    "color": item.get("color", DEFAULT_COLORS[i % len(DEFAULT_COLORS)]),
                    "error_column": item.get("error_column") or item.get("error"),
                    "error_kind": item.get("error_kind", "auto"),
                })
            else:
                return None, "series[%d] is neither str nor dict" % i
    else:
        return None, "spec 'series' must be a list"

    return {
        "chart_type": chart_type,
        "x_column": x_column,
        "x_label": obj.get("x_label", ""),
        "x_unit": obj.get("x_unit", ""),
        "y_label": obj.get("y_label", ""),
        "y_unit": obj.get("y_unit", ""),
        "title": obj.get("title", ""),
        "note": obj.get("note", ""),
        "series": series,
        "detection": "explicit spec",
    }, None


def load_spec(input_dir, case=None, task_md=None, table=None):
    """Return (spec, diagnostics). Prefers an explicit spec, else infers."""
    diag = []
    case = case if case is not None else {}
    task_md = task_md if task_md is not None else ""
    header = table["header"] if table else []

    # 1) explicit spec inside case.json
    if isinstance(case, dict):
        for key in ("figure_spec", "chart_spec", "figure", "spec", "plot"):
            if key in case and isinstance(case[key], (dict, list)):
                spec, err = _coerce_spec(case[key], header)
                if spec is not None:
                    return spec, [key + " (explicit in case.json)"]
                diag.append("case.json %r spec invalid: %s" % (key, err))

    # 2) explicit spec.json in /input
    spec_path = os.path.join(input_dir, "spec.json")
    if os.path.isfile(spec_path):
        try:
            with open(spec_path, "r", encoding="utf-8") as fh:
                obj = json.load(fh)
            spec, err = _coerce_spec(obj, header)
            if spec is not None:
                return spec, ["spec.json (explicit)"]
            diag.append("spec.json invalid: %s" % err)
        except Exception as exc:
            diag.append("spec.json unreadable: %s" % exc)

    # 3) infer
    spec, warnings = infer_spec(table, task_md,
                                json.dumps(case, ensure_ascii=False))
    diag.extend(warnings)
    diag.append("auto-inferred")
    return spec, diag