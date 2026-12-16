# Privacy at rest

Privacy-at-rest eval: sessions, backups, files, logs, audit, export, erasure, retention, browser storage.

usage: privacy_eval.py CODE_ROOT SCRATCH OUT_JSON PYTHON
Throwaway backends (ports 18981-18985), fake WhatsApp layer, nothing real is sent. Weights M=3 S=2 C=1.

## Run

    bash evals/privacy/run_privacy_eval.sh      # old|new OUT_JSON   (old = git HEAD, new = working tree)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `privacy_after.json`
- `privacy_baseline.json`
- `privacy_eval.py`
- `run_privacy_eval.sh`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
