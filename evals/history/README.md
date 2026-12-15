# Send history and retention

Send-history retention eval: does deleting or editing groups and contacts
leave the record of what was sent intact?

usage: history_retention_eval.py PHASE PORT APP_DB OUT_JSON
  PHASE seed  : build a legacy-style database through the API plus direct SQL
                (run against the OLD code, so the data looks like real history)
  PHASE check : run the checks against whichever code is serving PORT
Weights M=3 S=2 C=1; PASS=1 PARTIAL=.5 FAIL=0. Nothing is sent to WhatsApp.

## Run

    bash evals/history/run_history_eval.sh      # old|new [OUT_JSON]      old = code at git HEAD (baseline), new = working tree

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `history_after1.json`
- `history_baseline.json`
- `history_retention_eval.py`
- `run_history_eval.sh`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
