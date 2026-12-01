#!/usr/bin/env python3
"""Exercise abnormal inputs through the real entry point and record results."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parents[1]
REPRO = PKG_ROOT / "src" / "reproduce.py"
EVID = Path(os.environ.get("EVID_DIR", str(PKG_ROOT / "evidence")))


def _run(name, case, task, out, env=None):
    cmd = [sys.executable, str(REPRO), "--case", str(case), "--task", str(task), "--out", str(out)]
    p = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **(env or {})})
    rj = out / "result.json"
    rec = {"name": name, "cmd": " ".join(cmd), "exit_code": p.returncode,
           "stdout": p.stdout[-2000:], "stderr": p.stderr[-2000:],
           "result_json_exists": rj.exists()}
    if rj.exists():
        try:
            r = json.loads(rj.read_text(encoding="utf-8"))
            rec.update({"status": r.get("status"), "case_id": r.get("case_id"),
                        "gaps": len(r.get("gaps", [])), "warnings": r.get("warnings", [])[:6],
                        "artifacts": len(r.get("artifacts", []))})
        except Exception as exc:
            rec["result_parse_error"] = str(exc)
    return rec


def _run_permission(root: Path):
    """Run the real entry point as `nobody` against a file with mode 000.

    A root process can read mode-000 files, so this case is only meaningful when
    privileges can be dropped (root + setpriv). Otherwise it is recorded as skipped
    rather than pretending the permission path was exercised.
    """
    name = "permission_denied_file"
    if os.geteuid() != 0 or not shutil.which("setpriv"):
        return {"name": name, "skipped": True,
                "reason": "cannot drop privileges in this container"}
    os.chmod(root, 0o777)
    d = root / "permission"
    out = root / "out_permission"
    d.mkdir(mode=0o777)
    out.mkdir(mode=0o777)
    os.chmod(d, 0o777)
    os.chmod(out, 0o777)
    (d / "case.json").write_text(json.dumps({"case_id": "edge-permission"}), encoding="utf-8")
    (d / "task.md").write_text("Write methods from the material.", encoding="utf-8")
    secret = d / "secret.yaml"
    secret.write_text("batch_size: 16\nlearning_rate: 0.001\n", encoding="utf-8")
    os.chmod(secret, 0o000)
    cmd = ["setpriv", "--reuid=65534", "--regid=65534", "--clear-groups",
           sys.executable, str(REPRO), "--case", str(d / "case.json"),
           "--task", str(d / "task.md"), "--out", str(out)]
    p = subprocess.run(cmd, capture_output=True, text=True,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    rj = out / "result.json"
    rec = {"name": name, "cmd": " ".join(cmd), "exit_code": p.returncode,
           "stdout": p.stdout[-2000:], "stderr": p.stderr[-2000:],
           "result_json_exists": rj.exists(), "privilege_dropped": True}
    if rj.exists():
        try:
            r = json.loads(rj.read_text(encoding="utf-8"))
            unreadable = [s.get("path") for s in r.get("sources", []) if not s.get("readable")]
            warnings = r.get("warnings", [])
            rec.update({"status": r.get("status"), "gaps": len(r.get("gaps", [])),
                        "warnings": warnings[:8], "unreadable_sources": unreadable,
                        "permission_error_detected": any(
                            "permission denied" in str(w).lower() for w in warnings)})
        except Exception as exc:
            rec["result_parse_error"] = str(exc)
    return rec


def main() -> int:
    EVID.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="wkedge_"))
    records = []

    # 1) case/task both missing
    records.append(_run("missing_case_and_task", root / "nope.json", root / "nope.md",
                        root / "out_missing"))

    # 2) malformed case.json + empty material
    d2 = root / "malformed"; d2.mkdir()
    (d2 / "case.json").write_text("{not valid json", encoding="utf-8")
    (d2 / "task.md").write_text("Write methods section.", encoding="utf-8")
    (d2 / "empty.txt").write_text("", encoding="utf-8")
    records.append(_run("malformed_case_empty_material", d2 / "case.json", d2 / "task.md",
                        root / "out_malformed"))

    # 3) no-text-layer PDF alongside a tiny valid text file
    d3 = root / "scanned"; d3.mkdir()
    (d3 / "case.json").write_text(json.dumps({"case_id": "edge-pdf", "title": "PDF case"}), encoding="utf-8")
    (d3 / "task.md").write_text("Write a methods section from the attached PDF.", encoding="utf-8")
    (d3 / "paper.pdf").write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n")
    records.append(_run("scanned_pdf_no_text", d3 / "case.json", d3 / "task.md",
                        root / "out_pdf"))

    # 4) unreadable binary + valid text with facts
    d4 = root / "binary"; d4.mkdir()
    (d4 / "case.json").write_text(json.dumps({"case_id": "edge-binary", "title": "Binary case"}), encoding="utf-8")
    (d4 / "task.md").write_text("Write methods.", encoding="utf-8")
    (d4 / "weights.bin").write_bytes(bytes(range(256)) * 8)
    (d4 / "config.yaml").write_text("batch_size: 16\nlearning_rate: 0.001\nseed: 7\n", encoding="utf-8")
    records.append(_run("binary_plus_config", d4 / "case.json", d4 / "task.md",
                        root / "out_binary"))

    # 5) symlink must be skipped, not followed
    d5 = root / "symlink"; d5.mkdir()
    (d5 / "case.json").write_text(json.dumps({"case_id": "edge-symlink"}), encoding="utf-8")
    (d5 / "task.md").write_text("Write methods.", encoding="utf-8")
    secret = root / "outside_secret.txt"
    secret.write_text("batch_size: 9999\n", encoding="utf-8")
    try:
        os.symlink(secret, d5 / "link.txt")
    except OSError:
        pass
    records.append(_run("symlink_skipped", d5 / "case.json", d5 / "task.md", root / "out_symlink"))

    # 6) permission denied (real privilege drop; skipped if not possible)
    records.append(_run_permission(root))

    summary = {"root": str(root), "records": records}
    (EVID / "edge_cases.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    with open(EVID / "edge_cases.log", "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    for r in records:
        if r.get("skipped"):
            print(f"{r['name']:28s} skipped: {r.get('reason')}")
            continue
        print(f"{r['name']:28s} exit={r['exit_code']} result={r['result_json_exists']} "
              f"status={r.get('status')} gaps={r.get('gaps')}")
    ok = all(r.get("skipped") or (r["exit_code"] == 0 and r["result_json_exists"])
             for r in records)
    perm = next((r for r in records if r["name"] == "permission_denied_file"), {})
    if not perm.get("skipped"):
        ok = ok and bool(perm.get("permission_error_detected"))
    passed = sum(1 for r in records
                 if r.get("skipped") or (r.get("exit_code") == 0 and r.get("result_json_exists")))
    print(f"EDGE-CASES {'OK' if ok else 'FAILED'} {passed}/{len(records)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
