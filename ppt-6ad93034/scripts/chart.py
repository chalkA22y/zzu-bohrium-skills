"""Chart redrawing: turn a numeric table extracted verbatim from the source
into a matplotlib figure. We only chart data that came from the paper; if no
numeric table exists we leave an explicit placeholder (never a fake curve).

The figure is drawn independently of the slide (image) *and* mirrored as a
native python-pptx chart so the value stays editable in PowerPoint.
"""
import os
import re
import tempfile

from pkgroute import pkg_import
fontfix = pkg_import("fontfix")

AGGR = "patchworkmatplotlib"


def _to_float(s):
    s = s.strip().replace(",", "").replace("%", "").replace("±", " ").split()[0]
    try:
        return float(s)
    except ValueError:
        return None


def chartable_columns(header, rows):
    """Pick the best numeric column(s) and a label column from parsed rows."""
    if header is None or not rows:
        return None
    numeric_idx = []
    for j in range(len(header)):
        vals = [_to_float(r[j]) for r in rows if j < len(r)]
        if any(v is not None for v in vals):
            numeric_idx.append((j, sum(1 for v in vals if v is not None)))
    if not numeric_idx:
        return None
    numeric_idx.sort(key=lambda x: -x[1])
    val_j = numeric_idx[0][0]
    # label column: first non-numeric column
    label_j = None
    for j in range(len(header)):
        if j == val_j:
            continue
        vals = [_to_float(r[j]) for r in rows if j < len(r)]
        if not any(v is not None for v in vals):
            label_j = j
            break
    labels = [r[label_j] if label_j is not None and label_j < len(r) else str(i)
              for i, r in enumerate(rows)]
    values = []
    for i, r in enumerate(rows):
        v = _to_float(r[val_j]) if val_j < len(r) else None
        values.append(v)
    data = [(labels[i], values[i]) for i in range(len(rows)) if values[i] is not None]
    if len(data) < 1:
        return None
    return {
        "title": header[val_j] if val_j < len(header) else "value",
        "labels": [d[0] for d in data],
        "values": [d[1] for d in data],
    }


def draw_figure(table, out_path, width=1200, height=640, chart_type="bar"):
    """Render a bar or line chart from a chartable table. Returns dict with
    data, or None if not chartable. chart_type in {"bar","line"} (line shares
    the same label+value structure as bar, so no extra parsing is needed)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    Cmod = pkg_import("claims")

    header, rows = Cmod.parse_table_rows(table)
    spec = chartable_columns(header, rows)
    if spec is None:
        return None
    fontfix.register()
    dpi = 100
    fig, ax = plt.subplots(figsize=(width / dpi, height / dpi), dpi=dpi)
    x = range(len(spec["labels"]))
    if chart_type == "line":
        ax.plot(x, spec["values"], marker="o", color="#2f6fb0",
                linewidth=2, markersize=4)
        for xi, v in zip(x, spec["values"]):
            ax.text(xi, v, str(v), ha="center", va="bottom", fontsize=8)
    else:
        bars = ax.bar(x, spec["values"], color="#2f6fb0", width=0.6)
        for b, v in zip(bars, spec["values"]):
            ax.text(b.get_x() + b.get_width() / 2, v, str(v), ha="center",
                    va="bottom", fontsize=8)
    ax.set_xticks(list(x))
    ax.set_xticklabels(spec["labels"], rotation=0, fontsize=9)
    ax.set_ylabel(spec["title"], fontsize=10)
    ax.set_title(spec["title"], fontsize=11)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=dpi)
    plt.close(fig)
    return spec


def add_native_chart(slide, spec, left, top, width, height, chart_type="bar"):
    """Add an editable native chart mirroring the matplotlib figure.
    chart_type in {"bar","line"} -> COLUMN_CLUSTERED / LINE_MARKERS."""
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.util import Inches, Pt
    chart_data = CategoryChartData()
    chart_data.categories = spec["labels"]
    chart_data.add_series(spec["title"], spec["values"])
    ctype = (XL_CHART_TYPE.LINE_MARKERS if chart_type == "line"
             else XL_CHART_TYPE.COLUMN_CLUSTERED)
    gframe = slide.shapes.add_chart(
        ctype, left, top, width, height, chart_data)
    chart = gframe.chart
    chart.has_legend = False
    chart.has_title = True
    chart.chart_title.text_frame.text = spec["title"]
    return gframe