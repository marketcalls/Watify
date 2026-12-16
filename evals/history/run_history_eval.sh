#!/usr/bin/env bash
# Seeds a legacy database with the committed (old) code, then checks the code under test on it.
# usage: run_history_eval.sh old|new [OUT_JSON]      old = code at git HEAD (baseline), new = working tree
set -u
MODE="${1:-new}"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$HERE/../.."
PYV="${WATIFY_PY:-$REPO/backend/.venv/Scripts/python.exe}"; [ -x "$PYV" ] || PYV="$REPO/backend/.venv/bin/python"
SCR="$(cygpath -m "${TEMP:-/tmp}" 2>/dev/null || echo /tmp)/watify_hist_$MODE"; rm -rf "$SCR"; mkdir -p "$SCR/old"
OUT="${2:-$SCR/res.json}"
( cd "$REPO" && git archive HEAD backend/app | tar -x -C "$SCR/old" )
SECRET=$($PYV -c "import secrets;print(secrets.token_hex(32))")
start() {  # dir
  ( cd "$1" && env WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_APP_DB="$SCR/h.db" WATIFY_WHATSAPP_DB="$SCR/w.db" WATIFY_LOG_FILE="$SCR/l.txt" WATIFY_APP_SECRET="$SECRET" \
      WATIFY_WA_AUTO_CONNECT=false WATIFY_RATE_LIMIT_SEND="100000/minute" \
      nohup "$PYV" -m uvicorn app.main:app --port 18890 > "$SCR/uv.out" 2>&1 & )
  for i in $(seq 1 30); do curl -s -m 2 http://127.0.0.1:18890/api/health >/dev/null && break; sleep 1; done
}
stop() { for PID in $(netstat -ano | grep ":18890 " | grep LISTENING | awk '{print $5}' | sort -u); do taskkill //PID $PID //F //T >/dev/null 2>&1; done; sleep 1; }
start "$SCR/old/backend"
"$PYV" -X utf8 -I "$HERE/history_retention_eval.py" seed 18890 "$SCR/h.db" "$OUT.seed"
stop
if [ "$MODE" = old ]; then start "$SCR/old/backend"; else start "$REPO/backend"; fi
"$PYV" -X utf8 -I "$HERE/history_retention_eval.py" check 18890 "$SCR/h.db" "$OUT"
stop
echo "results: $OUT"
