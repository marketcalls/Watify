#!/usr/bin/env bash
# usage: run_api_contract_eval.sh old|new OUT_JSON [BASE_COMMIT]
#   old = a git archive of BASE_COMMIT (default HEAD, the committed code), new = the working tree.
set -u
MODE="${1:-new}"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
PYV="${WATIFY_PY:-$REPO/backend/.venv/Scripts/python.exe}"; [ -x "$PYV" ] || PYV="$REPO/backend/.venv/bin/python"
tm() { command -v cygpath >/dev/null 2>&1 && cygpath -m "$1" || echo "$1"; }
SCR="$(tm "${TEMP:-/tmp}")/watify_apic_$MODE"; rm -rf "$SCR"; mkdir -p "$SCR/old"
OUT="${2:-$SCR/res.json}"
BASE="${3:-HEAD}"
if [ "$MODE" = old ]; then ( cd "$REPO" && git archive "$BASE" | tar -x -C "$SCR/old" ); CODE="$SCR/old"; else CODE="$REPO"; fi
WATIFY_SESSION_ENCRYPTION_KEY= "$PYV" -X utf8 "$HERE/api_contract_eval.py" "$CODE" "$SCR/run" "$OUT" "$PYV"
echo "results: $OUT"
