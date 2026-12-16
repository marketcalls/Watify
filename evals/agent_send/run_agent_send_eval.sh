#!/usr/bin/env bash
# Runs agent_send_eval.py against a throwaway backend (own database, port 18831).
# usage: run_agent_api_eval.sh [OUT_JSON]   env: SCRATCH_DIR (default: $TEMP/watify_sd)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
BACKEND="$HERE/../../backend"
SCR="${SCRATCH_DIR:-$(cygpath -m "${TEMP:-/tmp}" 2>/dev/null || echo /tmp)/watify_sd}"; mkdir -p "$SCR"
OUT="${1:-$SCR/sd_res.json}"; PY="${WATIFY_PY:-$BACKEND/.venv/Scripts/python.exe}"; [ -x "$PY" ] || PY="$BACKEND/.venv/bin/python"
rm -f "$SCR"/sd.db* "$SCR"/sd_wa.db* 
SECRET=$($PY -c "import secrets;print(secrets.token_hex(32))"); UNUSEDKEY="old-retired-env-key-1234567890"
( cd "$BACKEND" && env WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_APP_DB="$SCR/sd.db" WATIFY_WHATSAPP_DB="$SCR/sd_wa.db" WATIFY_LOG_FILE="$SCR/sd.log" \
    WATIFY_CORS_ORIGIN=http://localhost:3000 WATIFY_APP_SECRET="$SECRET" \
    WATIFY_RATE_LIMIT_SEND="100000/minute" WATIFY_GROUP_MAX_CONTACTS=20 WATIFY_DAILY_CAP_GLOBAL=150 WATIFY_WA_AUTO_CONNECT=false \
    nohup "$PY" -m uvicorn app.main:app --port 18831 > "$SCR/sd_uv.out" 2>&1 & echo $! > "$SCR/sd.pid" )
for i in $(seq 1 30); do curl -s -m 2 http://127.0.0.1:18831/api/health >/dev/null && break; sleep 1; done
"$PY" -X utf8 -I "$HERE/agent_send_eval.py" 18831 "$SCR/sd.db" "$OUT"
for PID in $(netstat -ano | grep ":18831 " | grep LISTENING | awk '{print $5}' | sort -u); do taskkill //PID $PID //F //T >/dev/null 2>&1; done
