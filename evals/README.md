# Watify evals

Each folder is one area that was measured in an eval loop: baseline against the committed code, fix, re-run, per-check diff, regression. Checks are weighted Must 3 / Should 2 / Could 1 and scored PASS 1, PARTIAL 0.5, FAIL 0. The written reports are in `docs/audit/`.

| Folder | Area |
|---|---|
| `agent_api/` | Agent API (scoped keys) |
| `agent_send/` | Agent sends (idempotency, approval) |
| `auth/` | Authentication and sessions |
| `compliance/` | STOP replies, consent records, alerts and events outside the app |
| `api_contract/` | one error envelope, declared statuses in OpenAPI |
| `send_guard/` | a double click on Send makes one job |
| `e2e/` | Playwright browser flows against a throwaway stack |
| `engineering/` | Engineering: CORS parity, upgrade, repo health, lessons guard |
| `fit/` | Fit for the use case (2026-12-11 scoreboard) and scorecard |
| `hardening/` | Hardening (dependencies, headers, build) |
| `history/` | Send history and retention |
| `performance/` | Performance |
| `privacy/` | Privacy at rest |
| `production_readiness/` | Production readiness (install, config, backup, logs) |
| `requirements/` | Requirements probes (stage A, security stage B; first loops) |
| `restart/` | Restart safety |
| `robustness/` | Robustness (bad input, failures, recovery) |
| `security/` | Security leftovers |
| `status_resend/` | Delivery status and resend |
| `tzphone/` | Time zones and phone numbers |
| `ux/` | UX, accessibility and mobile (browser suite) |
| `wa_health/` | WhatsApp link health |
| `_shared/` | Launchers for the fake WhatsApp layer used by several evals (`robust_server.py`, `status_resend_server.py`) |
| `reports/` | Output of new runs (`reports/runs/`, not committed) |

## Run one area

    bash evals/<area>/run_<area>_eval.sh new OUT.json     # the working tree
    bash evals/<area>/run_<area>_eval.sh old OUT.json     # the committed code, for a baseline

Some areas take their arguments from the runner's header comment (`SCRATCH_DIR`, `BACKEND_DIR`, a base commit). Run from a Git Bash shell on Windows.

## When to run what

| When | Run | Time |
|---|---|---|
| While building a feature | that area's eval: `bash evals/<area>/run_<area>_eval.sh new OUT.json` | 1 to 3 minutes |
| Before a commit | `bash evals/run_regression.sh --fast` (3 smoke scripts, pytest, API-docs check, tsc, vitest) | about 1 minute |
| Before a release, or after changing shared code (`main.py`, `db.py`, `sender.py`, auth, the error format) | `bash evals/run_regression.sh` (every area, with browser tests) | about 25 minutes |
| Starting a new feature | write its eval first, take a baseline with `old`, build, re-run with `new` | |

Why both: an area run points straight at the cause, but only the full run shows that a change in one place broke another (the double-send guard broke an `agent_send` check; the group-list change hit the fit eval). Keep the full run as one command so nothing is forgotten.

## Adding a new area

1. Make `evals/<area>/` with `<area>_eval.py`, `run_<area>_eval.sh` (accepting `old|new OUT.json`), and a `README.md`.
2. Take a baseline with `old`; save it as `<area>_baseline.json`. After the fixes save `<area>_after.json`.
3. Add a line for it to `evals/run_regression.sh` and a row to the table above.
4. Write the report in `docs/audit/loops/` and link it from `docs/audit/README.md`. The method and the report headings are in `docs/audit/EVAL_LOOP.md`.
5. The engineering eval checks that every area can be re-run in one command and has a README (LS-12, LS-13).

## Rules every eval follows

- Throwaway backends only: temporary folders, ports 187xx to 189xx, 127.0.0.1, fake WhatsApp layer.
- `WATIFY_SESSION_ENCRYPTION_KEY` is blanked, so a real key in `backend/.env` cannot change a result.
- Tiers and scoring as above; a check that measures a design that was changed on purpose is updated and the change is written in the report, never left failing.

## Lessons that must not come back

`engineering/` holds guards (the `LS-` checks) for bugs earlier loops found: CORS as the outermost layer, pool timeout answered 503, refusal of a newer database, dead server told apart from signed-out, sign-in renewal, readable dropdowns, typed buttons, idempotency and delay floor for keys, installer-generated encryption key, no secrets in the tree, evals that blank the key, every area re-runnable and documented. When a loop finds a new kind of bug, add its guard there in the same change.
