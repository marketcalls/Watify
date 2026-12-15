# Robustness (bad input, failures, recovery)

Robustness eval: hard kills, locked database, storage faults, corrupt files, misbehaving WhatsApp layer, concurrency.

usage: robustness_eval.py CODE_ROOT SCRATCH OUT_JSON PYTHON
Throwaway backends (ports 18961-18969), fake WhatsApp layer, nothing real is sent. Weights M=3 S=2 C=1.

## Run

    bash evals/robustness/run_robustness_eval.sh      # old|new OUT_JSON   (old = git HEAD, new = working tree)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `robustness_after.json`
- `robustness_baseline.json`
- `robustness_eval.py`
- `run_robustness_eval.sh`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
