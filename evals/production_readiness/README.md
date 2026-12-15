# Production readiness (install, config, backup, logs)

Security / production-grade / robustness eval for Watify.
usage: prod_eval.py <phase1|phase2> <port> <logfile> <out.json> <watify_root> <state.json>
phase1: all checks on a fresh instance, saves state.   phase2: after kill -9 + restart on the same DB.

## Run

    bash evals/production_readiness/run_prod_eval.sh      # <label>
    bash evals/production_readiness/run_production_readiness_eval.sh      # old|new OUT_JSON   (old = git HEAD, new = working tree)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `prod_baseline_p1.json`
- `prod_baseline_p2.json`
- `prod_before_p1.json`
- `prod_before_p2.json`
- `prod_eval.py`
- `production_readiness_after.json`
- `production_readiness_baseline.json`
- `production_readiness_eval.py`
- `rate.py`
- `rate2.py`
- `run_prod_eval.sh`
- `run_production_readiness_eval.sh`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
