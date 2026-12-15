"""Self-test: run the full pipeline on an in-memory synthetic case, assert real
artifacts (pptx / format_check / evidence_map / result.json), and prove the
format-check verifier actually FLAGS deviations (a no-op verifier fails here).

Run from a clean copy (not the 50-file package) so no bytecode lands in the
package:
    PYTHONDONTWRITEBYTECODE=1 python scripts/selftest.py
"""
import os
import shutil
import sys
import tempfile
import json

# allow running both as `python scripts/selftest.py` and `python -m scripts.selftest`
if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from scripts import common, format_check, template
else:
    from . import common, format_check, template


_SYNTH = {
    "case_id": "selftest-synth-001",
    "task": {"audience": "lab", "time_minutes": 5, "target_slides": 4},
    "material": {
        "title": "A Study of Dropout for Vision Models",
        "authors": "Test Author",
        "text": ("Abstract\n"
                 "Vision models overfit on small data. We test structured dropout. "
                 "It improves accuracy by 2.1 points on ImageNet.\n\n"
                 "Introduction\nOverfitting hurts generalization. Why does it "
                 "persist? Regularization is costly.\n\n"
                 "Method\nWe drop attention heads at training time only.\n\n"
                 "Results\nAccuracy rises from 81.3 to 83.4 percent. Figure 1 "
                 "shows the curve.\n\n"
                 "Conclusion\nStructured dropout is a cheap regularizer.")
    },
    "constraints": {"target_slides": 4},
    "output_contract": {
        "presentation_pptx": "editable pptx",
        "format_report": "audit",
        "evidence_map": "page evidence",
    },
}


def _run_pipeline(case_dict, tmp):
    from scripts import pipeline
    case_path = os.path.join(tmp, "case.json")
    work = os.path.join(tmp, "work")
    out = os.path.join(tmp, "out")
    common.dump_json(case_dict, case_path)
    pipeline.run(case_path=case_path, work_dir=work, out_dir=out)
    return out


