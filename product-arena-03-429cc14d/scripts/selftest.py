"""Reproducible robustness self-test.

Builds a set of synthetic edge-case inputs in a temp directory (BibTeX, RIS,
missing manuscript, empty bibliography, malformed BibTeX, empty dir, PDF, DOCX),
runs the real pipeline on each, and prints a JSON matrix. Everything is generated
from this file, so the test needs no external fixtures.
"""
import io
import json
import os
import sys
import tempfile
import zipfile
import zlib

from pipeline import run_case
from docio import extract_pdf_text, extract_docx_text

BIB = """@article{smith2020,
  author = {Smith, John and Doe, Jane},
  title = {A Study of Deep Learning for Climate Modeling},
  journal = {Journal of Climate}, year = {2020}, volume = {33}, number = {5},
  pages = {100--120}, doi = {10.1175/JCLI-D-19-0001.1}
}
@article{smith2020dup,
  author = {Smith, John}, title = {A study of deep learning for climate modeling},
  journal = {Journal of Climate}, year = {2020}, doi = {10.1175/JCLI-D-19-0001.1}
}
@book{knuth1997, author = {Knuth, Donald E.}, title = {The Art of Computer Programming},
  publisher = {Addison-Wesley}, address = {Reading, MA}, year = {1997}}
"""
RIS = """TY  - JOUR
AU  - Lee, Min
TI  - Transformer Models for Protein Folding
JO  - Nature Methods
PY  - 2022
VL  - 19
IS  - 2
SP  - 101
EP  - 110
DO  - 10.1038/s41592-022-00001-2
ER  - 
"""
EN_MANUS = ("# Climate Modeling\n\nDeep learning has improved climate modeling "
            "substantially. Smith and Doe reported large gains in forecast skill "
            "using neural networks.\n\nClassical textbooks describe algorithms.\n")

LATEX_MANUS = r"""\documentclass{article}
\begin{document}
\section{Introduction}
As shown in Figure~\ref{fig:arch}, deep learning improves protein structure prediction. Equation~\eqref{eq:loss} defines the training loss.
\begin{figure}
\caption{Model architecture}
\label{fig:arch}
\end{figure}
\begin{equation}
\label{eq:loss}
L = (y - \hat y)^2
\end{equation}
Table~\ref{tab:res} summarises the CASP14 results.
\begin{table}
\caption{Results on CASP14}
\label{tab:res}
\end{table}
Appendix~\ref{app:data} lists the data.
\appendix
\section{Data}\label{app:data}
\end{document}
"""

BROKEN_XREF_MANUS = ("# 测试\n\n如图\\ref{fig:missing}所示，该结论需要来源支撑[1]。\n"
                     "正文还引用了公式\\eqref{eq:gone}。\n")

SMALL_REF = [{"id": "af", "type": "article",
              "title": "Highly accurate protein structure prediction with AlphaFold",
              "author": [{"family": "Jumper", "given": "John"}],
              "issued": {"date-parts": [[2021]]},
              "container-title": "Nature", "volume": "596", "page": "583-589",
              "DOI": "10.1038/s41586-021-03819-2",
              "keyword": ["AlphaFold", "protein structure prediction", "deep learning"]}]
SMALL_REFS = SMALL_REF + [{"id": "res2", "type": "article",
                           "title": "Deep residual learning for image recognition",
                           "author": [{"family": "He", "given": "Kaiming"}],
                           "issued": {"date-parts": [[2016]]},
                           "container-title": "CVPR", "page": "770-778",
                           "DOI": "10.1109/CVPR.2016.90",
                           "keyword": ["residual network", "deep learning"]}]
MIXED_STYLE_MANUS = ("# 测试\n\n第一个结论显著提升[1]。第二个结论也得到支持^[2]。\n")
CAPTION_MANUS = ("# 测试\n\n正文结论来自文献[2]。\n\n图1 方法示意来自文献[1]。\n")
BODY_MARKER_MANUS = ("# 测试\n\n[2] 残差网络可以缓解梯度消失。文献[1]给出了结构预测结果。\n\n"
                     "## 参考文献\n[1] 占位一.\n[2] 占位二.\n")
REFVAR_MANUS = ("# 测试\n\n结论来自文献[1]。\n\n## 参考文献（References）\n"
                "[1] 旧条目占位. 2019.\n")
