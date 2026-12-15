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

## Rules every eval follows

- Throwaway backends only: temporary folders, ports 187xx to 189xx, 127.0.0.1, fake WhatsApp layer.
- `WATIFY_SESSION_ENCRYPTION_KEY` is blanked, so a real key in `backend/.env` cannot change a result.
- Tiers and scoring as above; a check that measures a design that was changed on purpose is updated and the change is written in the report, never left failing.

## Lessons that must not come back

`engineering/` holds guards (the `LS-` checks) for bugs earlier loops found: CORS as the outermost layer, pool timeout answered 503, refusal of a newer database, dead server told apart from signed-out, sign-in renewal, readable dropdowns, typed buttons, idempotency and delay floor for keys, installer-generated encryption key, no secrets in the tree, evals that blank the key, every area re-runnable and documented. When a loop finds a new kind of bug, add its guard there in the same change.
