#!/usr/bin/env bash
# usage: run_status_resend_eval.sh old|new OUT_JSON   (old = git HEAD backend/app, new = working tree)
set -u
MODE="${1:-new}"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
PYV="${WATIFY_PY:-$REPO/backend/.venv/Scripts/python.exe}"; [ -x "$PYV" ] || PYV="$REPO/backend/.venv/bin/python"
SCR="$(cygpath -m "${TEMP:-/tmp}")/watify_sr_$MODE"; rm -rf "$SCR"; mkdir -p "$SCR/old"
OUT="${2:-$SCR/res.json}"; rm -f "$OUT"
if [ "$MODE" = old ]; then ( cd "$REPO" && git archive HEAD backend/app | tar -x -C "$SCR/old" ); BACK="$SCR/old/backend"; else BACK="$REPO/backend"; fi
SECRET=$($PYV -c "import secrets;print(secrets.token_hex(32))")
LOG="$SCR/sent.jsonl"; HEAL="$SCR/heal"; DB="$SCR/h.db"
start() {
  ( env WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_APP_DB="$DB" WATIFY_WHATSAPP_DB="$SCR/w.db" WATIFY_LOG_FILE="$SCR/l.txt" WATIFY_APP_SECRET="$SECRET" WATIFY_WA_AUTO_CONNECT=false \
      WATIFY_RATE_LIMIT_SEND="100000/minute" WATIFY_KEY_MIN_DELAY_S=1 WATIFY_DAILY_CAP_PER_KEY=3 WATIFY_DAILY_CAP_GLOBAL=1000 \
      nohup "$PYV" "$HERE/../_shared/status_resend_server.py" "$BACK" 18899 "$LOG" "$HEAL" > "$SCR/uv.out" 2>&1 & )
  for i in $(seq 1 40); do curl -s -m 2 http://127.0.0.1:18899/api/health >/dev/null && break; sleep 1; done
}
stop() { for PID in $(netstat -ano | grep ":18899 " | grep LISTENING | awk '{print $5}' | sort -u); do taskkill //PID $PID //F //T >/dev/null 2>&1; done; sleep 1; }
start
"$PYV" -X utf8 -I "$HERE/status_resend_eval.py" main 18899 "$DB" "$LOG" "$HEAL" "$SCR/state.json" "$OUT"
stop; start
WATIFY_BACK="$BACK" "$PYV" -X utf8 "$HERE/status_resend_eval.py" after 18899 "$DB" "$LOG" "$HEAL" "$SCR/state.json" "$OUT"
stop
echo "results: $OUT"
