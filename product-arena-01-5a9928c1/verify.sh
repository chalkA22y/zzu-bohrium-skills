#!/usr/bin/env bash
# One-command acceptance check: self-test, example assemble, entry-layout smoke.
set -u
cd "$(dirname "$0")" || exit 2
rc=0
echo "== self-test =="
python3 src/reproduce.py --self-test || rc=1
echo "== example assemble =="
tmp="$(mktemp -d)"
if python3 src/reproduce.py --case examples/case.json --out "$tmp/result.json" \
        --translations examples/translations.json; then
  python3 - "$tmp/result.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1], encoding="utf-8"))
v = r.get("verification") or {}
print("status=%s parse=%s case=%s overall=%s segments=%s" % (
    r.get("status"), (r.get("parse") or {}).get("status"),
    r.get("case_status"), v.get("overall_pass_rate"),
    r.get("source", {}).get("segment_count")))
PY
else
  rc=1
fi
echo "== help/version =="
python3 src/reproduce.py --version || rc=1
python3 src/reproduce.py --help >/dev/null || rc=1
rm -rf "$tmp"
echo "verify: $([ $rc -eq 0 ] && echo PASS || echo FAIL)"
exit $rc
