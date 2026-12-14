# Watify: what has been validated, and how (all eval loops, 2026-12-10 to 2026-12-14)

This report pulls the individual eval-loop reports into one view: which aspects of Watify were validated, by what method, with what before-and-after result, and what has **not** been validated. Source reports are in `docs/audit/`; the checks themselves and their raw results are in `docs/audit/watify-eval/`. Code state: branch `auth_eval_loop`, commit `9f14ce5` (pushed to `fork`; the live app runs it).

## 1. How every loop was run

1. Write the checks first, each weighted **Must 3 / Should 2 / Could 1** (PASS 1, PARTIAL 0.5, FAIL 0).
2. **Baseline** against the committed code taken from a `git archive` copy, so the fix cannot leak into the measurement.
3. Fix, re-run the same checks, show a **per-check diff**, then run all earlier suites for **regressions**.
4. Everything runs on **throwaway backends** (own ports, temp databases, a fake WhatsApp layer). No real message was ever sent and the live app was only restarted when you said so.

## 2. Aspects validated

| Aspect | Checks | Before | After | What was proven |
|---|---|---|---|---|
| Requirements and fit (what you actually do: promotions to groups, later agent via API) | 32 probe + 23 fit | stage A 24% / B 26% | probe 83 checks, later areas closed the gaps | The first map of what blocked real use. The fit eval (15/23) was not re-run after the later loops, so treat it as historical. |
| Authentication and sessions | 23 | 14 | 23 | Login, cookies, expiry, lockout, logout, password change. Expired sign-in sends you to the sign-in page. |
| Time zones and phone numbers | 37 | 14 | 37 | Every schedule carries a zone; phone numbers in common formats normalised, bad ones refused with clear messages. |
| Delivery status and failure isolation | 18 | 6 | 18 | One bad number cannot stop the rest; "sent" no longer means only "queued". |
| Restart safety | 15 | 6 | 15 | Crash or outage leaves no half-finished job; missed jobs are final; automatic WhatsApp reconnect from the saved session. |
| WhatsApp link health | 21 | 3 (14%) | 21 | A lost or unlinked device is noticed, reported in words, and recovered from. |
| History retention | 23 | 5 (22%) | 23 | Deleting a group or changing a contact no longer erases what was sent; a group with a live job cannot be deleted. |
| Agent API (scoped keys, owner approval) | 61 + 36 | n/a (new) | 61/61 + 36/36 | Keys are scoped and hashed, sends wait for approval, idempotency, delay floors, docs match the routes (`check_api_docs`). |
| Truthful status and resend | 36 | 24% | 36 | Jobs say "partly accepted" or "unconfirmed" honestly; resend picks only failed (optionally unconfirmed) recipients, never twice. |
| Hardening (dependencies, headers, cookies, proxy) | 47 | 43% | 47 | Critical and high advisories cleared (Next 16.5.1, six backend packages), security headers, cookie flags, nginx/uvicorn launch. |
| Security leftovers | 36 | 86% | 36 | Oversized numbers refused, short app secrets rejected, access log redacts keys and tokens. |
| Production readiness | 29 | 16% | 29 | Backup and restore with verification, CI, request ids, `/api/ready`, start-up config checks, update with backup and rollback. |
| Robustness | 25 | 72% | 25 | Locked or full storage gives 503 with Retry-After, result saves retry, a damaged database is caught at start. |
| Performance | 20 | 55% | 20 | Batched counts, indexes, adaptive polling; the history page stays fast at many jobs. |
| Privacy at rest | 19 | 28% | 19 | No full phone in audit or logs, export and erase, optional retention purge with secure delete, encrypted backups, owner-only file modes in code. |
| UI/UX (first pass) | 33 | 44% | 95% (30/33) | Send confirmation, time zone shown, delete confirmations, phone menu. |
| UX, accessibility, mobile (this loop) | 27 | 43% | 27/27 | Phone cards, target sizes, contrast in both themes, reduced motion, live regions, friendly 503, Privacy card, exact dashboard counts. |

Roughly 376 area checks plus the 83-check probe, the agent suites and the smoke suites. Every loop ended with no PASS-to-FAIL change.

## 3. The regression wall (last full run, commit 9f14ce5)

smoke_sending 22/22, smoke_phone_time pass, wa_health 21/21, restart 15/15, agent_api 61/61, agent_send 36/36, history 23/23, status_resend 36/36, hardening 47/47, security 36/36, production_readiness 29/29, robustness 25/25, performance 20/20, privacy 19/19, vitest 27/27, `tsc` clean, `check_api_docs` "API docs match the code". Anyone can re-run them: each has a `run_*_eval.sh old|new` (baseline versus working tree) in `docs/audit/watify-eval/`.

## 4. Kinds of evidence used

| Evidence | Where it was used |
|---|---|
| Black-box HTTP against a running throwaway backend | auth, API, sending, status, robustness, privacy, performance |
| Fault injection (slow sends, disk full, locked database, DB error with data, killed process, corrupt database) | robustness, restart, delivery, privacy |
| Real Chrome with axe-core and DOM measurements at 360 / 768 / 1280 px | UI/UX, accessibility, mobile |
| Static checks of code, scripts and docs (headers, file modes, install.sh, docs-vs-routes drift) | hardening, privacy, production readiness |
| Dependency audits (`npm audit`, backend advisories) | hardening |
| Unit tests (vitest for the frontend) | friendly errors, outcomes, time zones, API errors |

## 5. What is NOT validated

1. **`install.sh`, `update.sh`, the cron jobs and the GitHub CI workflow have never been executed**, only syntax-checked. File modes (0600/0700), the encrypted-backup cron and the update rollback are confirmed by reading code, not by running on Linux.
2. **Long-run behaviour:** no multi-hour soak, no real disk-full or clock-jump test, no real hang of the WhatsApp client.
3. **The real WhatsApp network.** Every send test used the fake layer. Ban risk, real delivery, real unlink events and rate behaviour at Meta's end are untested by design.
4. **Real devices and assistive technology:** no physical phone, no screen reader, no iOS Safari; the Connect page's QR pairing flow was not exercised; no 200% zoom or print checks. Axe finds only part of the accessibility problems.
5. **Penetration testing by someone else.** Security checks are ours; there has been no outside review.
6. **Fit eval (15/23)** has not been re-run since 2026-12-11.

## 6. Known small leftovers

Raw job status stays `failed` for partly accepted jobs (the `outcome` field is right); nginx trusts a client-sent `CF-Connecting-IP` for rate limiting when Cloudflare is not in front; health-check alerts repeat every 5 minutes while down; four contacts are stored as bare 10-digit numbers; backups sit on the same server and `.env` must be copied off-box.

## 7. Configuration that decides whether the validation holds in your live app

- `WATIFY_SESSION_ENCRYPTION_KEY` is **unset** in your live `backend/.env`, so the linked WhatsApp session is a readable file. The privacy loop's session checks pass on code paths; your live instance does not use them until the key is set.
- `WATIFY_RETENTION_DAYS` is off (keep everything) unless you set it.
- `WATIFY_BACKUP_PASSPHRASE` only matters on a server using the install script.

## 8. Recommended next validation steps

1. Run `install.sh` and `update.sh` once on a Linux staging server; confirm `stat` modes, the backup cron with a passphrase, the rollback, and one CI run on GitHub.
2. Set the session key in the live `.env` and confirm the session migrates and reconnects.
3. A supervised soak: a few days of normal use with the health check alerting, then review the logs.
4. A short manual accessibility pass with a real phone and a screen reader.
5. Optional: an outside security review before exposing it beyond your own use.
