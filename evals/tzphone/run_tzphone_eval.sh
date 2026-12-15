#!/bin/bash
# usage: run_tzphone_eval.sh <label>   (BACKEND_DIR optional: another copy of the code; SCRATCH_DIR optional)
LABEL="$1"; SCR="${SCRATCH_DIR:-./scratch}"; PA=18800; PB=18801
PY=/c/Openalgo_v2/Watify/backend/.venv/Scripts/python.exe; cd "${BACKEND_DIR:-/c/Openalgo_v2/Watify/backend}"
killp() { for p in $PA $PB; do PID=$(netstat -ano | grep ":$p " | grep LISTENING | awk '{print $5}' | head -1); [ -n "$PID" ] && taskkill //PID $PID //F //T >/dev/null 2>&1; done; }
killp; sleep 2; rm -f "$SCR"/tzA.db* "$SCR"/tzB.db* "$SCR"/tz*_wa.db* "$SCR"/tz*.log
SECRET=$(printf 'b%.0s' {1..64}); KEY=$(printf 'c%.0s' {1..64})
start() { # port name extra-env
  env WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_APP_DB="$SCR/tz$2.db" WATIFY_WHATSAPP_DB="$SCR/tz$2_wa.db" WATIFY_LOG_FILE="$SCR/tz$2.log" WATIFY_CORS_ORIGIN=http://localhost:3000 \
      WATIFY_APP_SECRET="$SECRET" WATIFY_API_KEY="$KEY" WATIFY_RATE_LIMIT_SEND="100000/minute" $3 \
      nohup $PY -m uvicorn app.main:app --port $1 > "$SCR/tz$2_uvicorn.out" 2>&1 &
}
start $PA A ""; start $PB B "WATIFY_DEFAULT_COUNTRY_CODE=91"
for p in $PA $PB; do until curl -s -m 3 http://127.0.0.1:$p/api/health >/dev/null; do sleep 1; done; done
$PY -X utf8 -I "$SCR/tzphone_eval.py" $PA "$SCR/tzA.db" $PB "$SCR/tzphone_${LABEL}.json" 2>&1 | cut -c1-300
killp; echo "instances stopped"
