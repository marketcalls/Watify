#!/usr/bin/env bash
# usage: run_robustness_eval.sh old|new OUT_JSON   (old = git HEAD, new = working tree)
set -u
MODE="${1:-new}"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../.." && pwd)"
PYV="${WATIFY_PY:-$REPO/backend/.venv/Scripts/python.exe}"; [ -x "$PYV" ] || PYV="$REPO/backend/.venv/bin/python"
SCR="$(cygpath -m "${TEMP:-/tmp}")/watify_rob_$MODE"; rm -rf "$SCR"; mkdir -p "$SCR/code"
OUT="${2:-$SCR/res.json}"
if [ "$MODE" = old ]; then ( cd "$REPO" && git archive HEAD backend install | tar -x -C "$SCR/code" ); CODE="$SCR/code"; else CODE="$REPO"; fi
"$PYV" -X utf8 -I "$HERE/robustness_eval.py" "$CODE" "$SCR/run" "$OUT" "$PYV"
for p in 18961 18962 18963 18964 18965 18966 18967 18968 18969; do for PID in $(netstat -ano | grep ":$p " | grep LISTENING | awk '{print $5}' | sort -u); do taskkill //PID $PID //F //T >/dev/null 2>&1; done; done
echo "results: $OUT"
