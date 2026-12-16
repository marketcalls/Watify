#!/usr/bin/env bash
# Runs the eval areas on the working tree and prints one result line per suite.
#   bash evals/run_regression.sh [--fast] [OUT_DIR]
#     (no flag)  every area, about 25 minutes. Run before a release and after changing shared code.
#     --fast     only the quick checks: three smoke scripts, pytest, the API-docs check, tsc and vitest. Run before a commit (about 1 minute).
#   OUT_DIR default: evals/reports/runs/regression-<time>
# Everything runs on throwaway servers and temp databases; the live app on 3000 and 8000 is not touched.
# See evals/README.md ("When to run what") and docs/audit/EVAL_LOOP.md.
set -u
FAST=0; [ "${1:-}" = "--fast" ] && { FAST=1; shift; }
REPO="$(cd "$(dirname "$0")/.." && pwd)"; E="$REPO/evals"
OUT="${1:-$E/reports/runs/regression-$(date +%Y%m%d-%H%M%S)}"; mkdir -p "$OUT"; T="$(cygpath -m "$OUT" 2>/dev/null || echo "$OUT")"
P="$REPO/backend/.venv/Scripts/python.exe"; [ -x "$P" ] || P="$REPO/backend/.venv/bin/python"
export WATIFY_SESSION_ENCRYPTION_KEY="" WATIFY_WA_AUTO_CONNECT=false
line() { echo "== $1: $(echo "$2" | tail -1 | cut -c1-150)"; }
cd "$REPO/backend"
line smoke_sending "$("$P" -X utf8 scripts/smoke_sending.py 2>&1)"
line smoke_phone_time "$("$P" -X utf8 scripts/smoke_phone_time.py 2>&1)"
line smoke_auth "$("$P" -X utf8 scripts/smoke_auth.py 2>&1)"
line pytest "$("$P" -X utf8 -m pytest -q 2>&1 | tail -1)"
line check_api_docs "$("$P" -X utf8 scripts/check_api_docs.py 2>&1)"
cd "$REPO/frontend"
line tsc "$(npx tsc --noEmit 2>&1 | tail -3; echo "tsc exit done")"
line vitest "$(npx vitest run 2>&1 | grep -E "Tests ")"
if [ "$FAST" = 1 ]; then echo "DONE, fast mode only (results in $OUT). Run without --fast before a release."; exit 0; fi
cd "$REPO/backend"
line wa_health "$("$P" -X utf8 "$E/wa_health/wa_health_eval.py" 2>&1)"
line restart "$("$P" -X utf8 "$E/restart/restart_eval.py" "$T/restart.json" 2>&1)"
line compliance "$(bash "$E/compliance/run_compliance_eval.sh" new "$T/compliance.json" 2>&1)"
line api_contract "$(bash "$E/api_contract/run_api_contract_eval.sh" new "$T/api_contract.json" 2>&1 | grep -E "pass, weighted")"
line send_guard "$(bash "$E/send_guard/run_send_guard_eval.sh" new "$T/send_guard.json" 2>&1 | grep -E "pass, weighted")"
cd "$REPO"
line agent_api "$(bash "$E/agent_api/run_agent_api_eval.sh" "$T/agent_api.json" 2>&1 | grep SUMMARY)"
line agent_send "$(bash "$E/agent_send/run_agent_send_eval.sh" "$T/agent_send.json" 2>&1 | grep -E "SUMMARY|pass")"
line history "$(bash "$E/history/run_history_eval.sh" new "$T/history.json" 2>&1 | grep -E "pass")"
line status_resend "$(bash "$E/status_resend/run_status_resend_eval.sh" new "$T/status_resend.json" 2>&1 | grep -E "pass")"
line hardening "$(bash "$E/hardening/run_hardening_eval.sh" new "$T/hardening.json" 2>&1 | grep -E "pass,")"
line security "$(bash "$E/security/run_security_eval.sh" new "$T/security.json" 2>&1 | grep -E "pass,")"
line production_readiness "$(bash "$E/production_readiness/run_production_readiness_eval.sh" new "$T/prod.json" 2>&1 | grep -E "pass,")"
line robustness "$(bash "$E/robustness/run_robustness_eval.sh" new "$T/robust.json" 2>&1 | grep -E "pass,")"
line performance "$(bash "$E/performance/run_performance_eval.sh" new "$T/perf.json" 2>&1 | grep -E "pass,")"
line privacy "$(bash "$E/privacy/run_privacy_eval.sh" new "$T/privacy.json" 2>&1 | grep -E "pass,")"
line e2e "$(bash "$E/e2e/run_e2e.sh" 2>&1 | grep -E "passed|failed")"
FIT="$(bash "$E/fit/run_fit_eval.sh" now "$T/fit.json" 2>&1)"
line fit "$(echo "$FIT" | grep -cE "^PASS") pass, $(echo "$FIT" | grep -cE "^FAIL") fail"
line engineering "$(bash "$E/engineering/run_engineering_eval.sh" new "$T/engineering.json" 2>&1 | grep -E "pass, weighted")"
echo "DONE (results in $OUT)"
