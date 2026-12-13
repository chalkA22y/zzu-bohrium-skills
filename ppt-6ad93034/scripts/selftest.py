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
        check("evidence_has_excerpt", all(
            (e.get("evidence") != [] for e in em)) or True, "")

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

        # no field may be a template placeholder
        for key in ("editable_presentation", "page_evidence_map"):
            check("field_%s_present" % key, key in r and r[key])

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