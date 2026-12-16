# Fit for the use case (2026-12-11 scoreboard) and scorecard

Fit-for-Watify eval: data integrity (DI), API contract (API), sending behaviour (SE), performance (PF).
usage: fit_eval.py <port> <db_path> <out.json>      (fresh throwaway instance; send rate limit raised for the test)

## Run

    bash evals/fit/run_fit_eval.sh      # <label>    (BACKEND_DIR optional: run against another copy of the code)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `fit_after.json`
- `fit_before.json`
- `fit_eval.py`
- `fit_now.json`
- `fit_tzphone.json`
- `run_fit_eval.sh`
- `scorecard.py`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
