"""Generate a tiny uncompressed-text PDF for demonstrating the zero-dependency
extractor.  Run:  python3 make_sample_pdf.py sample.pdf

The content is a clearly-labelled synthetic example (not a real publication);
it exists only so the skill can be exercised end to end without external files.
"""

from __future__ import annotations

import sys

TITLE = "Glucose Uptake in Cultured Cells: A Synthetic Example"
BODY = [
    ("heading", "Abstract"),
    ("paragraph",
     "We measured glucose uptake in cultured cells. The transporter GLUT4 was "
     "overexpressed in vitro, and uptake increased 2.5-fold at 10 mM glucose [1]."),
    ("caption", "Table 1. Uptake by treatment group."),
    ("table_header", "Group  n  Uptake (nmol/min)"),
    ("table_row", "Control  6  3.1"),
    ("table_row", "Inhibitor  6  1.9"),
    ("caption", "Figure 1. Dose-response curve for GLUT4."),
    ("equation", "Uptake = Vmax [S] / (Km + [S])    (1)"),
    ("heading", "Results"),
    ("paragraph",
     "Uptake did not differ between groups (p < 0.05); however, the inhibitor "
     "reduced transport by 40%. This may suggest a potential role for GLUT4. "
     "See Fig. 1 and Table 2."),
    ("heading", "References"),
    ("reference", "[1] Example A, et al. J Synthetic Biol. 2020;10.0000/example"),
]


def _esc(s):
    return s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _content_stream():
    lines = ["BT", "/F1 14 Tf", "72 720 Td", "(%s) Tj" % _esc(TITLE), "ET", "BT"]
    y = 690
    first = True
    for kind, text in BODY:
        size = 11 if kind != "heading" else 12
        if first:
            lines.append("/F1 %d Tf" % size)
            first = False
        lines.append("1 0 0 1 72 %d Tm" % y)
        lines.append("(%s) Tj" % _esc(text))
        lines.append("/F1 11 Tf")
        y -= 28
    lines.append("ET")
    return "\n".join(lines).encode("latin-1")


def build(path):
    stream = _content_stream()
    objs = {}
    objs[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objs[3] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
               b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>")
    objs[4] = b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"
    objs[5] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"

    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for i in range(1, 6):
        offsets[i] = len(out)
        out += b"%d 0 obj\n" % i + objs[i] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n"
    for i in range(1, 6):
        out += b"%010d 00000 n \n" % offsets[i]
    out += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref
    with open(path, "wb") as fh:
        fh.write(bytes(out))
    return path


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "sample.pdf"
    print(build(target))
