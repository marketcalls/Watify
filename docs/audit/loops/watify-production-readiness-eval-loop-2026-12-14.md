# Watify production readiness: eval loop, 2026-12-14

Scope: backup and restore, install/update scripts, CI, request ids, readiness, config validation, shutdown, log retention, alerting. Method as before: 29 checks (Must 3, Should 2, Could 1; PASS 1, PARTIAL .5, FAIL 0), baseline on a `git archive HEAD` copy, fix, re-run, per-check diff, regression. Throwaway backends only (ports 18951 to 18957, temp databases, fake WhatsApp layer, nothing real sent). Eval: `evals/production_readiness/production_readiness_eval.py`, runner `run_production_readiness_eval.sh old|new`; results `production_readiness_baseline.json` / `production_readiness_after.json`.

## Result

| | Weighted | Passed | Must failures |
|---|---|---|---|
| Baseline (HEAD) | 16% | 5 / 29 | BR-01..04, IU-02, CI-01, CI-02, OB-01..05, CF-01, AL-01 |
| After | 100% | 29 / 29 | none |

## What was missing, and what was added

| Area | Finding at baseline | Fix |
|---|---|---|
| Backup / restore (BR) | No tool at all: `install.sh` created a backups folder that nothing ever wrote to. | `backend/scripts/backup.py`: `backup` (SQLite online backup, safe while sends are writing; integrity check; manifest with sizes, sha256, row counts, version; `--keep N`), `verify`, `restore --to DIR` (refuses to overwrite without `--force`, refuses a damaged backup, removes stale -wal/-shm). The WhatsApp session is an encrypted row in app.db, so one file covers everything. The app secret is deliberately not in a backup. Rehearsed: backup taken during 60 live writes, restored into a fresh folder, app started on it: same login, 3+ groups, jobs, API key and the saved-session row. |
| Install / update (IU, BR-07) | Update did `git reset --hard` with no backup, no check that the new version works, and no way back printed. | `update.sh`: backup first (aborts if it fails; `SKIP_BACKUP=1` to override), prints the previous commit and the rollback command, then polls `/api/ready` over the unix socket for 30 s after restart and, if it fails, prints rollback + restore commands and exits non-zero. `install.sh`: `/etc/cron.d/watify-ops` with a nightly backup (02:30, keep 14) and a 5-minute healthcheck. |
| CI | No workflow. | `.github/workflows/ci.yml`: backend (`uv sync --frozen`, `check_api_docs`, the five smoke scripts), frontend (`npm ci`, `tsc`, `vitest`, build, `npm audit --audit-level=high`), shell syntax of the install scripts. |
| Request ids (OB-01..03) | None: a failing request could not be tied to a log line. | `app/request_id.py`, outermost middleware: `X-Request-ID` on every reply (sane client ids echoed, hostile or oversized ones replaced), `request_id` in every JSON error body whichever layer produced it (401/403/404/422/500), `rid=<id>` on log lines written during the request. Documented in `docs/API.md`. |
| Readiness (OB-04/05) | `/api/health` is always `ok:true` while the process runs, even with a broken database. | `GET /api/ready` (public): reads the core tables and checks the scheduler; 200, or 503 with the failing check named. Documented. |
| Config validation (CF) | A bad `WATIFY_LOG_LEVEL` crashed deep in startup; a zero session lifetime, a CORS origin without a scheme and an unusable database path started or failed with no pointer to the setting. | `app/preflight.py`, run on import: one message listing every bad setting by its env name, exit non-zero. |
| Log retention (LG-01) | Rotating log kept 6 MB (2 MB x 3), under a day at busy times. | 10 MB x 5 = 60 MB. |
| Alerting (AL) | Nothing to poll and nothing to alert. | `backend/scripts/healthcheck.py`: exit 0 ready and WhatsApp connected, 1 down or not ready, 2 up but WhatsApp not connected; one line of reason; optional webhook POST (`--webhook` or `WATIFY_ALERT_WEBHOOK`, kept in `/etc/default/watify-alert`, never overwritten). |

Already fine at baseline: both scripts pass `bash -n`, stop on first error and need root (IU-01/04/05); a stop signal ends the app in 0.2 s with "watify stopped" logged and an intact database (SH-01/02).

## Regression

smoke_sending 22/22, smoke_phone_time pass, wa_health 21/21, restart 15/15, agent_api 61/61, agent_send 36/36, history 23/23, status_resend 36/36, security 36/36, check_api_docs "API docs match the code". Hardening 47/47 after one eval fix: its E-05 compared two login-failure bodies byte for byte, and they now differ by design in `request_id`; the comparison ignores that field.

## Not verified here, and open items

- `install.sh` and `update.sh` are Linux/root scripts: on this Windows machine they were syntax-checked (`bash -n`) and read against the checks, not executed. The cron lines, the unix-socket readiness poll and the backup-before-update order need one real run on a staging server. The CI workflow has not run on GitHub yet either.
- Backups stay on the same server. Copying `/var/lib/watify-backups` and `backend/.env` off the machine (and encrypting that copy) is still on you.
- The healthcheck alerts every 5 minutes while the app is down; there is no de-duplication.
- Forced kill in the middle of a send, a full disk and a locked database are not covered (robustness area).
- Backups are not encrypted at rest; they hold phone numbers and message history.
