#!/usr/bin/env bash
# Starts a throwaway backend (port 18990, empty temp database, no WhatsApp link) and a throwaway frontend (port
# 18991) and runs the Playwright specs in frontend/e2e against them. Never touches the live app on 3000/8000.
#   usage: bash evals/e2e/run_e2e.sh        env: E2E_CHANNEL=chrome (default) uses the installed Chrome
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"; SCR="$(cygpath -m "${TEMP:-/tmp}")/watify_e2e"; BP=18990; FP=18991
PY="$REPO/backend/.venv/Scripts/python.exe"
killp() { for P in $BP $FP; do for PID in $(netstat -ano | grep ":$P " | grep LISTENING | awk '{print $5}' | sort -u); do taskkill //PID $PID //F //T >/dev/null 2>&1; done; done; }
killp; sleep 1; rm -rf "$SCR"; mkdir -p "$SCR"
export WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_WA_AUTO_CONNECT=false WATIFY_APP_DB="$SCR/app.db" WATIFY_WHATSAPP_DB="$SCR/wa.db" WATIFY_LOG_FILE="$SCR/log.txt"
export WATIFY_CORS_ORIGIN="http://localhost:$FP" WATIFY_APP_SECRET=$(printf 'e%.0s' {1..64}) WATIFY_RATE_LIMIT_SEND="100000/minute" WATIFY_RATE_LIMIT_AUTH="1000/minute"
( cd "$REPO/backend" && nohup "$PY" -m uvicorn app.main:app --port $BP > "$SCR/backend.out" 2>&1 & )
( cd "$REPO/frontend" && NEXT_DIST_DIR=.next-e2e NEXT_PUBLIC_API_BASE="http://localhost:$BP" nohup npx next dev -p $FP > "$SCR/frontend.out" 2>&1 & )
for i in $(seq 1 90); do curl -s -m 3 "http://127.0.0.1:$BP/api/health" >/dev/null && curl -s -m 5 "http://localhost:$FP/login" -o /dev/null && break; sleep 1; done
cd "$REPO/frontend" && E2E_BASE_URL="http://localhost:$FP" E2E_CHANNEL="${E2E_CHANNEL:-chrome}" npx playwright test; RC=$?
killp
rm -rf "$REPO/frontend/.next-e2e"
exit $RC
