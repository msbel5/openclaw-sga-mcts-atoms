#!/usr/bin/env bash
# Smoke test 3: RETRIEVE — after seed, query for "small typo fix in README"
# should return at least one match (cosine > 0.4).

set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
OUT="$HERE/output/retrieve.txt"

QUERY="small typo fix in README"

{
  echo "=== smoke_retrieve.sh ==="
  echo "ts: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "query: $QUERY"
  echo "--- run retriever ---"
  "$ROOT/.venv/bin/python" "$ROOT/atom_retriever.py" "$QUERY" 2>&1
  rc=$?
  echo "--- exit code: $rc ---"

  if [ "$rc" -eq 0 ]; then
    echo "PASS: at least one match above similarity floor"
  else
    echo "FAIL: expected exit 0, got $rc — retrieval found nothing"
  fi
} | tee "$OUT"
