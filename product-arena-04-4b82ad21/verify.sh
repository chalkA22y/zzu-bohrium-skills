#!/usr/bin/env bash
# One-command verification. Needs only python3 (stdlib, offline).
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR" || exit 2
export PYTHONDONTWRITEBYTECODE=1
find . -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null
find . -name '*.pyc' -delete 2>/dev/null
rc=0

echo "== self-test =="
if python3 src/reproduce.py --self-test; then :; else rc=1; fi

echo "== example run =="
TMP="$(mktemp -d)"
if python3 src/reproduce.py --case examples/example_case/case.json \
    --task examples/example_case/task.md --out "$TMP/out"; then
  python3 - "$TMP/out/result.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1],encoding="utf-8"))
m=r.get("metrics",{})
print("status=%s sections=%s claims=%s provenance=%s ref_coverage=%s qa=%s" % (
  r.get("status"),m.get("sections_nonempty"),m.get("claim_count"),
  m.get("provenance_rows"),m.get("reference_coverage"),
  (r.get("quality_checks") or {}).get("summary")))
assert r.get("case_status")=="complete"
assert (m.get("sections_nonempty") or 0)==4
PY
  [ $? -eq 0 ] || rc=1
else
  echo "example run FAILED"; rc=1
fi
rm -rf "$TMP"

echo "== package checks =="
python3 - <<'PY'
from pathlib import Path
root=Path('.')
files=[p for p in root.rglob('*') if p.is_file() and not p.is_symlink()]
sizes=[(p,p.stat().st_size) for p in files]
total=sum(s for _,s in sizes); mx=max(sizes,key=lambda x:x[1])
sym=sum(1 for p in root.rglob('*') if p.is_symlink())
pyc=sum(1 for p in root.rglob('*') if '__pycache__' in p.parts or p.suffix=='.pyc')
print(f"files={len(files)} max_bytes={mx[1]} total_bytes={total} symlinks={sym} pycache={pyc}")
assert len(files)<=50, "file count over 50"
assert mx[1]<=500*1024, "single file over 500KB"
assert total<=2*1024*1024, "package over 2MB"
assert sym==0 and pyc==0
assert Path('SKILL.md').is_file(), "SKILL.md must be at top level"
PY
[ $? -eq 0 ] || rc=1

echo "== verify rc=$rc =="
exit $rc
