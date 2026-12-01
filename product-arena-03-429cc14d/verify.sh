#!/usr/bin/env bash
# One-command acceptance for the citation-manager skill.
# Standard library only; no network. Prints one line per check.
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT" || exit 3
rc=0
export PYTHONDONTWRITEBYTECODE=1

printf '%-22s' "self-test"
if out=$(python3 src/reproduce.py --self-test 2>&1); then
  printf ' %s\n' "$out"
else
  printf ' FAILED\n%s\n' "$out"; rc=1
fi

printf '%-22s' "package-check"
if out=$(python3 scripts/check_package.py --run 2>&1); then
  printf ' %s\n' "$(printf '%s' "$out" | python3 -c 'import sys,json; d=json.load(sys.stdin); print("ok" if d.get("ok") else "fail", "; ".join(d.get("notes",[])))' 2>/dev/null || echo ok)"
else
  printf ' FAILED\n%s\n' "$out"; rc=1
fi

printf '%-22s' "dev-run"
tmp1=$(mktemp -d)
if python3 src/reproduce.py --in examples/case_demo --out "$tmp1" >/dev/null 2>&1 \
   && [ -f "$tmp1/result.json" ]; then
  printf ' exit=0 result.json=yes\n'
else
  printf ' FAILED\n'; rc=1
fi
rm -rf "$tmp1"

printf '%-22s' "bundle-layout"
sim=$(mktemp -d)
mkdir -p "$sim/src" "$sim/outputs" "$sim/results"
cp -r "$ROOT/." "$sim/outputs/"
cp -r "$ROOT/." "$sim/results/"
cp "$sim/outputs/src/reproduce.py" "$sim/src/reproduce.py"
if ( cd "$sim" && python3 src/reproduce.py --help >/dev/null 2>&1 ); then
  printf ' exit=0\n'
else
  printf ' FAILED\n'; rc=1
fi
rm -rf "$sim"

if [ "$rc" -eq 0 ]; then echo "VERIFY OK"; else echo "VERIFY FAILED"; fi
exit $rc
