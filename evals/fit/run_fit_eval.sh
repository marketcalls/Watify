#!/bin/bash
# usage: run_fit_eval.sh <label>    (BACKEND_DIR optional: run against another copy of the code)
# set SCRATCH_DIR to a folder holding these scripts (throwaway DBs and logs go there)
LABEL="$1"; SCR="${SCRATCH_DIR:-./scratch}"; PORT=18790
PY=/c/Openalgo_v2/Watify/backend/.venv/Scripts/python.exe; cd "${BACKEND_DIR:-/c/Openalgo_v2/Watify/backend}"
killp() { PID=$(netstat -ano | grep ":$PORT" | grep LISTENING | awk '{print $5}' | head -1); [ -n "$PID" ] && taskkill //PID $PID //F //T >/dev/null 2>&1; }
killp; sleep 2; rm -f "$SCR"/fit.db* "$SCR"/fit_wa.db* "$SCR"/fit.log
export WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_APP_DB="$SCR/fit.db" WATIFY_WHATSAPP_DB="$SCR/fit_wa.db" WATIFY_LOG_FILE="$SCR/fit.log" WATIFY_CORS_ORIGIN=http://localhost:3000
export WATIFY_APP_SECRET=$(printf 'b%.0s' {1..64}) WATIFY_API_KEY=$(printf 'c%.0s' {1..64}) WATIFY_RATE_LIMIT_SEND="100000/minute"
nohup $PY -m uvicorn app.main:app --port $PORT > "$SCR/fit_uvicorn.out" 2>&1 &
until curl -s -m 3 http://127.0.0.1:$PORT/api/health >/dev/null; do sleep 1; done
$PY -X utf8 -I "$SCR/fit_eval.py" $PORT "$SCR/fit.db" "$SCR/fit_${LABEL}.json" 2>&1 | cut -c1-330
killp; echo "instance stopped"
