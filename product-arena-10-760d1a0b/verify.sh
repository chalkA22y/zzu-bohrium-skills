#!/usr/bin/env bash
# One-command acceptance check: self-test, demo run, package limits.
set -u
ROOT=$(cd "$(dirname "$0")" && pwd)
export PYTHONDONTWRITEBYTECODE=1
rc=0
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

printf '%-28s' "self-test"
out=$(python3 "$ROOT/src/reproduce.py" --self-test 2>&1); code=$?
printf ' %s (exit=%d)\n' "$(printf '%s\n' "$out" | tail -n 1)" "$code"
[ "$code" -eq 0 ] || rc=1

printf '%-28s' "demo run"
out=$(python3 "$ROOT/src/reproduce.py" --in "$ROOT/examples/demo_case/input/case.json" --out "$tmp/out" 2>&1); code=$?
summary=$(python3 - "$tmp/out/result.json" <<'PY'
import json, sys
try:
    r = json.load(open(sys.argv[1], encoding="utf-8"))
    g = r["reading_result"]["graph_stats"]
    print("%s nodes=%d edges=%d queries=%d" % (r["status"], g["node_count"], g["edge_count"], len(r["queries"])))
except Exception as exc:
    print("unreadable result: %s" % exc)
PY
)
printf ' %s (exit=%d)\n' "$summary" "$code"
[ "$code" -eq 0 ] || rc=1

printf '%-28s' "package limits"
python3 - "$ROOT" <<'PY'
import os, sys
root = sys.argv[1]
files = [os.path.join(dp, f) for dp, _, fs in os.walk(root) for f in fs]
sizes = [os.path.getsize(p) for p in files]
mx = max(sizes) if sizes else 0
total = sum(sizes)
bad = []
if len(files) > 50: bad.append("files=%d>50" % len(files))
if mx > 500 * 1024: bad.append("max=%d>500KB" % mx)
if total > 2 * 1024 * 1024: bad.append("total=%d>2MB" % total)
if not os.path.isfile(os.path.join(root, "SKILL.md")): bad.append("missing SKILL.md")
if any(os.path.basename(p) == "__pycache__" for p in files): bad.append("__pycache__")
if any(p.endswith(".pyc") for p in files): bad.append("*.pyc")
print("files=%d max=%dB total=%dB %s" % (len(files), mx, total, "FAIL:" + ",".join(bad) if bad else "OK"))
sys.exit(1 if bad else 0)
PY
[ "$?" -eq 0 ] || rc=1

exit "$rc"
