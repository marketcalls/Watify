# Agent API (scoped keys)

Phase 1 checks for API keys, scopes and the group/contact API, against a
throwaway backend. Nothing is sent to WhatsApp.

usage: agent_api_eval.py PORT APP_DB OUT_JSON ENV_KEY
ENV_KEY is the retired WATIFY_API_KEY value the backend was started with; it
must be refused.

## Run

    bash evals/agent_api/run_agent_api_eval.sh      # [OUT_JSON]   env: SCRATCH_DIR (default: $TEMP/watify_ak)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `agent_api_eval.py`
- `agent_api_results.json`
- `run_agent_api_eval.sh`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
