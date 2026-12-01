#!/usr/bin/env bash
# One-command acceptance check for the nanopub-reading skill package.
# Works from the package root; no network, standard library only.
set -u
export PYTHONDONTWRITEBYTECODE=1
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE" || exit 2
rc=0

line() { printf '%-22s' "$1"; }

line "self-test"
if out=$(python3 src/reproduce.py --self-test 2>&1); then
  printf '%s\n' "$(printf '%s' "$out" | head -n 1)"
else
  printf 'FAILED\n%s\n' "$out"; rc=1
fi

json_check() {
  name="$1"; shift
  line "$name"
  if out=$("$@" 2>&1); then
    if verdict=$(printf '%s' "$out" | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d.get("verdict", d.get("all_ok")))' 2>/dev/null); then
      printf '%s\n' "$verdict"
    else
      printf 'unparsed output\n'; rc=1
    fi
  else
    printf 'FAILED\n%s\n' "$out"; rc=1
  fi
}

json_check "verify (example)" python3 scripts/verify.py --result examples/expected/result.example.json --input-dir examples
json_check "schema (example)" python3 scripts/schema_check.py --result examples/expected/result.example.json
json_check "selftest" python3 scripts/selftest.py
json_check "robustness" python3 scripts/robustness_test.py

exit $rc
