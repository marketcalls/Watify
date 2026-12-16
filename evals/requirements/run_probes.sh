#!/bin/bash
# usage: run_probes.sh <label>     (env: SCRATCH_DIR for outputs, default ./scratch; BACKEND_DIR to test another copy)
LABEL="$1"; SCR="${SCRATCH_DIR:-./scratch}"; mkdir -p "$SCR"; HERE="$(cd "$(dirname "$0")" && pwd)"
BACKEND="${BACKEND_DIR:-$HERE/../../backend}"; PY="$BACKEND/.venv/Scripts/python.exe"; [ -x "$PY" ] || PY="$BACKEND/.venv/bin/python"; cd "$BACKEND"
killp() { PID=$(netstat -ano | grep ":$1 " | grep LISTENING | awk '{print $5}' | head -1); [ -n "$PID" ] && taskkill //PID $PID //F //T >/dev/null 2>&1; }
SECRET=$(printf 'b%.0s' {1..64}); KEY=$(printf 'c%.0s' {1..64})
inst() { local port=$1 name=$2; shift 2; killp $port; sleep 2; rm -f "$SCR"/rg_$name.db* "$SCR"/rg_${name}_wa.db* "$SCR"/rg_$name.log
  env WATIFY_SESSION_ENCRYPTION_KEY= WATIFY_APP_DB="$SCR/rg_$name.db" WATIFY_WHATSAPP_DB="$SCR/rg_${name}_wa.db" WATIFY_LOG_FILE="$SCR/rg_$name.log" WATIFY_CORS_ORIGIN=http://localhost:3000 WATIFY_APP_SECRET="$SECRET" WATIFY_API_KEY="$KEY" "$@" \
     nohup $PY -m uvicorn app.main:app --port $port > "$SCR/rg_${name}_uv.out" 2>&1 &
  until curl -s -m 3 http://127.0.0.1:$port/api/health >/dev/null; do sleep 1; done; }
echo "== 83-check probe";   inst 18810 p;  $PY -X utf8 -I "$HERE/probe.py"  18810 "$SCR/probe_results_$LABEL.json" > "$SCR/probe_run_$LABEL.out" 2>&1; tail -1 "$SCR/probe_run_$LABEL.out"; killp 18810
echo "== 32-check requirements"; inst 18811 q WATIFY_GROUP_MAX_CONTACTS=300; $PY -X utf8 -I "$HERE/probe2.py" 18811 "$SCR/rg_q.db" "$SCR/req_results_$LABEL.json" > "$SCR/req_run_$LABEL.out" 2>&1; tail -1 "$SCR/req_run_$LABEL.out"; killp 18811
echo "== done"
