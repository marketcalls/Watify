# F-04: auth is skipped when WATIFY_APP_SECRET is empty. Run from Watify/backend against a throwaway database.
# Never run this against a live instance.
SCR="${1:?scratch directory}"
WATIFY_APP_DB="$SCR/nosecret.db" WATIFY_WHATSAPP_DB="$SCR/nosecret_wa.db" WATIFY_LOG_FILE="$SCR/nosecret.log" WATIFY_APP_SECRET="" \
  .venv/Scripts/python.exe -m uvicorn app.main:app --port 18766 &
sleep 7
curl -s http://127.0.0.1:18766/api/health                                        # registered:null, app_fingerprint:null
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:18766/api/groups       # expected 401, observed 200
curl -s -w " -> %{http_code}\n" -X POST -H "X-Requested-With: XMLHttpRequest" -H "Content-Type: application/json" \
  -d '{"name":"anon-created"}' http://127.0.0.1:18766/api/groups                 # expected 401, observed 201
