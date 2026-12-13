"""Self-test for the data-figures skill.

Runs the real pipeline end-to-end in a *temporary* directory (never inside the
package, so the package file count does not change), and asserts:

  1. bar chart: SVG + PNG + PDF are produced and non-empty;
  2. the SVG keeps text as editable <text> (svg.fonttype='none');
  3. every bar height read back from matplotlib equals its source cell;
  4. result.json carries case_id, status, resolved output_contract fields and
     a non-empty data_mapping;
  5. editing a source value and re-running changes the chart (redraw works);
  6. a case with no data fails honestly rather than fabricating a chart.

Usage:
  python selftest.py            # run from scripts/ (finds its own dir)
  python reproduce.py --self-test
"""
import json
import os
import sys
import tempfile

_DEMO_CSV = (
    "group,control_mean,control_sem,treatment_mean,treatment_sem\n"
    "A,12.3,0.8,15.1,1.1\n"
    "B,18.9,1.2,22.4,1.5\n"
    "C,9.7,0.6,11.2,0.9\n"
)

_DEMO_SPEC = {
    "chart_type": "bar",
    "x_column": "group",
    "x_label": "Group",
    "y_label": "Concentration",
    "y_unit": "mg/mL",
    "title": "Demo bar chart",
    "series": [
        {"column": "control_mean", "label": "Control",
         "error_column": "control_sem"},
        {"column": "treatment_mean", "label": "Treatment",
         "error_column": "treatment_sem"},
    ],
}

_CONTRACT = {
    "figure_svg": "editable vector figure source",
    "figure_png": "300 dpi raster preview",
    "figure_pdf": "vector pdf for the journal",
    "data_mapping": "trace each figure element to a source table cell",
    "verification": "consistency check between drawn geometry and source data",
}


def _write_input(d, csv_text, spec=None, contract=None):
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "data.csv"), "w", encoding="utf-8") as fh:
        fh.write(csv_text)
    case = {"case_id": "demo-case-1", "output_contract": contract or _CONTRACT}
    if spec is not None:
        case["figure_spec"] = spec
    with open(os.path.join(d, "case.json"), "w", encoding="utf-8") as fh:
        json.dump(case, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(d, "task.md"), "w", encoding="utf-8") as fh:
        fh.write("用柱状图展示 control 与 treatment 各组的 mean ± sem。\n")


def _run(scripts, input_dir, work, output, spec_path=None):
    import pipeline
    return pipeline.run_case(input_dir, work, output,
                             explicit_spec=None if spec_path is None
                             else _load_json(spec_path))


