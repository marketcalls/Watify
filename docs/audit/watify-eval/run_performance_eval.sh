#!/usr/bin/env bash
# usage: run_performance_eval.sh old|new OUT_JSON   (old = git HEAD, new = working tree)
set -u
MODE="${1:-new}"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../.." && pwd)"
PYV="${WATIFY_PY:-$REPO/backend/.venv/Scripts/python.exe}"; [ -x "$PYV" ] || PYV="$REPO/backend/.venv/bin/python"
SCR="$(cygpath -m "${TEMP:-/tmp}")/watify_perf_$MODE"; rm -rf "$SCR"; mkdir -p "$SCR/code" "$SCR/fe"
OUT="${2:-$SCR/res.json}"
if [ "$MODE" = old ]; then ( cd "$REPO" && git archive HEAD backend install frontend | tar -x -C "$SCR/code" ); CODE="$SCR/code"; else CODE="$REPO"; fi
# build a copy of the frontend to measure what the browser downloads
( cd "$CODE" && tar -c --exclude=node_modules --exclude=.next frontend ) | tar -x -C "$SCR/fe"
( cd "$SCR/fe/frontend" && npm ci --no-audit --no-fund --silent >/dev/null 2>&1 && npx next build >/dev/null 2>&1 )
"$PYV" -X utf8 -I "$HERE/performance_eval.py" "$CODE" "$SCR/run" "$OUT" "$PYV" "$SCR/fe/frontend"
for p in 18971 18972; do for PID in $(netstat -ano | grep ":$p " | grep LISTENING | awk '{print $5}' | sort -u); do taskkill //PID $PID //F //T >/dev/null 2>&1; done; done
echo "results: $OUT"
