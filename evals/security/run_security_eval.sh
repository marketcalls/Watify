#!/usr/bin/env bash
# usage: run_security_eval.sh old|new OUT_JSON   (old = git HEAD backend/app, new = working tree)
set -u
MODE="${1:-new}"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
PYV="${WATIFY_PY:-$REPO/backend/.venv/Scripts/python.exe}"; [ -x "$PYV" ] || PYV="$REPO/backend/.venv/bin/python"
SCR="$(cygpath -m "${TEMP:-/tmp}")/watify_sec_$MODE"; rm -rf "$SCR"; mkdir -p "$SCR/old"
OUT="${2:-$SCR/res.json}"
if [ "$MODE" = old ]; then ( cd "$REPO" && git archive HEAD backend/app | tar -x -C "$SCR/old" ); BACK="$SCR/old/backend"; else BACK="$REPO/backend"; fi
SECRET=$($PYV -c "import secrets;print(secrets.token_hex(32))")
start() { # port secret db-tag
  ( env WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_APP_DB="$SCR/$3.db" WATIFY_WHATSAPP_DB="$SCR/w$3.db" WATIFY_LOG_FILE="$SCR/l$3.txt" WATIFY_APP_SECRET="$2" WATIFY_WA_AUTO_CONNECT=false \
      WATIFY_RATE_LIMIT_SEND="100000/minute" WATIFY_KEY_MIN_DELAY_S=1 EVAL_LOG_LEVEL=info \
      nohup "$PYV" "$HERE/../_shared/status_resend_server.py" "$BACK" $1 "$SCR/sent.jsonl" "$SCR/heal" > "$SCR/uv$3.out" 2>&1 & )
  for i in $(seq 1 40); do curl -s -m 2 http://127.0.0.1:$1/api/health >/dev/null && break; sleep 1; done
}
start 18901 "$SECRET" a; start 18902 "" e; start 18903 "short" w
"$PYV" -X utf8 -I "$HERE/security_eval.py" 18901 18902 18903 "$SCR/a.db" "$SCR/la.txt" "$SCR/uva.out" "$SECRET" "$OUT"
for p in 18901 18902 18903; do for PID in $(netstat -ano | grep ":$p " | grep LISTENING | awk '{print $5}' | sort -u); do taskkill //PID $PID //F //T >/dev/null 2>&1; done; done
echo "results: $OUT"
