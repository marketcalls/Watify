# Engineering: CORS parity, upgrade, repo health, lessons guard

Engineering eval: browser cross-origin parity, upgrade from an old database, and repo health.

usage: engineering_eval.py CODE_ROOT SCRATCH OUT_JSON PYTHON OLD_COMMIT
Throwaway backends (ports 18961-18966), fake WhatsApp layer, nothing real is sent. Weights M=3 S=2 C=1.

CX  the browser can read every reply, including the 401/403/429 the gates send (dev runs the site and the API on
    different origins, so a reply without CORS headers looks like a dead server)
UP  a database created by an old release (OLD_COMMIT) opens under the current code with its data intact
EN  repo facts that decide how safely this can be changed and installed (static checks)
LS  lessons from the earlier loops, kept as guards so the same bug cannot come back unseen (static checks, each
    names the loop that found it). When a loop finds a new class of bug, add its guard here.

## Run

    bash evals/engineering/run_engineering_eval.sh      # old|new OUT_JSON [BASE_COMMIT]

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `engineering_after.json`
- `engineering_baseline.json`
- `engineering_eval.py`
- `run_engineering_eval.sh`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
