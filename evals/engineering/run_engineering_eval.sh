#!/usr/bin/env bash
# usage: run_engineering_eval.sh old|new OUT_JSON [BASE_COMMIT]
#   old = a git archive of BASE_COMMIT (default: the commit before the CORS fix), new = the working tree
#   The "old release" whose database is upgraded is OLD_RELEASE (default dcd57f4).
set -u
MODE="${1:-new}"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
PYV="${WATIFY_PY:-$REPO/backend/.venv/Scripts/python.exe}"; [ -x "$PYV" ] || PYV="$REPO/backend/.venv/bin/python"
tm() { command -v cygpath >/dev/null 2>&1 && cygpath -m "$1" || echo "$1"; }
SCR="$(tm "${TEMP:-/tmp}")/watify_eng_$MODE"; rm -rf "$SCR"; mkdir -p "$SCR/old"
OUT="${2:-$SCR/res.json}"
BASE="${3:-f1f8e7d}"
if [ "$MODE" = old ]; then ( cd "$REPO" && git archive "$BASE" | tar -x -C "$SCR/old" ); CODE="$SCR/old"; else CODE="$REPO"; fi
"$PYV" -X utf8 "$HERE/engineering_eval.py" "$CODE" "$SCR/run" "$OUT" "$PYV" "${OLD_RELEASE:-dcd57f4}"
echo "results: $OUT"
