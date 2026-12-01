#!/usr/bin/env bash
# One-command acceptance check for the LaTeX Doctor skill.
# Uses only python3; no network, no hardcoded machine paths.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE" || exit 2
rc=0

echo -n "self-test: "
if python3 src/reproduce.py --self-test; then :; else rc=1; fi

tmp="$(mktemp -d 2>/dev/null || echo /tmp/latex-doctor-verify-$$)"
mkdir -p "$tmp"
for c in example_compile example_template example_provenance; do
  if python3 src/reproduce.py --case "examples/$c/input" \
        --output "$tmp/$c/out" --work "$tmp/$c/work" --quiet >/dev/null 2>&1; then
    st="$(python3 - "$tmp/$c/out/result.json" <<'PY' 2>/dev/null
import json, sys
try:
    print(json.load(open(sys.argv[1])).get("status"))
except Exception:
    print("no-result")
PY
)"
    echo "$c: exit=0 status=$st"
    if [ "$st" = "no-result" ] || [ -z "$st" ]; then rc=1; fi
  else
    echo "$c: FAILED"
    rc=1
  fi
done

# entry-layout sanity: --help must work from the package root as well
echo -n "entry --help: "
if python3 src/reproduce.py --help >/dev/null 2>&1; then echo "exit=0"; else echo "FAILED"; rc=1; fi

rm -rf "$tmp"
echo "verify: $([ $rc -eq 0 ] && echo PASS || echo FAIL)"
exit $rc
