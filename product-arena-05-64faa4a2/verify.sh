#!/usr/bin/env bash
# One-command acceptance check for the weekly-skill package.
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
export PYTHONDONTWRITEBYTECODE=1
rc=0

line() { printf '%-30s %s\n' "$1" "$2"; }

out=$(python3 "$ROOT/src/reproduce.py" --self-test 2>&1); c=$?
line "self-test" "$(printf '%s' "$out" | tail -n 1)"
if [ "$c" -ne 0 ]; then printf '%s\n' "$out"; rc=1; fi

rm -rf /tmp/wk_verify_example
if python3 "$ROOT/src/reproduce.py" --case "$ROOT/examples/case.json" \
     --task "$ROOT/examples/task.md" --out /tmp/wk_verify_example \
     > /tmp/wk_verify_example.log 2>&1; then
  summary=$(python3 - <<'PY'
import json
d = json.load(open('/tmp/wk_verify_example/result.json'))
print(f"status={d['status']} params={len(d['parameter_table'])} "
      f"facts={len(d['source_map'])} gaps={len(d['gaps'])}")
PY
)
  line "example run" "$summary"
else
  line "example run" "FAILED"; rc=1
fi

rm -rf /tmp/wk_verify_evidence
if out=$(EVID_DIR=/tmp/wk_verify_evidence python3 "$ROOT/scripts/edge_case_tests.py" 2>&1); then
  line "edge cases" "$(printf '%s' "$out" | tail -n 1)"
else
  line "edge cases" "FAILED"; printf '%s\n' "$out"; rc=1
fi

for fmt in docx latex; do
  rm -rf "/tmp/wk_verify_$fmt"
  if python3 "$ROOT/src/reproduce.py" --case "$ROOT/examples/case.json" \
       --task "$ROOT/examples/task.md" --format "$fmt" --out "/tmp/wk_verify_$fmt" \
       > /dev/null 2>&1; then
    summary=$(FMT="$fmt" python3 - <<'PY'
import json, os, pathlib, zipfile
fmt = os.environ["FMT"]
out = pathlib.Path("/tmp/wk_verify_" + fmt)
d = json.load(open(out / "result.json"))
if fmt == "docx":
    p = out / "manuscript.docx"
    print(f"target={d['target_artifact']['format']} parts={len(zipfile.ZipFile(p).namelist())}")
else:
    t = (out / "manuscript.tex").read_text(encoding="utf-8")
    print(f"target={d['target_artifact']['format']} tabular={'tabular' in t} balanced={t.count('{') == t.count('}')}")
PY
)
    line "$fmt output" "$summary"
  else
    line "$fmt output" "FAILED"; rc=1
  fi
done

printf '%-30s ' "package spec"
python3 - "$ROOT" <<'PY'
import os, sys
root = sys.argv[1]
files = []
for dp, dn, fn in os.walk(root):
    dn[:] = [d for d in dn if d != "__pycache__"]
    for f in fn:
        if f.endswith(".pyc"):
            continue
        files.append(os.path.join(dp, f))
total = sum(os.path.getsize(p) for p in files)
largest = max((os.path.getsize(p) for p in files), default=0)
ok = (len(files) <= 50 and largest <= 500 * 1024 and total <= 2 * 1024 * 1024
      and os.path.isfile(os.path.join(root, "SKILL.md"))
      and not os.path.islink(os.path.join(root, "SKILL.md")))
print(f"files={len(files)} largest={largest} total={total} " + ("OK" if ok else "FAIL"))
sys.exit(0 if ok else 1)
PY
if [ "$?" -ne 0 ]; then rc=1; fi

exit "$rc"
