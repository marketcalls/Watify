# Delivery status and resend

Truthful-status and resend-to-failed eval, against a throwaway backend with a fake WhatsApp layer.

usage: status_resend_eval.py PASS PORT APP_DB LOGFILE HEALFILE STATE_JSON OUT_JSON
  PASS main   : all HTTP scenarios; seeds a 'running' job and legacy rows for the restart check
  PASS after  : after the runner restarted the backend: recovery and migration checks
Weights M=3 S=2 C=1; PASS=1 PARTIAL=.5 FAIL=0. No real message is ever sent.

## Run

    bash evals/status_resend/run_status_resend_eval.sh      # old|new OUT_JSON   (old = git HEAD backend/app, new = working tree)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `delivery_after3.json`
- `delivery_baseline.json`
- `run_status_resend_eval.sh`
- `status_resend_after1.json`
- `status_resend_baseline.json`
- `status_resend_eval.py`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
