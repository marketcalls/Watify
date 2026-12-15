# Time zones and phone numbers

Time-zone (TZ) and phone-number (PH) eval for Watify.
usage: tzphone_eval.py <portA> <dbA> <portB> <out.json>
  A = default settings (strict phones)      B = WATIFY_DEFAULT_COUNTRY_CODE=91 (opt-in default country)

## Run

    bash evals/tzphone/run_tzphone_eval.sh      # <label>   (BACKEND_DIR optional: another copy of the code; SCRATCH_DIR optional)

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `auth_tzphone.json`
- `run_tzphone_eval.sh`
- `tz_probe.py`
- `tzphone_after1.json`
- `tzphone_baseline.json`
- `tzphone_eval.py`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
