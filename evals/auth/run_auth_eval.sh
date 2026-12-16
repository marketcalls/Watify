#!/bin/bash
# usage: run_auth_eval.sh <label>   (runs from anywhere; uses the Watify checkout as-is)
LABEL="$1"
SCR="${SCRATCH_DIR:-./scratch}"   # set SCRATCH_DIR to a folder holding these scripts (throwaway DBs and logs go there)
ROOT="C:/Openalgo_v2/Watify"
cd /c/Openalgo_v2/Watify/backend
PY=.venv/Scripts/python.exe
for p in 18770 18771 18772; do PID=$(netstat -ano | grep ":$p" | grep LISTENING | awk '{print $5}' | head -1); [ -n "$PID" ] && taskkill //PID $PID //F //T >/dev/null 2>&1; done
sleep 2
rm -f "$SCR"/auth_A.db "$SCR"/auth_B.db "$SCR"/auth_C.db "$SCR"/auth_*_wa.db "$SCR"/auth_A.log "$SCR"/auth_B.log "$SCR"/auth_C.log
SECRET=$(printf 'b%.0s' {1..64}); KEY=$(printf 'c%.0s' {1..64})
start() { # port name secret key
  env WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_APP_DB="$SCR/auth_$2.db" WATIFY_WHATSAPP_DB="$SCR/auth_$2_wa.db" WATIFY_LOG_FILE="$SCR/auth_$2.log" \
      WATIFY_CORS_ORIGIN=http://localhost:3000 WATIFY_APP_SECRET="$3" WATIFY_API_KEY="$4" \
      nohup $PY -m uvicorn app.main:app --port $1 > "$SCR/auth_$2_uvicorn.out" 2>&1 &
}
start 18770 A "$SECRET" "$KEY"
start 18771 B "$SECRET" ""
start 18772 C "" "$KEY"
sleep 9
for p in 18770 18771 18772; do echo "up $p: $(curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:$p/api/health)"; done
$PY -X utf8 -I "$SCR/auth_eval.py" "$LABEL" 18770 18771 18772 "$SCR/auth_A.log" "$SCR/auth_$LABEL.json" "$ROOT" 2>&1 | cut -c1-260
for p in 18770 18771 18772; do PID=$(netstat -ano | grep ":$p" | grep LISTENING | awk '{print $5}' | head -1); [ -n "$PID" ] && taskkill //PID $PID //F //T >/dev/null 2>&1; done
echo "instances stopped"
