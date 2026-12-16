# Compliance: STOP replies, consent, alert outside the app

Runs the real WhatsApp singleton, sender and API against a fake `wars` module and a local receiver for the alert webhook (127.0.0.1:18881, app on 18882). Temp databases only; nothing real is sent.

- `CP` a customer's STOP reply is honoured, confirmed once, never mis-fired (ordinary sentences, groups, strangers, broken messages)
- `CN` consent is recorded per contact, its absence is visible, and rows written without it still work
- `AL` the owner is told outside the app when the link drops and when it is back; a dead address cannot freeze the app

## Run

    bash evals/compliance/run_compliance_eval.sh old OUT.json     # the committed code
    bash evals/compliance/run_compliance_eval.sh new OUT.json     # the working tree

## Files

- `compliance_eval.py` the 25 checks
- `run_compliance_eval.sh` the runner
- `compliance_baseline.json` the first measurement (34%)
- `compliance_after.json` the latest (100%)

Report: `docs/audit/loops/watify-compliance-eval-loop-2026-12-15.md`.