TAIL_MANUS = ("# 测试\n\n结论来自文献[1]。\n\n## 参考文献\n[1] 旧条目占位. 2019.\n\n"
              "## 附录\n附录A 补充材料与额外说明。\n")
ENDNOTE = ("%0 Journal Article\n%A Jumper, John\n"
           "%T Highly accurate protein structure prediction with AlphaFold\n"
           "%J Nature\n%D 2021\n%R 10.1038/s41586-021-03819-2\n"
           "%K AlphaFold2\n%K CASP14\n")
CNKI = ("[1] 张三, 李四. 深度学习在蛋白质结构预测中的应用[J]. 计算机学报, 2021, 44(3): 1-10.\n"
        "[2] 王五. 注意力机制综述[J]. 软件学报, 2020, 31(2): 20-30.\n")
AMBIG_REFS = [
    {"id": "smith2020a", "type": "article",
     "title": "Deep learning for climate modeling",
     "author": [{"family": "Smith", "given": "John"}],
     "issued": {"date-parts": [[2020]]}, "container-title": "Journal A",
     "DOI": "10.1000/a"},
    {"id": "smith2020b", "type": "article",
     "title": "A survey of protein folding with transformers",
     "author": [{"family": "Smith", "given": "John"}],
     "issued": {"date-parts": [[2020]]}, "container-title": "Journal B",
     "DOI": "10.1000/b"},
]
AMBIG_MANUS = "# Climate\n\nAs noted by (Smith, 2020), forecasting improved markedly.\n"
REORDER_REFS = [
    {"id": "alpha", "type": "article", "title": "Alpha study of protein folding",
     "author": [{"family": "Ada", "given": "A"}],
     "issued": {"date-parts": [[2019]]}, "container-title": "Journal A",
     "DOI": "10.1000/alpha"},
    {"id": "beta", "type": "article", "title": "Beta study of ocean circulation",
     "author": [{"family": "Bob", "given": "B"}],
     "issued": {"date-parts": [[2020]]}, "container-title": "Journal B",
     "DOI": "10.1000/beta"},
    {"id": "gamma", "type": "article", "title": "Gamma study of cell signaling",
     "author": [{"family": "Cai", "given": "C"}],
     "issued": {"date-parts": [[2021]]}, "container-title": "Journal C",
     "DOI": "10.1000/gamma"},
]
REORDER_MANUS = ("# 测试\n\n第一个结论来自文献[3]。第二个结论来自文献[1]。\n")
MSREF_MANUS = ("# 测试\n\n第一个结论来自文献[1]。\n\n## 参考文献\n"
               "[1] Gamma study of cell signaling. Journal C, 2021.\n"
               "[2] Alpha study of protein folding. Journal A, 2019.\n"
               "[3] Beta study of ocean circulation. Journal B, 2020.\n")


def _large_refs(n=40):
    return [{"id": f"r{i + 1}", "type": "article",
             "title": (f"Research article {i + 1} about subject {i * 37 % 997} "
                       f"with unique marker {i * 13 % 89}"),
             "author": [{"family": f"Family{i + 1}", "given": "A"}],
             "issued": {"date-parts": [[2000 + (i % 20)]]},
             "container-title": "Journal of Testing",
             "volume": str(i + 1), "page": f"{i + 1}-{i + 9}",
             "DOI": f"10.1000/large.{i + 1}"} for i in range(n)]


LARGE_MANUS = ("# 大稿件\n\n"
               + "\n\n".join(f"第{i + 1}条结论来自文献[{i + 1}]。" for i in range(40))
               + "\n")
VARIANT_REFS = [
    {"id": "v1", "type": "inproceedings",
     "title": "Deep Residual Learning for Image Recognition",
     "author": [{"family": "He", "given": "Kaiming"}],
     "issued": {"date-parts": [[2016]]},
     "container-title": "Proceedings of CVPR", "volume": "1", "page": "770-778",
     "DOI": "10.1109/CVPR.2016.90"},
    {"id": "v2", "type": "inproceedings",
     "title": "Deep residual learning for image recognition.",
     "author": [{"family": "He", "given": "K."}],
     "issued": {"date-parts": [[2016]]},
     "DOI": "https://doi.org/10.1109/cvpr.2016.90",
     "abstract": "Database export with a DOI URL prefix and fewer fields."},
]