def _load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def run_self_test(scripts_dir=None):
    if scripts_dir is None:
        scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)

    results = []  # (name, ok, detail)
    tmp = tempfile.mkdtemp(prefix="dfig-selftest-")

    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    # ---- case 1: standard bar chart with error bars -----------------------
    inp = os.path.join(tmp, "c1")
    work = os.path.join(tmp, "c1-work")
    out = os.path.join(tmp, "c1-out")
    _write_input(inp, _DEMO_CSV, spec=_DEMO_SPEC)
    body = _run(scripts_dir, inp, work, out)
    res = _load_json(os.path.join(out, "result.json"))

    svg = os.path.join(out, "figure1.svg")
    png = os.path.join(out, "figure1.png")
    pdf = os.path.join(out, "figure1.pdf")
    check("svg_exists", os.path.isfile(svg) and os.path.getsize(svg) > 0)
    check("png_exists", os.path.isfile(png) and os.path.getsize(png) > 0)
    check("pdf_exists", os.path.isfile(pdf) and os.path.getsize(pdf) > 0)

    svg_text = ""
    if os.path.isfile(svg):
        with open(svg, "r", encoding="utf-8", errors="replace") as fh:
            svg_text = fh.read()
    check("svg_has_editable_text",
          "<text" in svg_text and "mg/mL" in svg_text,
          "text count=%d" % svg_text.count("<text"))

    mapping = res.get("data_mapping", [])
    check("mapping_non_empty", len(mapping) > 0, "elements=%d" % len(mapping))
    check("result_status_success", res.get("status") == "success",
          "status=%s" % res.get("status"))
    check("case_id_present", res.get("case_id") == "demo-case-1")

    ver = res.get("verification", {})
    check("verify_passed_6", ver.get("passed") is True,
          "checked=%s matched=%s" % (ver.get("checked"), ver.get("matched")))

    # 6 bars (3 groups x 2 series), each drawn height == source value
    bar_map = [m for m in mapping if m.get("kind") == "bar"]
    bars_ok = 0
    for m in bar_map:
        if m.get("drawn") is not None and M_close(m["drawn"], m["value"]):
            bars_ok += 1
    check("bar_heights_match_source", bars_ok == 6 and len(bar_map) == 6,
          "bars=%d matched=%d" % (len(bar_map), bars_ok))

    # error bars recorded from source
    err_pts = [m for m in mapping if m.get("error") is not None]
    check("error_values_traced", len(err_pts) == 6,
          "error_points=%d" % len(err_pts))

    # contract fields filled and non-empty
    contract_ok = all(
        key in res and res[key] not in (None, "", [])
        for key in _CONTRACT)
    check("contract_fields_filled", contract_ok,
          "fields=%s" % list(_CONTRACT.keys()))

    # sources / uncertainty / change_records present
    check("honesty_fields_present",
          "sources" in res and "uncertainty" in res
          and "change_records" in res)

    # ---- case 2: redraw after data edit -----------------------------------
    inp2 = os.path.join(tmp, "c2")
    out2 = os.path.join(tmp, "c2-out")
    csv2 = _DEMO_CSV.replace("A,12.3,0.8,15.1,1.1", "A,20.0,0.8,15.1,1.1")
    _write_input(inp2, csv2, spec=_DEMO_SPEC)
    _run(scripts_dir, inp2, os.path.join(tmp, "c2-work"), out2)
    svg2 = os.path.join(out2, "figure1.svg")
    res2 = _load_json(os.path.join(out2, "result.json"))
    with open(svg2, "r", encoding="utf-8", errors="replace") as fh:
        svg2_text = fh.read()
    check("redraw_changed_bytes", svg_text != svg2_text, "svg differs=%s" % (
        svg_text != svg2_text))
    barA = [m for m in res2.get("data_mapping", [])
            if m.get("series") == "Control" and m.get("category") == "A"]
    check("redraw_reflects_new_value",
          bool(barA) and M_close(float(barA[0]["value"]), 20.0),
          "new A control height=%s" % (barA[0]["value"] if barA else None))

    # ---- case 3: no data -> honest failure --------------------------------
    inp3 = os.path.join(tmp, "c3-empty")
    os.makedirs(inp3, exist_ok=True)
    with open(os.path.join(inp3, "case.json"), "w", encoding="utf-8") as fh:
        json.dump({"case_id": "empty-case", "output_contract": _CONTRACT}, fh)
    with open(os.path.join(inp3, "task.md"), "w", encoding="utf-8") as fh:
        fh.write("no data\n")
    body3 = _run(scripts_dir, inp3, os.path.join(tmp, "c3-work"),
                 os.path.join(tmp, "c3-out"))
    res3 = _load_json(os.path.join(tmp, "c3-out", "result.json"))
    check("no_data_fails_honestly", res3.get("status") == "failed",
          "status=%s" % res3.get("status"))

    # ---- report -----------------------------------------------------------
    passed = sum(1 for _n, ok, _d in results if ok)
    total = len(results)
    print("SELF-TEST %d/%d" % (passed, total))
    for name, ok, detail in results:
        print("  [%s] %s%s" % ("PASS" if ok else "FAIL", name,
                               ("  " + detail if detail else "")))
    print("  (temp dir kept at %s)" % tmp)
    return passed == total


def M_close(a, b, atol=1e-6, rtol=1e-4):
    try:
        return abs(float(a) - float(b)) <= atol + rtol * max(abs(float(a)), abs(float(b)))
    except (TypeError, ValueError):
        return False


if __name__ == "__main__":
    ok = run_self_test()
    sys.exit(0 if ok else 1)