#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
OUT="${1:-$HERE/expected/result.example.json}"
TMP="${TMPDIR:-/tmp}/nanopub_example_work"
python3 "$ROOT/src/reproduce.py" \
  --input-dir "$HERE" \
  --case "$HERE/case.json" \
  --task "$HERE/task.md" \
  --out "$OUT" \
  --workdir "$TMP"
python3 "$ROOT/scripts/verify.py" --result "$OUT" --input-dir "$HERE" \
  --out "$TMP/verify.json"
