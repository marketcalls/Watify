# API contract: one error shape, a declared description

Starts a throwaway backend (port 18971, temp database, fake WhatsApp layer) and checks what a bot or generated client sees.

- `AC` every error (401, 403, 404, 405, 409, 422, 429, 503) has the same envelope: `error`, `detail`, `request_id`; a refused value lists its `fields`
- `OA` the OpenAPI document declares those statuses on every operation, shares one `ApiError` schema, and a key can read it

## Run

    bash evals/api_contract/run_api_contract_eval.sh old OUT.json     # the committed code
    bash evals/api_contract/run_api_contract_eval.sh new OUT.json     # the working tree

## Files

- `api_contract_eval.py` the 12 checks
- `run_api_contract_eval.sh` the runner
- `api_contract_baseline.json` the first measurement (19%)
- `api_contract_after.json` the latest (100%)

Report: `docs/audit/loops/watify-api-contract-and-send-guard-loop-2026-12-15.md`.
