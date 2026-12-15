SCR="${SCRATCH_DIR:-./scratch}"   # set SCRATCH_DIR to a folder holding these scripts (throwaway DBs and logs go there)
cd /c/Openalgo_v2/Watify/backend
export WATIFY_APP_DB="$SCR/probe.db" WATIFY_WHATSAPP_DB="$SCR/probe_wa.db" WATIFY_LOG_FILE="$SCR/probe.log" WATIFY_CORS_ORIGIN=http://localhost:3000 WATIFY_APP_SECRET=$(printf 'b%.0s' {1..64}) WATIFY_API_KEY=$(printf 'c%.0s' {1..64}) PYTHONUTF8=1
killi() { PID=$(netstat -ano | grep ":18765" | grep LISTENING | awk '{print $5}' | head -1); [ -n "$PID" ] && taskkill //PID $PID //F //T >/dev/null 2>&1; sleep 2; }
starti() { nohup .venv/Scripts/python.exe -m uvicorn app.main:app --port 18765 >> "$SCR/probe_uvicorn.out" 2>&1 & sleep 7; }
PY=".venv/Scripts/python.exe -I"
echo "== cycle 1: short downtime"; killi; starti
$PY "$SCR/phase2.py" setup "$SCR/p2state.json"
sleep 12; echo "killing instance while JC is mid-flight"; killi
sleep 45; starti; sleep 20
echo "-- after restart (short downtime ~60s)"; $PY "$SCR/phase2.py" check "$SCR/p2state.json"
echo "== cycle 2: downtime longer than misfire_grace_time (300s)"
$PY "$SCR/phase2.py" setup2 "$SCR/p2state.json"; killi
sleep 340; starti; sleep 20
echo "-- after restart (downtime ~340s)"; $PY "$SCR/phase2.py" check "$SCR/p2state.json"
killi; echo "isolated instance stopped"; echo PHASE2_DONE
