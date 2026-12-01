#!/usr/bin/env bash
# One-command acceptance check. Standard library only, no network.
# Usage: bash verify.sh
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="${PYTHON:-python3}"
rc=0

run() {
  name="$1"; shift
  out="$("$@" 2>&1)"
  code=$?
  last="$(printf '%s' "$out" | tail -n 1)"
  printf '%-22s %s\n' "$name" "$last"
  if [ "$code" -ne 0 ]; then
    printf '%s\n' "$out"
    rc=1
  fi
}

run "self-test" "$PY" "$HERE/src/reproduce.py" --self-test

tmp="$(mktemp -d 2>/dev/null || mktemp -d -t notes)"
trap 'rm -rf "$tmp"' EXIT

run "example-run" "$PY" "$HERE/src/reproduce.py" --in "$HERE/examples" --out "$tmp/out"
run "golden-check" "$PY" "$HERE/scripts/validate.py" \
  --result "$tmp/out/result.json" \
  --extraction "$tmp/out/extraction.json" \
  --expect "$HERE/examples/expected_result.example.json"

# Simulate the platform bundle: entry at top-level src/, code under outputs/.
mkdir -p "$tmp/bundle/src" "$tmp/bundle/outputs" "$tmp/bundle/results"
cp -r "$HERE/." "$tmp/bundle/outputs/"
cp -r "$HERE/." "$tmp/bundle/results/"
cp "$tmp/bundle/outputs/src/reproduce.py" "$tmp/bundle/src/reproduce.py"
run "bundle-self-test" env -u SKILL_SCRIPTS "$PY" "$tmp/bundle/src/reproduce.py" --self-test

exit $rc
