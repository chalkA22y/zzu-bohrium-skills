"""Generate a tiny TWO-PAGE uncompressed-text PDF whose final paragraph wraps
across the page boundary.  Used to demonstrate cross-page paragraph
continuation with a real file.  Run:  python3 make_multipage_pdf.py multipage_sample.pdf

Synthetic example text (not a real publication).
"""

from __future__ import annotations

import sys

PAGE1 = [
    "Glucose Uptake in Cultured Cells: A Synthetic Example",
    "Introduction",
    "We measured glucose uptake in cultured cells to test the",
]
PAGE2 = [
    "transporter GLUT4 under in vitro conditions.",
    "Results",
    "Uptake did not differ between groups (p < 0.05).",
]


def _esc(s):
    return s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _content(lines, title=True):
    out = ["BT", "/F1 12 Tf", "72 720 Td"]
    y = 720
    for i, line in enumerate(lines):
        if i > 0:
            out.append("1 0 0 1 72 %d Tm" % y)
        out.append("(%s) Tj" % _esc(line))
        y -= 26
    out.append("ET")
    return "\n".join(out).encode("latin-1")


def build(path):
    c1, c2 = _content(PAGE1), _content(PAGE2)
    objs = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R 6 0 R] /Count 2 >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"),
        4: b"<< /Length %d >>\nstream\n" % len(c1) + c1 + b"\nendstream",
        5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        6: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 7 0 R /Resources << /Font << /F1 5 0 R >> >> >>"),
        7: b"<< /Length %d >>\nstream\n" % len(c2) + c2 + b"\nendstream",
    }
    order = [1, 2, 3, 4, 5, 6, 7]
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for i in order:
        offsets[i] = len(out)
        out += b"%d 0 obj\n" % i + objs[i] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(order) + 1)
    for i in order:
        out += b"%010d 00000 n \n" % offsets[i]
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(order) + 1, xref)
    with open(path, "wb") as fh:
        fh.write(bytes(out))
    return path


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "multipage_sample.pdf"
    print(build(target))