def test_pipeline():
    tmp = tempfile.mkdtemp(prefix="ppt_skill_")
    try:
        out = _run_pipeline(_SYNTH, tmp)
        res = common.load_json(os.path.join(out, "result.json"))
        assert res["case_id"] == "selftest-synth-001", "case_id echoed"
        assert res["status"] in ("success", "partial"), "status present"
        assert os.path.isfile(os.path.join(out, "presentation.pptx")), "pptx exists"
        assert os.path.isfile(os.path.join(out, "format_check.json")), "format_check exists"
        assert os.path.isfile(os.path.join(out, "evidence_map.json")), "evidence_map exists"

        ac = common.load_json(os.path.join(out, "format_check.json"))
        assert ac["slide_count"] >= 3, "multiple slides"
        assert ac["slide_size_ok"] is True, "slide size ok"
        assert ac["theme_fonts_roundtrip_ok"] is True, "theme fonts roundtrip"
        assert ac["fonts_off_spec"] == [], "no off-spec fonts"
        assert ac["issue_count"]["error"] == 0, "no format errors"

        # master-layout inheritance: every slide's layout belongs to the master
        from pptx import Presentation
        prs = Presentation(os.path.join(out, "presentation.pptx"))
        master_layouts = prs.slide_masters[0].slide_layouts
        for s in prs.slides:
            assert any(s.slide_layout is ly for ly in master_layouts), \
                "layout not from master on slide"

        # output_contract fields lifted top-level
        for field in _SYNTH["output_contract"]:
            assert field in res, "contract field %s lifted" % field

        em = common.load_json(os.path.join(out, "evidence_map.json"))
        assert em["stat"]["verified"] >= 1, "some evidence verified"
        # figure_check + reproducibility (逐页核对载体) present and consistent
        assert os.path.isfile(os.path.join(out, "figure_check.json")), "figure_check exists"
        fc = common.load_json(os.path.join(out, "figure_check.json"))
        assert fc["stat"]["unverified"] == 0, "no unverified figure refs in synth"
        assert len(res["reproducibility"]["page_inventory"]) == ac["slide_count"], \
            "page_inventory covers every slide"
        # determinism: re-run must produce identical page_inventory + fingerprints
        out2 = _run_pipeline(_SYNTH, tempfile.mkdtemp(prefix="ppt_rerun_"))
        res2 = common.load_json(os.path.join(out2, "result.json"))
        assert res["reproducibility"]["page_inventory"] == \
            res2["reproducibility"]["page_inventory"], "page_inventory deterministic"
        assert res["reproducibility"]["input_fingerprint"] == \
            res2["reproducibility"]["input_fingerprint"], "input fingerprint deterministic"
        print("[ok] pipeline: slides=%d verified=%d + figure_check + reproducible page_inventory" %
              (ac["slide_count"], em["stat"]["verified"]))
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_falsification():
    """Inject a forged quote and a font deviation; both must be flagged."""
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN

    tmp = tempfile.mkdtemp(prefix="ppt_skill_")
    try:
        # --- forged quote must be caught by evidence verifier ---
        import copy
        fake = copy.deepcopy(_SYNTH)
        fake["material"]["text"] = (fake["material"]["text"] +
                                    "\n\nFakeSection\nA totally invented result: "
                                    "classification accuracy is 99.99 percent.")
        out = _run_pipeline(fake, tmp)
        em = common.load_json(os.path.join(out, "evidence_map.json"))
        # at least one unverified/fuzzy should appear because the deck excerpts
        # the invented sentence too (the engine only checks the plan's quotes).
        # Instead, assert the verifier itself works on a forged quote directly:
        from scripts import result as result_mod
        _, stat = result_mod.build_evidence_map(
            {"slides": [{"title": "x", "role": "content", "claim": "y",
                         "bullets": [], "figure_refs": [],
                         "evidence": [{"quote": "accuracy is 99.99 percent",
                                       "source_id": "sec:fake"}]}]},
            _SYNTH["material"]["text"])
        assert stat["unverified"] >= 1, "forged quote flagged"
        print("[ok] forged quote -> unverified (verifier not a no-op)")

        # --- font/size deviation must be flagged by format_check ---
        prs = Presentation()
        spec = dict(template.DEFAULT_TEMPLATE_SPEC)
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        s = prs.slides.add_slide(prs.slide_layouts[1])
        ph = s.placeholders[0]
        ph.text_frame.text = "Title"
        run = ph.text_frame.paragraphs[0].runs[0]
        run.font.name = "Wingdings"        # off-spec font
        run.font.size = Pt(40)             # out of hierarchy range
        run.font.color.rgb = RGBColor(0xFF, 0x00, 0x00)
        p = s.placeholders[1].text_frame.paragraphs[0]
        p.text = "body"
        dev_path = os.path.join(tmp, "dev.pptx")
        prs.save(dev_path)

        audit = format_check.audit(dev_path, spec)
        assert "Wingdings" in audit["fonts_used"], "deviant font inventoried"
        assert any("Wingdings" in f for f in audit["fonts_off_spec"]), \
            "off-spec font flagged"
        assert (audit["issue_count"]["warn"] + audit["issue_count"]["error"]) >= 1, \
            "size/color deviation flagged as issue"
        print("[ok] font/size deviation -> flagged (audit not a no-op)")

        # --- empty title placeholder (占位符残留) must be flagged ---
        prs2 = Presentation()
        prs2.slide_width = Inches(13.333)
        prs2.slide_height = Inches(7.5)
        s2 = prs2.slides.add_slide(prs2.slide_layouts[1])
        # leave the title placeholder empty; only fill the body (simulates the
        # 'textbox dumped, title placeholder left as残留' failure mode)
        s2.placeholders[1].text_frame.text = "body only"
        empty_path = os.path.join(tmp, "empty.pptx")
        prs2.save(empty_path)
        audit2 = format_check.audit(empty_path, spec)
        errs2 = [i for i in audit2["issues_errors"]
                 if i.get("check") == "empty_title_placeholder"]
        assert len(errs2) >= 1, "empty title placeholder flagged"
        assert audit2["placeholder_coverage"]["slides_styled"] == 0, \
            "empty-title slide is NOT counted as styled"
        print("[ok] empty title placeholder -> flagged (残留 check not a no-op)")

        # --- output_contract weighted matching: a field naming the deck must
        # route to 'presentation' (not 'outline'), leveraging word stems ---
        res = result_mod.resolve_contract(
            {"editable_deck_pptx": "the editable deck"},
            {"presentation": "presentation.pptx", "outline": []})
        assert res[0]["matched_slot"] == "presentation", \
            "editable_deck_pptx -> presentation"
        res2 = result_mod.resolve_contract(
            {"rendered_previews": "PNG previews of each page"},
            {"previews": {}, "format_check": "f"})
        assert res2[0]["matched_slot"] == "previews", \
            "rendered_previews -> previews (stem + description weight)"
        print("[ok] output_contract weighted matching routes correctly")

        # --- 图号与正文引用错位 must be caught by figure_check ---
        _, fstat, fextra = result_mod.build_figure_check(
            {"slides": [{"title": "x", "role": "content",
                         "figure_refs": ["fig:1", "fig:99"], "bullets": [],
                         "evidence": []}]},
            _SYNTH["material"]["text"] + "\nFigure 1 shows the curve.")
        assert fstat["verified"] >= 1 and fstat["unverified"] >= 1, \
            "fig:1 verified AND fig:99 unverified (校验器非空转)"
        assert "99" not in fextra["material_figures"], \
            "material has no Figure/Table 99"
        print("[ok] fig ref mismatch (fig:99 not in material) -> unverified")
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    common.setup_utf8_stdio()
    ok = 0
    fail = 0
    for name, fn in (("pipeline", test_pipeline), ("falsification", test_falsification)):
        try:
            if fn():
                ok += 1
            else:
                fail += 1
        except Exception as e:
            fail += 1
            print("[FAIL] %s: %s" % (name, e))
            import traceback; traceback.print_exc()
    print("SELF-TEST: %d passed, %d failed" % (ok, fail))
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())