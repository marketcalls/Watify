#!/usr/bin/env bash
# Runs agent_api_eval.py against a throwaway backend (own database, port 18830).
# usage: run_agent_api_eval.sh [OUT_JSON]   env: SCRATCH_DIR (default: $TEMP/watify_ak)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
BACKEND="$HERE/../../backend"
SCR="${SCRATCH_DIR:-$(cygpath -m "${TEMP:-/tmp}" 2>/dev/null || echo /tmp)/watify_ak}"; mkdir -p "$SCR"
OUT="${1:-$SCR/ak_res.json}"; PY="${WATIFY_PY:-$BACKEND/.venv/Scripts/python.exe}"; [ -x "$PY" ] || PY="$BACKEND/.venv/bin/python"
rm -f "$SCR"/ak.db* "$SCR"/ak_wa.db* 
SECRET=$($PY -c "import secrets;print(secrets.token_hex(32))"); ENVKEY="old-retired-env-key-1234567890"
( cd "$BACKEND" && env WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_APP_DB="$SCR/ak.db" WATIFY_WHATSAPP_DB="$SCR/ak_wa.db" WATIFY_LOG_FILE="$SCR/ak.log" \
    WATIFY_CORS_ORIGIN=http://localhost:3000 WATIFY_APP_SECRET="$SECRET" WATIFY_API_KEY="$ENVKEY" \
    WATIFY_RATE_LIMIT_SEND="100000/minute" WATIFY_GROUP_MAX_CONTACTS=20 WATIFY_WA_AUTO_CONNECT=false \
    nohup "$PY" -m uvicorn app.main:app --port 18830 > "$SCR/ak_uv.out" 2>&1 & echo $! > "$SCR/ak.pid" )
for i in $(seq 1 30); do curl -s -m 2 http://127.0.0.1:18830/api/health >/dev/null && break; sleep 1; done
"$PY" -X utf8 -I "$HERE/agent_api_eval.py" 18830 "$SCR/ak.db" "$OUT" "$ENVKEY"
for PID in $(netstat -ano | grep ":18830 " | grep LISTENING | awk '{print $5}' | sort -u); do taskkill //PID $PID //F //T >/dev/null 2>&1; done
