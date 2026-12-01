#!/usr/bin/env python3
"""End-to-end selftest of the real entry point on normal and abnormal inputs."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ENTRY = ROOT / "src" / "reproduce.py"


def blank_pdf(path: Path):
    content = b"0 0 612 792 re S\n"
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << >> >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"endstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n").encode()
    path.write_bytes(out)


def run(input_dir: Path, out: Path, extra=None):
    cmd = [sys.executable, str(ENTRY), "--input-dir", str(input_dir),
           "--out", str(out), "--workdir", str(out.parent / "work")]
    if extra:
        cmd += extra
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    data = json.loads(out.read_text()) if out.exists() else {}
    return p.returncode, data, p.stdout, p.stderr


def main():
    tmp = Path(tempfile.mkdtemp(prefix="nanopub_selftest_"))
    report = {"tmp": str(tmp), "cases": []}

    # 1. missing input
    d = tmp / "missing"; d.mkdir()
    rc, data, _, err = run(d, tmp / "missing.json")
    report["cases"].append({"case": "missing_input", "exit": rc,
                            "status": data.get("status"), "has_uncertainties": bool(data.get("uncertainties")),
                            "ok": rc == 0 and data.get("status") == "failed"})

    # 2. empty text
    d = tmp / "empty"; d.mkdir()
    (d / "case.json").write_text(json.dumps({"case_id": "empty", "material": "empty.txt"}))
    (d / "task.md").write_text("What is reported?")
    (d / "empty.txt").write_text("")
    rc, data, _, _ = run(d, tmp / "empty.json")
    report["cases"].append({"case": "empty_text", "exit": rc, "status": data.get("status"),
                            "ok": rc == 0 and data.get("status") in ("partial", "failed")})

    # 3. scanned PDF (no text layer)
    d = tmp / "scan"; d.mkdir()
    (d / "case.json").write_text(json.dumps({"case_id": "scan", "material": "blank.pdf"}))
    (d / "task.md").write_text("Summarise the findings.")
    blank_pdf(d / "blank.pdf")
    rc, data, _, _ = run(d, tmp / "scan.json")
    unc = json.dumps(data.get("uncertainties", []), ensure_ascii=False)
    report["cases"].append({"case": "scanned_pdf", "exit": rc, "status": data.get("status"),
                            "ocr_flagged": "ocr_required" in unc,
                            "ok": rc == 0 and data.get("status") in ("partial", "failed") and "ocr_required" in unc})

    # 4. corrupt PDF
    d = tmp / "corrupt"; d.mkdir()
    (d / "case.json").write_text(json.dumps({"case_id": "corrupt", "material": "bad.pdf"}))
    (d / "bad.pdf").write_bytes(b"%PDF-1.4\nnot really a pdf\n")
    rc, data, _, _ = run(d, tmp / "corrupt.json")
    report["cases"].append({"case": "corrupt_pdf", "exit": rc, "status": data.get("status"),
                            "ok": rc == 0 and data.get("status") in ("partial", "failed")})

    # 5. override gate on the real example
    ex = ROOT / "examples"
    proof = tmp / "proof.json"
    rc0, base_data, _, _ = run(ex, proof)
    quote = base_data["assertions"][0]["evidence"]["quote"]
    ov = tmp / "claims_override.json"
    ov.write_text(json.dumps({"claims": [
        {"claim": "Verified override claim.", "quote": quote},
        {"claim": "Fabricated claim.", "quote": "this sentence does not exist in the paper"},
    ]}))
    rc, data, _, _ = run(ex, tmp / "override.json", ["--overrides", str(ov)])
    rep = data.get("override_report", {})
    report["cases"].append({"case": "override_gate", "exit": rc, "status": data.get("status"),
                            "accepted": rep.get("accepted"), "rejected": rep.get("rejected"),
                            "ok": rc == 0 and rep.get("accepted") == 1 and rep.get("rejected") == 1})

    ok = all(c["ok"] for c in report["cases"])
    report["all_ok"] = ok
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