def _pdf_bytes(text):
    content = ("BT /F1 12 Tf 72 720 Td (" + text + ") Tj ET").encode("latin-1")
    comp = zlib.compress(content)
    return (b"%PDF-1.4\n1 0 obj\n<< /Length " + str(len(comp)).encode() +
            b" >>\nstream\n" + comp + b"\nendstream\nendobj\n%%EOF")


def _docx_bytes(text):
    xml = ('<?xml version="1.0"?><w:document xmlns:w="x"><w:body><w:p><w:r><w:t>'
           + text + '</w:t></w:r></w:p></w:body></w:document>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", xml)
    return buf.getvalue()


def _scanned_pdf_bytes():
    """A PDF with no text operators: stands in for a scanned page."""
    return (b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"
            b"trailer\n<< /Root 1 0 R >>\n%%EOF")


def build_cases(root):
    cases = {}

    def mk(name, case, manuscript=None, task="test"):
        d = os.path.join(root, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "case.json"), "w", encoding="utf-8") as fh:
            json.dump(case, fh, ensure_ascii=False)
        with open(os.path.join(d, "task.md"), "w", encoding="utf-8") as fh:
            fh.write(task)
        if manuscript is not None:
            with open(os.path.join(d, "manuscript.md"), "w", encoding="utf-8") as fh:
                fh.write(manuscript)
        cases[name] = d

    mk("bibtex_apa", {"case_id": "st-bibtex", "target_style": "APA 7",
                      "bibliography": BIB}, EN_MANUS)
    mk("ris_gb", {"case_id": "st-ris", "style": "GB/T 7714-2015",
                  "bibliography": RIS},
       "# 测试\n\nTransformer 模型在蛋白质折叠预测中表现良好。\n")
    mk("refs_only", {"case_id": "st-refs-only", "target_style": "GB/T 7714",
                     "references": [{"id": "a", "type": "article", "title": "Test Article",
                                     "author": [{"family": "Wang", "given": "Wei"}],
                                     "issued": {"date-parts": [[2021]]},
                                     "container-title": "Test Journal", "volume": "1",
                                     "page": "1-9", "DOI": "10.1000/xyz123"}]})
    mk("manuscript_only", {"case_id": "st-manuscript-only", "target_style": "GB/T 7714",
                           "language": "zh", "manuscript":
                           "# 标题\n\n这是一个需要引用但没有文献库的重要结论。", "references": []})
    mk("latex_xref", {"case_id": "st-latex", "target_style": "APA", "language": "en",
                      "manuscript": LATEX_MANUS, "references": SMALL_REF})
    mk("broken_xref", {"case_id": "st-broken-xref", "target_style": "GB/T 7714",
                       "language": "zh", "manuscript": BROKEN_XREF_MANUS,
                       "references": SMALL_REF})
    mk("mixed_marker_style", {"case_id": "st-mixed-style", "target_style": "GB/T 7714",
                              "language": "zh", "manuscript": MIXED_STYLE_MANUS,
                              "references": SMALL_REFS})
    mk("malformed_bibtex", {"case_id": "st-bad", "bibliography":
                            "@article{broken, title = {Never closed",
                            "target_style": "APA"},
       "Some manuscript text with 42% and a claim that needs a source.\n")
    d = os.path.join(root, "empty")
    os.makedirs(d, exist_ok=True)
    cases["empty_dir"] = d

    pdf_dir = os.path.join(root, "pdf_manuscript")
    os.makedirs(pdf_dir, exist_ok=True)
    with open(os.path.join(pdf_dir, "manuscript.pdf"), "wb") as fh:
        fh.write(_pdf_bytes("AlphaFold2 reaches high accuracy in CASP14 protein structure prediction."))
    with open(os.path.join(pdf_dir, "case.json"), "w", encoding="utf-8") as fh:
        json.dump({"case_id": "st-pdf", "target_style": "GB/T 7714",
                   "references": [{"id": "af", "type": "article",
                                   "title": "Highly accurate protein structure prediction with AlphaFold",
                                   "author": [{"family": "Jumper", "given": "John"}],
                                   "issued": {"date-parts": [[2021]]},
                                   "container-title": "Nature", "volume": "596",
                                   "page": "583-589", "DOI": "10.1038/s41586-021-03819-2",
                                   "keyword": ["AlphaFold2", "CASP14", "protein structure prediction"]}]},
                  fh, ensure_ascii=False)
    with open(os.path.join(pdf_dir, "task.md"), "w", encoding="utf-8") as fh:
        fh.write("Cite the PDF manuscript.")
    cases["pdf_manuscript"] = pdf_dir

    docx_dir = os.path.join(root, "docx_manuscript")
    os.makedirs(docx_dir, exist_ok=True)
    with open(os.path.join(docx_dir, "manuscript.docx"), "wb") as fh:
        fh.write(_docx_bytes("Deep learning improves protein structure prediction substantially."))
    with open(os.path.join(docx_dir, "case.json"), "w", encoding="utf-8") as fh:
        json.dump({"case_id": "st-docx", "target_style": "APA",
                   "references": [{"id": "af", "type": "article",
                                   "title": "Highly accurate protein structure prediction with AlphaFold",
                                   "author": [{"family": "Jumper", "given": "John"}],
                                   "issued": {"date-parts": [[2021]]},
                                   "container-title": "Nature", "DOI": "10.1038/s41586-021-03819-2",
                                   "keyword": ["deep learning", "protein structure prediction"]}]},
                  fh, ensure_ascii=False)
    with open(os.path.join(docx_dir, "task.md"), "w", encoding="utf-8") as fh:
        fh.write("Cite the DOCX manuscript.")
    cases["docx_manuscript"] = docx_dir

    mk("numbering_conflict", {"case_id": "st-num-conflict", "target_style": "GB/T 7714",
                              "language": "zh", "manuscript":
                              "# 测试\n\n该结论需要来源[9]，但文献库只有两条。\n",
                              "references": SMALL_REFS})
    mk("endnote_apa", {"case_id": "st-endnote", "target_style": "APA",
                       "bibliography": ENDNOTE},
       "Deep learning improves protein structure prediction substantially (AlphaFold2, CASP14).\n")
    mk("cnki_gb", {"case_id": "st-cnki", "target_style": "GB/T 7714",
                   "bibliography": CNKI},
       "# 测试\n\n深度学习在蛋白质结构预测中表现良好。\n")
    mk("footnote_style", {"case_id": "st-footnote", "target_style": "脚注",
                          "language": "zh", "manuscript":
                          "# 测试\n\nAlphaFold2 在蛋白质结构预测中取得突破。\n",
                          "references": SMALL_REF})
    mk("ambiguous_author_year", {"case_id": "st-ambiguous", "target_style": "APA",
                                 "language": "en", "manuscript": AMBIG_MANUS,
                                 "references": AMBIG_REFS})
    mk("renumber_reorder", {"case_id": "st-reorder", "target_style": "GB/T 7714",
                            "language": "zh", "manuscript": REORDER_MANUS,
                            "references": REORDER_REFS})
    mk("database_variant", {"case_id": "st-variant", "target_style": "GB/T 7714",
                            "language": "en", "manuscript":
                            "# ReID\n\nResidual networks improve image recognition.\n",
                            "references": VARIANT_REFS})
    mk("manuscript_ref_order", {"case_id": "st-msref", "target_style": "GB/T 7714",
                                "language": "zh", "manuscript": MSREF_MANUS,
                                "references": REORDER_REFS})
    mk("large_manuscript", {"case_id": "st-large", "target_style": "GB/T 7714",
                            "language": "zh", "references": _large_refs()},
       LARGE_MANUS)
    mk("caption_citation", {"case_id": "st-caption", "target_style": "GB/T 7714",
                            "language": "zh", "manuscript": CAPTION_MANUS,
                            "references": SMALL_REFS})
    mk("body_starts_with_marker", {"case_id": "st-body-marker",
                                   "target_style": "GB/T 7714", "language": "zh",
                                   "manuscript": BODY_MARKER_MANUS,
                                   "references": SMALL_REFS})
    mk("ref_heading_variant", {"case_id": "st-ref-variant",
                               "target_style": "GB/T 7714", "language": "zh",
                               "manuscript": REFVAR_MANUS,
                               "references": SMALL_REFS})
    mk("appendix_after_refs", {"case_id": "st-tail",
                               "target_style": "GB/T 7714", "language": "zh",
                               "manuscript": TAIL_MANUS,
                               "references": SMALL_REFS})
    mk("named_style_ieee", {"case_id": "st-ieee",
                            "target_style": "IEEE conference style",
                            "language": "en", "manuscript":
                            "# Test\n\nDeep learning improves protein structure prediction.\n",
                            "references": SMALL_REF})

    bad_dir = os.path.join(root, "corrupt_case_json")
    os.makedirs(bad_dir, exist_ok=True)
    with open(os.path.join(bad_dir, "case.json"), "w", encoding="utf-8") as fh:
        fh.write("{ this is not valid json")
    with open(os.path.join(bad_dir, "manuscript.md"), "w", encoding="utf-8") as fh:
        fh.write("# 标题\n\n文本以 42% 的速度增长，但没有可用文献库。\n")
    cases["corrupt_case_json"] = bad_dir

    scan_dir = os.path.join(root, "scanned_pdf")
    os.makedirs(scan_dir, exist_ok=True)
    with open(os.path.join(scan_dir, "manuscript.pdf"), "wb") as fh:
        fh.write(_scanned_pdf_bytes())
    with open(os.path.join(scan_dir, "case.json"), "w", encoding="utf-8") as fh:
        json.dump({"case_id": "st-scanned", "target_style": "GB/T 7714",
                   "references": SMALL_REF}, fh, ensure_ascii=False)
    with open(os.path.join(scan_dir, "task.md"), "w", encoding="utf-8") as fh:
        fh.write("Scanned PDF input.")
    cases["scanned_pdf"] = scan_dir
    return cases


