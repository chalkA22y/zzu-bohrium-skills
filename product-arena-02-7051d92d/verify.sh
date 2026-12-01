#!/bin/sh
# One-command self-check for the academic-language-polish skill.
#
#   sh verify.sh            run the whole suite (4 positive cases + 2 negative
#                          controls + a generated blocked case + package spec)
#   sh verify.sh --quick    only check the package spec (files/bytes/links)
#
# Requirements: CPython >= 3.8 on PATH, standard library only, no network,
# no model calls, no API key. Deterministic: the same input gives the same
# result.json (the engine is rule-based; there is no sampling anywhere).
#
# Exit code 0 means every assertion passed. Nothing is written inside this
# package: the runs go to a fresh temporary directory whose path is printed.
set -eu

PY=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "verify.sh: no python3/python on PATH" >&2
  exit 2
fi

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$HERE"

OUT=$(mktemp -d "${TMPDIR:-/tmp}/alp-verify.XXXXXX")
echo "verify.sh: package = $HERE"
echo "verify.sh: interpreter = $($PY -c 'import sys;print(sys.executable)')"
echo "verify.sh: runs go to $OUT (this package is not modified)"

if [ "${1:-}" = "--quick" ]; then
  exec "$PY" scripts/spec_check.py --root "$HERE"
fi

# src/reproduce.py locates scripts/run_examples.py in any of the three layouts
# this package may be run in (dev tree / plain package / ARM bundle under
# outputs/), so this is the entry point a reviewer should use.
exec "$PY" src/reproduce.py --check --outdir "$OUT"
