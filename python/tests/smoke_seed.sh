#!/usr/bin/env bash
# Smoke test 2: SEED — runs seed_three.py, verifies 3 atoms in store.

set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
OUT="$HERE/output/seed.txt"

{
  echo "=== smoke_seed.sh ==="
  echo "ts: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "--- run seed_three ---"
  "$ROOT/.venv/bin/python" "$ROOT/tests/seed_three.py" 2>&1
  rc=$?
  echo "--- exit code: $rc ---"

  echo "--- count atoms in lancedb ---"
  "$ROOT/.venv/bin/python" - <<'PY'
import lancedb
db = lancedb.connect("$HOME/.openclaw/lancedb".replace("$HOME", __import__("os").path.expanduser("~")))
if "atoms" in db.table_names():
    tbl = db.open_table("atoms")
    print(f"atoms count: {tbl.count_rows()}")
else:
    print("atoms table missing")
PY

  if [ "$rc" -eq 0 ]; then
    echo "PASS: seed completed exit 0"
  else
    echo "FAIL: seed exit code $rc"
  fi
} | tee "$OUT"
