# Watify security leftovers: eval loop, 2026-12-14

Scope: input attacks, secrets in logs and errors, sessions and tokens. Method as before: 36 checks (Must 3, Should 2, Could 1; PASS 1, PARTIAL .5, FAIL 0), baseline run on a `git archive HEAD` copy, fix, re-run on the working tree, per-check diff, regression. Throwaway backends only (ports 18901 to 18903, temp databases, fake WhatsApp layer, nothing real sent). Eval: `docs/audit/watify-eval/security_eval.py`, runner `run_security_eval.sh old|new`; results `security_baseline.json`, `security_after.json`.

## Result

| | Weighted | Checks passed | Must failures |
|---|---|---|---|
| Baseline (HEAD) | 86% | 31 / 36 | I-04, I-05, I-13, A-14 |
| After | 100% | 36 / 36 | none |

(The first baseline run scored 75%. Three checks were wrong in the eval itself, not in the app: a raw CR/LF header value the HTTP client refused to send, a revoked-key check aimed at the wrong key id, and a `wfy_` match that hit the key prefix field. They were corrected and the baseline re-run before any fix.)

## What the baseline found, and the fixes

| Check | Finding | Fix |
|---|---|---|
| I-04, I-05, I-13 | An id or `before` value larger than SQLite's 64-bit integer (for example 99999999999999999999) made GET/DELETE on groups, jobs, contacts, keys and `/api/jobs?before=`, and `group_id` in `/api/send`, return `500`. | `main.py`: handlers for `OverflowError` and SQLAlchemy `StatementError` wrapping it return `422 number_out_of_range`. Documented in `docs/API.md` error table. |
| A-14 | A 6-character `WATIFY_APP_SECRET` was accepted and used to sign sessions (registration and login worked). A short secret can be guessed offline from one stolen cookie. | `settings.py`: a secret under 32 characters is treated as missing (auth returns 503). `main.py` logs an error at startup saying how short it is. `install.sh` already generates 64 hex characters. |
| S-06 | A key put in the URL by mistake (`?api_key=...`) was written in clear text to the uvicorn access log. | `logging_setup.py`: access-log filter redacts `key`, `api_key`, `token`, `secret`, `password` query values (and phone numbers) on `uvicorn.access`. |

## What already held (passing in the baseline)

- SQL injection text in group names, contact names, phones, messages, key names and Idempotency-Key is stored or refused as plain data; tables survive. Hostile query parameters (status, group_id, limit, before) never crash.
- Script/HTML in names comes back as inert `application/json` with `nosniff`. The frontend has one `dangerouslySetInnerHTML`, the fixed theme script; no `innerHTML`, `eval`, `document.write`.
- 1 MB message, 6 MB body, 20,000-deep JSON and 10,000-contact bulk add all get a quick 4xx. Path traversal reaches no file. Unicode round-trips; the 80-character limit holds.
- Expired, wrong-secret, unbound, edited and `alg=none` tokens are refused; a refresh token is not an access token and the reverse. Logout, password change, key rotation and key deletion take effect at once; the old password stops working; a wrong current password changes nothing; registration is closed (409); five wrong logins lock out with `Retry-After`; no secret means 503 on everything.
- Database holds only hashes; logs, uvicorn output and every response body of the whole eval contain no password, JWT, cookie, app secret, API key, message text, full phone number, stack trace or file path; validation errors do not echo submitted values.

## Regression (new code)

smoke_sending 22/22, smoke_phone_time pass, wa_health 21/21, restart 15/15, agent_api 61/61, agent_send 36/36, history 23/23, status_resend 36/36 (31/31 first pass), hardening 47/47, vitest 24/24, tsc clean, check_api_docs "API docs match the code".

## Notes and open items

- Huge headers, 100 KB query strings and paths are answered by the server without a crash; size limits for those belong to nginx (`large_client_header_buffers`), which was set in the hardening loop.
- A deployed install whose secret is shorter than 32 characters will now show the login page as unconfigured (503) after this change until a new secret is set; `install.sh` installs generate 64 hex so only hand-made secrets are affected. Changing the secret signs everyone out.
- Not covered here: forced kill mid-send, disk-full database, nginx `CF-Connecting-IP` spoofing (still open from hardening).
