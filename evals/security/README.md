# Security leftovers

Security leftovers eval: injection and oversized input, secrets in logs/errors, sessions and tokens.

usage: security_eval.py PORT EMPTY_PORT WEAK_PORT APP_DB APP_LOG UV_OUT APP_SECRET OUT_JSON
Throwaway backends with a fake WhatsApp layer; nothing real is sent. Weights M=3 S=2 C=1.

## Run

    bash evals/security/run_security_eval.sh      # old|new OUT_JSON   (old = git HEAD backend/app, new = working tree)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `run_security_eval.sh`
- `security_after.json`
- `security_baseline.json`
- `security_eval.py`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
