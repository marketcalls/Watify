# Authentication and sessions

Auth-area eval for Watify. Three throwaway instances:
  A  secret + api key set        (port A)
  B  secret set, api key empty   (port B)
  C  secret empty                (port C)
usage: auth_eval.py <label> <portA> <portB> <portC> <logA> <out.json> <watify_root>

## Run

    bash evals/auth/run_auth_eval.sh      # <label>   (runs from anywhere; uses the Watify checkout as-is)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `auth_after1.json`
- `auth_baseline.json`
- `auth_eval.py`
- `run_auth_eval.sh`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
