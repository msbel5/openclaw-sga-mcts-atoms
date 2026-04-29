#!/usr/bin/env bash
# Smoke test 1: COLD START — no atoms in store, retriever should exit 1.
#
# Pre-condition: lancedb store is either missing or has 0 atoms.
# We forcibly remove any existing atoms table to guarantee cold state.

set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
OUT="$HERE/output/cold.txt"
LANCEDB="$HOME/.openclaw/lancedb"

# Ensure cold: nuke the atoms.lance dir if it exists
rm -rf "$LANCEDB/atoms.lance" 2>/dev/null

{
  echo "=== smoke_cold.sh ==="
  echo "ts: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "removing $LANCEDB/atoms.lance to ensure cold start"
  ls -la "$LANCEDB" 2>/dev/null | head -5 || echo "(lancedb dir empty/missing)"
  echo "--- run retriever ---"
  "$ROOT/.venv/bin/python" "$ROOT/atom_retriever.py" "build a todo app" 2>&1
  rc=$?
  echo "--- exit code: $rc ---"
  if [ "$rc" -eq 1 ]; then
    echo "PASS: cold-start returned exit 1 as expected"
  else
    echo "FAIL: expected exit 1, got $rc"
  fi
} | tee "$OUT"
