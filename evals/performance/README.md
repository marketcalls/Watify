# Performance

Performance eval: latency vs data size, query counts, plans, startup, load, memory, bundle, polling.

usage: performance_eval.py CODE_ROOT SCRATCH OUT_JSON PYTHON FRONTEND_BUILD_DIR
Throwaway backend (ports 18971..), fake WhatsApp, seeded database. Weights M=3 S=2 C=1.

## Run

    bash evals/performance/run_performance_eval.sh      # old|new OUT_JSON   (old = git HEAD, new = working tree)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `perf_server.py`
- `performance_after.json`
- `performance_baseline.json`
- `performance_eval.py`
- `run_performance_eval.sh`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
