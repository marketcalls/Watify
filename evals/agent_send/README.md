# Agent sends (idempotency, approval)

Phase 2 checks: sending through an API key, with owner approval, against a
throwaway backend. Nothing is sent to WhatsApp (jobs are scheduled a day out).

usage: agent_send_eval.py PORT APP_DB OUT_JSON

## Run

    bash evals/agent_send/run_agent_send_eval.sh      # [OUT_JSON]   env: SCRATCH_DIR (default: $TEMP/watify_sd)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `agent_send_eval.py`
- `agent_send_results.json`
- `run_agent_send_eval.sh`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
