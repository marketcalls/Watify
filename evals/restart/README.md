# Restart safety

Restart-safety eval: what happens to jobs when the backend dies or is down.

Starts real backend processes (uvicorn) on a throwaway database, hard-kills
them (TerminateProcess, same as a crash or power cut), restarts them, and
inspects the jobs. WhatsApp is not linked in these runs, so sends fail at the
WhatsApp step; what is being measured is job bookkeeping.

Run from backend/:   python ../evals/restart/restart_eval.py out.json
Takes about 4 minutes. Uses port 18820 and a temp directory; touches nothing else.

## Run

    cd backend && python ../evals/restart/restart_eval.py out.json

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `restart_after1.json`
- `restart_baseline.json`
- `restart_eval.py`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
