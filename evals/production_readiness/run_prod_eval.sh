#!/bin/bash
# usage: run_prod_eval.sh <label>
LABEL="$1"
SCR="${SCRATCH_DIR:-./scratch}"   # set SCRATCH_DIR to a folder holding these scripts (throwaway DBs and logs go there)
ROOT="C:/Openalgo_v2/Watify"; PORT=18780
PY=/c/Openalgo_v2/Watify/backend/.venv/Scripts/python.exe; cd "${BACKEND_DIR:-/c/Openalgo_v2/Watify/backend}"
killp() { PID=$(netstat -ano | grep ":$PORT" | grep LISTENING | awk '{print $5}' | head -1); [ -n "$PID" ] && taskkill //PID $PID //F //T >/dev/null 2>&1; }
killp; sleep 2
rm -f "$SCR"/prod.db* "$SCR"/prod_wa.db* "$SCR"/prod.log "$SCR"/prod_state.json
export WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_APP_DB="$SCR/prod.db" WATIFY_WHATSAPP_DB="$SCR/prod_wa.db" WATIFY_LOG_FILE="$SCR/prod.log" WATIFY_CORS_ORIGIN=http://localhost:3000
export WATIFY_APP_SECRET=$(printf 'b%.0s' {1..64}) WATIFY_API_KEY=$(printf 'c%.0s' {1..64})
start() { nohup $PY -m uvicorn app.main:app --port $PORT > "$SCR/prod_uvicorn.out" 2>&1 & }
up() { until curl -s -m 3 http://127.0.0.1:$PORT/api/health >/dev/null; do sleep 1; done; }
start; up
$PY -X utf8 -I "$SCR/prod_eval.py" phase1 $PORT "$SCR/prod.log" "$SCR/prod_${LABEL}_p1.json" "$ROOT" "$SCR/prod_state.json" 2>&1 | cut -c1-300
killp; sleep 2          # taskkill /F = unclean stop (no graceful shutdown)
start; up
$PY -X utf8 -I "$SCR/prod_eval.py" phase2 $PORT "$SCR/prod.log" "$SCR/prod_${LABEL}_p2.json" "$ROOT" "$SCR/prod_state.json" 2>&1 | cut -c1-300
killp; echo "instance stopped"
