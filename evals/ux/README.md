# UX, accessibility and mobile (browser suite)

Browser suite (`ux_suite.js`, run through the Chrome extension) plus `ux_audit.js` (axe-style DOM checks) against a throwaway frontend and backend; `ux_env.py` builds the seeded environment, `ux_score.py` scores a run.

## Run

    cd backend && python ../evals/ux/ux_suite.js out.json

`old` measures the committed code (git archive), `new` the working tree; both use throwaway servers on 127.0.0.1 and a fake WhatsApp layer. Nothing real is sent and the live app on 3000 and 8000 is never touched.

## Files

- `ui_ux_after1.json`
- `ui_ux_baseline.json`
- `ux_after.json`
- `ux_after_lines.txt`
- `ux_audit.js`
- `ux_baseline.json`
- `ux_baseline_lines.txt`
- `ux_env.py`
- `ux_results.json`
- `ux_results_after_tzphone.json`
- `ux_score.py`
- `ux_suite.js`

Result files ending in `baseline` / `before` are the first measurement, `after` / `now` the latest.
