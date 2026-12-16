#!/usr/bin/env bash
# usage: run_hardening_eval.sh old|new OUT_JSON
#   old = code at git HEAD (baseline); new = the working tree.
# Builds the code under test in a scratch dir with its own pip/npm packages from its own lock files,
# starts throwaway servers (18895, 18896, 3100) on 127.0.0.1 and runs hardening_eval.py. Never touches 3000/8000.
set -u
MODE="${1:-new}"
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
UV="/c/Program Files/uv/uv"
SCR="$(cygpath -m "${TEMP:-/tmp}")/watify_hard_$MODE"
[ -d "$SCR" ] && [ "${KEEP:-0}" != 1 ] && rm -rf "$SCR"
mkdir -p "$SCR/tree" "$SCR/audit"
OUT="${2:-$SCR/res.json}"
if [ ! -d "$SCR/tree/frontend" ]; then
  if [ "$MODE" = old ]; then ( cd "$REPO" && git archive HEAD backend/app backend/pyproject.toml backend/uv.lock frontend install | tar -x -C "$SCR/tree" )
  else ( cd "$REPO" && tar -c --exclude=node_modules --exclude=.next --exclude=__pycache__ --exclude=tsconfig.tsbuildinfo backend/app backend/pyproject.toml backend/uv.lock frontend install | tar -x -C "$SCR/tree" ); fi
fi
export UV_PROJECT_ENVIRONMENT="$SCR/venv"
PYV="$SCR/venv/Scripts/python.exe"
[ -x "$PYV" ] || "$UV" sync --frozen --project "$SCR/tree/backend" -q 2>&1 | tail -2
( cd "$SCR/tree/frontend" && [ -d node_modules ] || npm ci --no-audit --no-fund --loglevel=error 2>&1 | tail -2 )
# audits
( cd "$SCR/tree/frontend" && npm audit --omit=dev --json > "$SCR/audit/npm_prod.json" 2>/dev/null; npm audit --json > "$SCR/audit/npm_all.json" 2>/dev/null )
( cd "$SCR/tree/backend" && "$UV" export --frozen --no-hashes --no-emit-project -q > "$SCR/req.txt" 2>/dev/null
  PA="$(cygpath -m "$TEMP")/watify_pa/v/Scripts/python.exe"
  "$PA" -m pip_audit -r "$SCR/req.txt" --no-deps --disable-pip --format json --progress-spinner off > "$SCR/audit/pip.json" 2>/dev/null
  if "$UV" lock --check -q >/dev/null 2>&1; then echo "OK lock matches" > "$SCR/audit/lockcheck.txt"; else echo "STALE uv.lock differs from pyproject" > "$SCR/audit/lockcheck.txt"; fi )
# frontend
( cd "$SCR/tree/frontend" && npx next build > "$SCR/build.log" 2>&1; echo "build exit $?" >> "$SCR/build.log" )
tail -1 "$SCR/build.log"
( cd "$SCR/tree/frontend" && nohup npx next start -H 127.0.0.1 -p 3100 > "$SCR/front.log" 2>&1 & )
SECRET=$($PYV -c "import secrets;print(secrets.token_hex(32))")
startb() { # port extra-env
  ( cd "$SCR/tree/backend" && env WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_APP_DB="$SCR/h$1.db" WATIFY_WHATSAPP_DB="$SCR/w$1.db" WATIFY_LOG_FILE="$SCR/l$1.txt" WATIFY_APP_SECRET="$SECRET" WATIFY_WA_AUTO_CONNECT=false $2 \
      nohup "$PYV" -m uvicorn app.main:app --port $1 --no-server-header > "$SCR/uv$1.out" 2>&1 & )
}
startb 18895 "A=1"; startb 18896 "WATIFY_API_KEY=retired-env-key-7f3a9c1e2b4d"
for p in 18895 18896; do for i in $(seq 1 30); do curl -s -m 2 http://127.0.0.1:$p/api/health >/dev/null && break; sleep 1; done; done
for i in $(seq 1 30); do curl -s -m 3 -o /dev/null http://127.0.0.1:3100/ && break; sleep 1; done
env WATIFY_APP_SECRET="$SECRET" "$PYV" -X utf8 -I "$HERE/hardening_eval.py" "$SCR/tree" 18895 18896 http://127.0.0.1:3100 "$SCR/audit" "$OUT"
for p in 18895 18896 3100; do for PID in $(netstat -ano | grep ":$p " | grep LISTENING | awk '{print $5}' | sort -u); do taskkill //PID $PID //F //T >/dev/null 2>&1; done; done
echo "results: $OUT"
