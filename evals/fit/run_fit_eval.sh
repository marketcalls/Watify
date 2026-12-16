#!/usr/bin/env bash
# usage: run_fit_eval.sh LABEL [OUT_JSON]     env: SCRATCH_DIR (default $TEMP/watify_fit), BACKEND_DIR (default backend/)
# Starts a throwaway backend on port 18790 (temp database, no WhatsApp link) and runs the 2026-12-11 "fit" checks.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
LABEL="${1:-now}"; SCR="${SCRATCH_DIR:-$(cygpath -m "${TEMP:-/tmp}")/watify_fit}"; PORT=18790
BACK="${BACKEND_DIR:-$REPO/backend}"; PY="$BACK/.venv/Scripts/python.exe"; [ -x "$PY" ] || PY="$REPO/backend/.venv/Scripts/python.exe"
OUT="${2:-$SCR/fit_${LABEL}.json}"
mkdir -p "$SCR"
killp() { for PID in $(netstat -ano | grep ":$PORT " | grep LISTENING | awk '{print $5}' | sort -u); do taskkill //PID $PID //F //T >/dev/null 2>&1; done; }
killp; sleep 2; rm -f "$SCR"/fit.db* "$SCR"/fit_wa.db* "$SCR"/fit.log
export WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_WA_AUTO_CONNECT=false WATIFY_APP_DB="$SCR/fit.db" WATIFY_WHATSAPP_DB="$SCR/fit_wa.db" WATIFY_LOG_FILE="$SCR/fit.log" WATIFY_CORS_ORIGIN=http://localhost:3000
export WATIFY_APP_SECRET=$(printf 'b%.0s' {1..64}) WATIFY_RATE_LIMIT_SEND="100000/minute"
( cd "$BACK" && nohup "$PY" -m uvicorn app.main:app --port $PORT > "$SCR/fit_uvicorn.out" 2>&1 & )
for i in $(seq 1 40); do curl -s -m 3 http://127.0.0.1:$PORT/api/health >/dev/null && break; sleep 1; done
"$PY" -X utf8 -I "$HERE/fit_eval.py" $PORT "$SCR/fit.db" "$OUT" 2>&1 | cut -c1-330
killp
echo "results: $OUT"
