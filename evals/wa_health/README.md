# WhatsApp link health

WhatsApp connection-health eval: does Watify notice a lost link, say so,
try to recover, and refuse sends early with a clear reason?

Runs the REAL app.whatsapp.WaSingleton, app.sender and the FastAPI app against
a fake `wars` module scripted per scenario. No network, temp databases only.

From backend/:   uv run python ../evals/wa_health/wa_health_eval.py [results.json]
Exit code 1 if any check fails. Takes about 1-2 minutes.

Weights: M=3 S=2 C=1; PASS=1 PARTIAL=.5 FAIL=0.

## Run

    cd backend && python ../evals/wa_health/wa_health_eval.py out.json

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `wa_health_after1.json`
- `wa_health_baseline.json`
- `wa_health_eval.py`
- `wa_probe.py`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
