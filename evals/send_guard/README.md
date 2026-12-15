# Send guard: pressing Send twice

Starts throwaway backends (ports 18972 with a 4-second window, 18973 with the guard off) and checks that an identical send from the website inside the window returns the first job (`200`, `Idempotent-Replay: true`) instead of a second one, and that different messages, groups, times, cancelled jobs and keys with their own `Idempotency-Key` are not caught by it.

## Run

    bash evals/send_guard/run_send_guard_eval.sh old OUT.json
    bash evals/send_guard/run_send_guard_eval.sh new OUT.json

## Files

- `send_guard_eval.py` the 9 checks
- `run_send_guard_eval.sh` the runner
- `send_guard_baseline.json` the first measurement (56%)
- `send_guard_after.json` the latest (100%)

Report: `docs/audit/loops/watify-api-contract-and-send-guard-loop-2026-12-15.md`.
