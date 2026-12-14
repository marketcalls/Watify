# Watify privacy at rest: eval loop, 2026-12-14

Scope: what personal data sits on disk, in logs, in backups and in the browser, and how it can leave or be removed. Method as before: 19 checks (Must 3, Should 2, Could 1; PASS 1, PARTIAL .5, FAIL 0), baseline on a `git archive HEAD` copy, fix, re-run, per-check diff, regression. Throwaway backends only (ports 18981 to 18985, temp databases, fake WhatsApp layer, nothing real sent). Eval: `docs/audit/watify-eval/privacy_eval.py`, runner `run_privacy_eval.sh old|new`, fault launcher `robust_server.py` (new `param_boom` flag); results `privacy_baseline.json` / `privacy_after.json`.

## Result

| | Weighted | Passed | Must failures |
|---|---|---|---|
| Baseline (HEAD) | 28% | 5 / 19 | A-01, L-02, E-01, E-02, T-01, B-01, S-03, F-01 |
| After | 100% | 19 / 19 | none |

(Three eval mistakes were fixed before the baseline counted: a malformed one-line helper for the session test, a fault injected where the real database driver would not raise it, and a browser-storage scan that did not see the theme key.)

## Where personal data is, and the decision for each

| Data | Where | Decision |
|---|---|---|
| Phone numbers, names | `contact`, `send_attempt`, `opt_out` in app.db | **Not encrypted field by field.** The app must read them to send and to search; an encryption key next to the database would protect nothing from someone who has the host, and it would break filtering and the unique index. Protected instead by owner-only file modes, encrypted backups, redaction in logs and audit, erase and retention. |
| Message text | `send_job.message` | Same reasoning. Retention and export cover it. |
| Linked WhatsApp session | `wa_session` (encrypted, Fernet) or plaintext `whatsapp.db` | Encryption is already there and is the right control (these are device keys). It was only used when `WATIFY_SESSION_ENCRYPTION_KEY` is set; without it nothing said so. Now a start-up WARNING says it, a malformed key stops start-up, and backups leave the plaintext file out. |
| Backups | `backup.py` output | Contain everything above. Owner-only; optionally encrypted; plaintext session file excluded. |
| Logs | backend log, server output | Phones were already redacted; names and message text never logged. New: database error messages no longer carry statement parameters. |
| Audit trail | `api_audit.path` | Paths could hold a full phone number. Now stored shortened. |
| Browser | localStorage / sessionStorage | Only the theme and a connect-page flag; no service worker; responses `no-store`. Nothing to change. |

## Findings and fixes

| Check | Finding | Fix |
|---|---|---|
| A-01 | `DELETE /api/optout/+91...` with a key wrote the full number into the audit table (and the audit list). | `api_keys.redact_path`: runs of 8 to 15 digits are shortened before saving. |
| L-02 | A database error logged the statement's parameters (names, numbers, message text) via the exception text. | `db.py`: `create_engine(hide_parameters=True)`. |
| E-01, E-02, E-03 | No way to export the data, and no way to remove one person: deleting a contact left their number and name in every job's history (by design, for history), and deleted rows stayed readable in the file. | `app/privacy.py` with `GET /api/export` (website only, streamed JSON, keys without secrets or hashes) and `POST /api/privacy/erase` (website only, needs `confirm: true`; deletes the contacts, blanks number and name in recipient rows to "(erased)", cleans audit paths; counts stay correct; keeps the do-not-message entry so the person is still never messaged). `scripts/privacy.py` does the same from the command line. `PRAGMA secure_delete=ON` zeroes freed pages; the write-ahead log is truncated afterwards. Verified: no trace of the number or name in the export or in the database and WAL bytes. |
| T-01, T-02, T-03 | History and audit grew forever. | `WATIFY_RETENTION_DAYS` (default 0 = keep everything): at start-up and daily at 03:15, finished jobs with their recipients and old audit rows are deleted; waiting, running and awaiting-approval jobs, groups, contacts and the do-not-message list never are. Purged text is gone from the file (secure delete plus WAL truncate). |
| B-01, B-02 | A backup copied `whatsapp.db`, the plaintext device keys, and nothing could encrypt a backup. | `backup.py`: plaintext session file excluded unless `--include-session`; `--encrypt` with `WATIFY_BACKUP_PASSPHRASE` (scrypt-derived key, Fernet, `app.db.enc`); restore decrypts first, so a wrong passphrase writes nothing. Nightly cron encrypts when `/etc/default/watify-backup` holds a passphrase. |
| S-02, S-03 | A malformed session key failed late, and running with a plaintext session file was silent. | `preflight.py` validates the key; `main.py` logs a WARNING without a key. |
| F-01, F-02 | Data files and logs took the process's default mode. | Python: database files and each log file (including rotated ones) set to 0600 on Linux. `install.sh`: `.env` 0600, backup folder 0700, `/etc/default/watify-*` 0600. |

## What already held

Contacts and job views show only redacted numbers (R-01); logs held no full phone, name or message text (L-01); session encryption round-trips and rejects a wrong key (S-01); backups are created 0700/0600 (B-03); nothing personal is stored in the browser (W-01).

## Regression

smoke_sending 22/22, smoke_phone_time pass, wa_health 21/21, restart 15/15, agent_api 61/61, agent_send 36/36, history 23/23, status_resend 36/36, hardening 47/47, security 36/36, production_readiness 29/29, robustness 25/25, performance 20/20, vitest 24/24, tsc clean, check_api_docs "API docs match the code".

## Not done, and open items

- **Your live app runs with the session in a plaintext file.** `backend/.env` has `WATIFY_SESSION_ENCRYPTION_KEY` commented out, so `whatsapp.db` holds the device keys readable. Setting the key migrates it on the next connect. That is your configuration, so I did not change it.
- File modes could not be observed on this Windows machine; they are set in code and `install.sh` and checked by reading them. A staging run on Linux should confirm `stat` shows 0600.
- No website screens yet for export and erase (API and command line only). Retention is not shown in the UI.
- Erase does not touch log lines (numbers are already redacted there) or backups made earlier; old backups keep what they held until they age out (`--keep`).
- Contact names and message text remain in plaintext in app.db by decision above; anyone with read access to the host's data folder can read them.