def run_all():
    root = tempfile.mkdtemp(prefix="cite_selftest_")
    out = tempfile.mkdtemp(prefix="cite_selftest_out_")
    cases = build_cases(root)
    results = {}
    ok = True
    for name, path in sorted(cases.items()):
        dest = os.path.join(out, name)
        try:
            r = run_case(path, dest)
            has_result = os.path.isfile(os.path.join(dest, "result.json"))
            results[name] = {"status": r["status"], "result_json": has_result,
                             "refs_in": r["metrics"]["input_reference_count"],
                             "refs_out": r["metrics"]["canonical_reference_count"],
                             "citations": r["metrics"]["citation_count"],
                             "inserted": r["metrics"]["citations_inserted"],
                             "manuscript_chars": r["metrics"]["manuscript_chars"],
                             "dangling": r["metrics"]["dangling_citation_count"],
                             "uncited": r["metrics"]["uncited_reference_count"],
                             "numbering": r["metrics"]["numbering_continuous"],
                             "xref_unresolved": r["metrics"].get("cross_reference_unresolved"),
                             "xref_passes": r["metrics"].get("cross_reference_passes"),
                             "xref_converged": r["metrics"].get("cross_reference_converged"),
                             "marker_style_consistent": r["metrics"].get(
                                 "citation_marker_style_consistent"),
                             "ambiguous": r["metrics"].get("ambiguous_author_year_count"),
                             "enw_written": os.path.isfile(os.path.join(dest, "references.enw.txt")),
                             "footnote_rendered": (
                                 "[^1]" in (r.get("manuscript") or "")
                                 and "[^1]:" in (r.get("manuscript") or "")),
                             "appendix_ok": ("Appendix~1" in (r.get("manuscript") or "")),
                             "first_source": (r["citations"][0]["source_ids"]
                                              if r.get("citations") else None),
                             "caption_ok": ("方法示意来自文献[2]"
                                            in (r.get("manuscript") or "")
                                            and r["metrics"]["citation_count"] == 2),
                             "body_marker_ok": (r["metrics"]["citation_count"] == 2
                                                and r["metrics"]["dangling_citation_count"] == 0),
                             "ref_replaced": any(
                                 c.get("action") == "replace_reference_section"
                                 for c in r.get("change_records", [])),
                             "tail_preserved": ("附录A 补充材料与额外说明。"
                                                in (r.get("manuscript") or "")),
                             "target_style": r.get("target_style")}
            if not has_result:
                ok = False
        except Exception as exc:  # a crash is a test failure
            ok = False
            results[name] = {"status": "CRASH", "error": f"{type(exc).__name__}: {exc}"}
    # direct extractor checks
    pdf_text, pdf_warn = extract_pdf_text(_pdf_bytes("PDF extraction check 2024."))
    docx_text, docx_warn = extract_docx_text(_docx_bytes("DOCX extraction check 2024."))
    lat = results.get("latex_xref", {})
    brk = results.get("broken_xref", {})
    mix = results.get("mixed_marker_style", {})
    xref_checks = {
        "latex_resolved_all": lat.get("xref_unresolved") == 0,
        "latex_converged": lat.get("xref_converged") is True,
        "latex_multipass": (lat.get("xref_passes") or 0) >= 2,
        "broken_flagged": (brk.get("xref_unresolved") or 0) >= 1,
        "broken_not_converged": brk.get("xref_converged") is False,
        "mixed_style_flagged": mix.get("marker_style_consistent") is False,
    }
    corrupt = results.get("corrupt_case_json", {})
    scan = results.get("scanned_pdf", {})
    numc = results.get("numbering_conflict", {})
    reliability_checks = {
        "corrupt_json_no_crash": corrupt.get("result_json") is True,
        "scanned_pdf_no_crash": scan.get("result_json") is True,
        "numbering_conflict_flagged": (numc.get("dangling") or 0) >= 1,
    }
    enw = results.get("endnote_apa", {})
    cnki = results.get("cnki_gb", {})
    foot = results.get("footnote_style", {})
    amb = results.get("ambiguous_author_year", {})
    format_checks = {
        "endnote_parsed": (enw.get("refs_in") or 0) >= 1,
        "endnote_export_written": enw.get("enw_written") is True,
        "cnki_parsed": (cnki.get("refs_in") or 0) >= 2,
        "footnote_rendered": foot.get("footnote_rendered") is True,
        "ambiguous_author_year_flagged": (amb.get("ambiguous") or 0) >= 1,
    }
    reorder = results.get("renumber_reorder", {})
    variant = results.get("database_variant", {})
    msref = results.get("manuscript_ref_order", {})
    caption = results.get("caption_citation", {})
    bodymk = results.get("body_starts_with_marker", {})
    refvar = results.get("ref_heading_variant", {})
    tailc = results.get("appendix_after_refs", {})
    renumber_checks = {
        "reorder_renumbered": (reorder.get("numbering") is True
                               and reorder.get("dangling") == 0
                               and reorder.get("uncited") == 1),
        "database_variant_deduped": (variant.get("refs_in") == 2
                                     and variant.get("refs_out") == 1),
        "appendix_xref_resolved": lat.get("appendix_ok") is True,
        "manuscript_ref_order_respected": msref.get("first_source") == ["gamma"],
        "caption_citation_renumbered": caption.get("caption_ok") is True,
        "body_marker_processed": bodymk.get("body_marker_ok") is True,
        "ref_heading_variant_replaced": refvar.get("ref_replaced") is True,
        "appendix_after_refs_preserved": tailc.get("tail_preserved") is True,
    }
    large = results.get("large_manuscript", {})
    scale_checks = {
        "large_manuscript_ok": (large.get("refs_in") == 40
                                and large.get("citations") == 40
                                and large.get("numbering") is True
                                and large.get("dangling") == 0),
    }
    ieee = results.get("named_style_ieee", {})
    style_checks = {"named_style_token": ieee.get("target_style") == "ieee"}
    ok = (ok and all(xref_checks.values()) and all(reliability_checks.values())
          and all(format_checks.values()) and all(renumber_checks.values())
          and all(scale_checks.values()) and all(style_checks.values()))
    payload = {
        "cases": results,
        "extractors": {
            "pdf": {"text_ok": "PDF extraction check" in pdf_text, "warning": pdf_warn},
            "docx": {"text_ok": "DOCX extraction check" in docx_text, "warning": docx_warn},
        },
        "xref_checks": xref_checks,
        "reliability_checks": reliability_checks,
        "format_checks": format_checks,
        "renumber_checks": renumber_checks,
        "scale_checks": scale_checks,
        "style_checks": style_checks,
        "all_result_json_written": ok,
    }
    blocks = [xref_checks, reliability_checks, format_checks,
              renumber_checks, scale_checks, style_checks]
    passed = sum(1 for v in results.values() if v.get("status") != "CRASH")
    passed += sum(sum(1 for x in b.values() if x) for b in blocks)
    total = len(results) + sum(len(b) for b in blocks)
    return ok, passed, total, payload


def main():
    ok, passed, total, payload = run_all()
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
