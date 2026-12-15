# Hardening (dependencies, headers, build)

Hardening eval: dependency advisories, security headers, cookies, CORS, error
bodies, the retired env key, and the nginx/uvicorn launch settings.

usage: hardening_eval.py TREE BACKEND_PORT KEY_PORT FRONT_URL AUDIT_DIR OUT_JSON
  TREE      the code under test (contains backend/app, frontend, install)
  BACKEND_PORT  throwaway backend (plain)           KEY_PORT  one started with the retired WATIFY_API_KEY set
  FRONT_URL     throwaway `next start` or ''        AUDIT_DIR holds npm_prod.json npm_all.json pip.json lockcheck.txt
Weights M=3 S=2 C=1; PASS=1 PARTIAL=.5 FAIL=0. Nothing is sent to WhatsApp.

## Run

    bash evals/hardening/run_hardening_eval.sh      # old|new OUT_JSON

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `hardening_after1.json`
- `hardening_baseline.json`
- `hardening_eval.py`
- `nosecret_probe.sh`
- `run_hardening_eval.sh`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
