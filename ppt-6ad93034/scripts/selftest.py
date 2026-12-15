"""Self-test for evidence-deck.

Runs the full pipeline against the bundled example case, then verifies the
physical outputs exist, are non-empty, are editable, and that the verifier
catches tampering (negative control). Prints a per-check trace and returns
process exit 0 only when every check passes and none was skipped.

Safety: never writes into the package; all artifacts go to a temp dir.
"""
import os
import sys
import json
import tempfile
import shutil


def run_self_test(scripts_dir=None):
    root = scripts_dir or os.path.dirname(os.path.abspath(__file__))
    pkg_root = os.path.dirname(root)
    sys.path.insert(0, root)

    import pipeline

    checks = []
    def check(name, cond, detail=""):
        checks.append((name, bool(cond), detail))

    ex_dir = os.path.join(pkg_root, "examples")
    case_path = os.path.join(ex_dir, "case.json")
    tmp = tempfile.mkdtemp(prefix="evidence-deck-")

    if not os.path.isfile(case_path):
        print("FAIL: examples/case.json missing")
        return False

    try:
        result = pipeline.run_case(ex_dir, tmp, tmp)
        check("pipeline_ran", result.get("status") in ("success", "partial"),
              "status=%s" % result.get("status"))

        pptx = os.path.join(tmp, "presentation.pptx")
        check("pptx_exists", os.path.isfile(pptx) and
              os.path.getsize(pptx) > 0)
        # editable: reopen with python-pptx and count slides
        try:
            from pptx import Presentation
            prs = Presentation(pptx)
            n = len(prs.slides.__iter__.__self__._sldIdLst)
            check("pptx_editable", n > 0, "slides=%d" % n)
        except Exception as e:  # noqa
            check("pptx_editable", False, str(e))

        pdf = os.path.join(tmp, "presentation.preview.pdf")
        check("pdf_preview", os.path.isfile(pdf) and os.path.getsize(pdf) > 0)
        pngs = [p for p in (os.path.join(tmp, "previews", f)
                            for f in os.listdir(os.path.join(tmp, "previews")))
                if p.endswith(".png")] if os.path.isdir(
                    os.path.join(tmp, "previews")) else []
        check("png_previews", len(pngs) > 0, "count=%d" % len(pngs))

        rj = os.path.join(tmp, "result.json")
        check("result_json", os.path.isfile(rj))
        with open(rj, "r", encoding="utf-8") as f:
            r = json.load(f)
        check("case_id_present", bool(r.get("case_id")))
        em = r.get("page_evidence_map") or []
        check("evidence_map_nonempty", len(em) > 0, "pages=%d" % len(em))
        # at least one page carries a non-empty verbatim evidence excerpt
        check("evidence_has_excerpt", any(
            any(ev.get("source_excerpt") for ev in e.get("evidence", []))
            for e in em), "")

        # every claim must be traceable: evidence map has source_start/end
        all_off = True
        for e in em:
            for ev in e.get("evidence", []):
                if not (isinstance(ev.get("source_start"), int) and
                        isinstance(ev.get("source_end"), int)):
                    all_off = False
        check("evidence_offsets", all_off)

        v = r.get("verification", {})
        check("positive_verify_pass", v.get("positive_pass") is True,
              str(v.get("failures"))[:120])
        check("negative_control_caught", v.get("negative_control_caught") is True)

        # contract fields must land at the TOP LEVEL under the contract's own
        # names (the verifier reads them there), not only in a resolution list
        check("contract_fields_top_level",
              bool(r.get("editable_pptx")) and
              isinstance(r.get("page_evidence_map"), list) and
              bool(r.get("render_preview")),
              "editable_pptx=%r render_preview=%r" % (
                  r.get("editable_pptx"), r.get("render_preview")))

        # preview honesty markers present
        check("preview_kind_present",
              "preview_kind" in r and "preview_is_native" in r,
              "kind=%s native=%s" % (r.get("preview_kind"),
                                     r.get("preview_is_native")))

        # no field may be a template placeholder
        for key in ("editable_presentation", "page_evidence_map"):
            check("field_%s_present" % key, key in r and r[key])

        # ---- edit mode (generate AND edit) ----
        edit_in = os.path.join(tmp, "edit_in")
        os.makedirs(edit_in, exist_ok=True)
        from pptx import Presentation as P2
        from pptx.util import Inches as In
        base = P2()
        base.slide_width = In(13.333)
        base.slide_height = In(7.5)
        sld = base.slides.add_slide(base.slide_layouts[6])
        tb = sld.shapes.add_textbox(In(0.5), In(0.3), In(12), In(1))
        tb.text_frame.text = "Original Title"
        body = sld.shapes.add_textbox(In(0.5), In(1.5), In(12), In(5))
        body.text_frame.text = (
            "First sentence with enough words to be meaningful and long. "
            "Second sentence also fairly long to push the total well past "
            "the truncation threshold comfortably. Third sentence keeps "
            "going with even more words for good measure. Fourth sentence "
            "that we want to drop in the compressed version. Fifth sentence "
            "also to be dropped. Sixth sentence dropped too.")
        base.save(os.path.join(edit_in, "base.pptx"))
        ecase = {"case_id": "edit-selftest", "existing_pptx": "base.pptx",
                 "edits": [{"action": "retitle", "slide": 0,
                            "title": "New Title"},
                           {"action": "compress", "slide": 0,
                            "sentences": 2}]}
        with open(os.path.join(edit_in, "case.json"), "w",
                  encoding="utf-8") as f:
            json.dump(ecase, f)
        er = pipeline.run_case(edit_in, tmp, os.path.join(tmp, "edit_out"))
        check("edit_mode_ran", er.get("mode") == "edit" and
              er.get("status") in ("success", "partial"),
              "mode=%s status=%s" % (er.get("mode"), er.get("status")))
        check("edit_change_records", len(er.get("change_records") or []) >= 2,
              "records=%d" % len(er.get("change_records") or []))
        edited = os.path.join(tmp, "edit_out", "edited_presentation.pptx")
        if os.path.isfile(edited) and os.path.getsize(edited) > 0:
            p3 = P2(edited)
            check("edited_reopenable", len(p3.slides._sldIdLst) >= 1)
        else:
            check("edited_reopenable", False, "edited pptx missing")

        # ---- chart type: line (explicit figure_spec) ----
        from pptx.enum.chart import XL_CHART_TYPE
        line_in = os.path.join(tmp, "line_in")
        os.makedirs(line_in, exist_ok=True)
        line_case = {
            "case_id": "line-selftest", "title": "Latency Study",
            "text": ("Latency Study\n\n3 Results\n"
                     "Table 1. Latency and memory.\n"
                     "Method | Latency_ms | Memory_GB | F1\n"
                     "FullAttention | 84.3 | 12.1 | 100.0\n"
                     "Linformer | 45.8 | 6.8 | 97.2\n"
                     "SoftGate | 21.9 | 0.74 | 99.1\n"),
            "chart_type": "line",
        }
        with open(os.path.join(line_in, "case.json"), "w",
                  encoding="utf-8") as f:
            json.dump(line_case, f)
        lr = pipeline.run_case(line_in, tmp, os.path.join(tmp, "line_out"))
        check("line_chart_drawn",
              lr.get("stats", {}).get("charts_drawn") == 1,
              "charts=%d" % lr.get("stats", {}).get("charts_drawn", 0))
        line_ok = False
        lprs = P2(os.path.join(tmp, "line_out", "presentation.pptx"))
        for sl in lprs.slides:
            for shp in sl.shapes:
                if shp.has_chart and \
                        shp.chart.chart_type == XL_CHART_TYPE.LINE_MARKERS:
                    line_ok = True
        check("line_native_chart_type", line_ok)

    except Exception as e:  # noqa
        import traceback
        traceback.print_exc()
        check("no_exception", False, repr(e))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    npass = sum(1 for _, ok, _ in checks if ok)
    nfail = sum(1 for _, ok, _ in checks if not ok)
    for name, ok, detail in checks:
        print("  [%s] %s %s" % ("PASS" if ok else "FAIL", name, detail))
    print("SELF-TEST %d/%d (fail=%d)" % (npass, len(checks), nfail))
    return nfail == 0 and len(checks) > 0


if __name__ == "__main__":
    sys.exit(0 if run_self_test() else 1)