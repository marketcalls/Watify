# Requirements probes (stage A, security stage B; first loops)

Black-box eval probe for Watify (isolated instance only). Read-only w.r.t. the repo.

## Run

    bash evals/requirements/run_probes.sh      # <label>     (env: SCRATCH_DIR for outputs, default ./scratch; BACKEND_DIR to test another copy)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `phase2.py`
- `phase2.sh`
- `phase2_run.out`
- `phase2_run_after.out`
- `probe.py`
- `probe2.py`
- `probe_results.json`
- `probe_results_after.json`
- `probe_results_deliv2.json`
- `probe_results_rs.json`
- `probe_results_tz.json`
- `probe_run.out`
- `probe_run_after.out`
- `probe_run_tz.out`
- `req_results.json`
- `req_results_after.json`
- `req_results_deliv2.json`
- `req_results_rs.json`
- `req_results_tz.json`
- `req_run.out`
- `req_run_after.out`
- `req_run_tz.out`
- `run_probes.sh`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
