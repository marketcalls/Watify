#!/usr/bin/env bash
# usage: run_compliance_eval.sh old|new OUT_JSON      env: SCRATCH_DIR (default: $TEMP/watify_cmp)
#   old = the committed code (git archive of HEAD), new = the working tree.
# Runs in-process against a fake WhatsApp layer on temp databases; ports 18881 (alert receiver) and 18882. Nothing real is sent.
set -u
MODE="${1:-new}"; OUT="${2:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
SCR="${SCRATCH_DIR:-$(cygpath -m "${TEMP:-/tmp}")/watify_cmp}"
PY="$REPO/backend/.venv/Scripts/python.exe"; [ -x "$PY" ] || PY="$REPO/backend/.venv/bin/python"
if [ "$MODE" = old ]; then
  rm -rf "$SCR/old"; mkdir -p "$SCR/old"
  ( cd "$REPO" && git archive HEAD backend/app backend/pyproject.toml | tar -x -C "$SCR/old" )
  BACK="$SCR/old/backend"
else
  BACK="$REPO/backend"
fi
cd "$BACK" && WATIFY_SESSION_ENCRYPTION_KEY= "$PY" -X utf8 "$HERE/compliance_eval.py" ${OUT:+"$OUT"}
