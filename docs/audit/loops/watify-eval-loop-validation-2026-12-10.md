# Watify — Eval-Loop Validation Report

| | |
|---|---|
| **Date** | 2026-12-10 |
| **Target** | Watify 0.1.0 — `https://github.com/marketcalls/Watify`, commit `3002b3b` (main), cloned to `C:\Openalgo_v2\Watify` |
| **Mode** | Validation only. **No fix was applied to Watify.** Findings are listed with a suggested direction, not a patch. |
| **Environment** | Windows 11, Python 3.14.6 (uv-managed, project `.venv`), Node 24.19, `wars` 0.1.4, WhatsApp account linked by QR |
| **Harness** | `evals/` (this folder) — re-runnable, see §8 |

---

## 1. Verdict

Watify's **plumbing is sound**: authentication, CSRF, CORS, input caps, rate limits and scheduling persistence all behave as designed. Its **delivery reporting is not trustworthy**, and that is the part that matters for a notifier.

> **Do not rely on the History page or the `sent` status as proof of delivery.** In live use, a message WhatsApp rejected was recorded as `sent`, and one rejected message then caused every later send to fail until a restart.

Three findings are rated High. All three were reproduced against the live install, not only in an isolated test.

| Severity | Count | IDs |
|---|---|---|
| High | 3 | F-01, F-02, F-03 |
| Medium | 5 | F-04 – F-08 |
| Low | 6 | F-09 – F-14 |
| Info | 4 | F-15 – F-18 |

### Scorecard

| Eval | Result |
|---|---|
| Backend smoke scripts (3) | **3 / 3 pass** |
| Frontend type check (`tsc --noEmit`) | **pass** |
| Frontend unit tests (Vitest) | **9 / 9 pass** (1 file) |
| Frontend lint (Biome) | 4 warnings; 32 format errors, all CRLF line endings from this Windows checkout |
| API / behaviour probe (83 checks) | **68 pass, 13 fail, 2 not exercised** (after reclassifying 4 probe-script errors, §3) |
| Restart / persistence probe (3 scenarios) | 1 pass, 2 fail |
| Auth fail-open probe | 1 fail |
| Live-log review (real sends) | 2 High defects reproduced |
| Playwright e2e, `next build` | **not run** (see §7) |

---

## 2. Method and safety

An eval loop needs a fixed set of checks that are the same every run. This one has four layers:

1. **Existing checks** — the repo's own smoke scripts, `tsc`, Vitest, Biome.
2. **Black-box probe** — `probe.py`, 83 HTTP checks against a throwaway instance.
3. **Failure-injection probe** — `phase2.py` / `phase2.sh`: kill the server mid-job, restart, and restart after a long outage.
4. **Live evidence** — the real `backend.log` and History page from your own sends.

**Isolation.** Every backend check ran against a separate instance on port `18765` with its own scratch databases and its own secret. The smoke scripts import the app's real database engine and would have written a `smoke` group into your live `app.db`, so they were run with `WATIFY_APP_DB` pointed at a scratch file. I confirmed afterwards that your live database holds only `Test_1`, `Test_2` and `test_3`.

The throwaway instance never called `/api/wa/connect`, so it never contacted WhatsApp. Port `8765` is used by OpenAlgo's WebSocket proxy, so the first attempt to use it failed to bind and was moved. Your live Watify (`8000` / `3000`) was not modified. The only change to the Watify folder is a one-line `frontend/package-lock.json` edit (`"dev": true` removed) made by `npm install` during the earlier setup, not by this validation.

---

## 3. Probe results

Raw run: 66 pass, 17 fail. Four of those were mistakes in the probe, not in Watify:

| Check | Raw | Reclassified | Reason |
|---|---|---|---|
| W-01 | fail | **pass** | Probe used `/api/whatsapp/*`; the real prefix is `/api/wa/*`. Rerun returns `200 disconnected`. |
| W-02, W-03 | fail | **not exercised** | After the prefix and field-name fix, the endpoint answers `409 not_ready` before it validates the phone. Phone validation on this endpoint needs a connected session. |
| J-19 | fail | **pass** | Expectation was wrong. Deleting a group cancels its scheduler entries and cascades its jobs (`routers/groups.py:136-161`). |

### By area

| Area | Pass | Fail |
|---|---|---|
| Auth (register, login, JWT, lockout) | 18 | 1 (F-08) |
| CSRF and CORS | 7 | 0 |
| Groups, caps, bulk upload | 13 | 0 |
| Contacts / phone validation | 7 | 6 (F-03, F-11) |
| Jobs and scheduling | 17 | 2 (F-07, F-13 cosmetic) |
| Exposure (docs, headers) | 3 | 4 (F-09, F-10) |
| Rate limit, health | 2 | 0 |

### Controls that passed

- First `/register` claims the only admin slot; later attempts get `409 registration_closed`.
- Password minimum of 12 characters is enforced (11 rejected, 12 accepted).
- JWT `alg=none` forgery, wrong-key signature, expired and garbage cookies are all rejected (`401`).
- JWT payload carries only `sub`, `typ`, `iat`, `exp`. Cookies are `HttpOnly; SameSite=Lax`.
- Wrong password and unknown user return an identical response (no user enumeration).
- State-changing requests without `X-Requested-With` or a matching `Origin` get `403 csrf_required`. A foreign `Origin` is refused.
- CORS preflight from a foreign origin gets no `Access-Control-Allow-Origin`; from `localhost:3000` it is allowed with credentials.
- Group cap of 20 holds (`409 group_full`); bulk is all-or-nothing, caps at 20 rows, skips duplicates.
- Malformed JSON and a 5 MB body return `422`, not `500`.
- Send validation: empty or 4097-char message, `min > max` delay, past schedule, unknown or empty group are all rejected.
- Send hard cap of 5 per minute returns `429`.
- A send while WhatsApp is disconnected is reported `failed` with `wa_not_ready:disconnected` (correct).
- Phone numbers are masked in job detail (`91XXXXXX0001`) and **absent from the live backend log** (0 matches for any 10+ digit run).
- Persistence: a job scheduled before a ~60 s outage fired after restart.
- Scheduler entries are removed when a group is deleted.

---

## 4. Findings

Severity reflects impact on a notification tool used for trading alerts. "Evidence" is what was observed, not inferred.

### F-01 — `sent` means "queued", not "delivered"  ·  HIGH

**What happens.** `sender.py:100-102` calls `WaSingleton.send_to()` and immediately records `AttemptStatus.sent`. `send_to` only does `cls._cmd_q.put(("send_to", ...))` (`whatsapp.py:599-600`). The real send runs later on a worker thread (`whatsapp.py:567-572`), and a failure there is written to the log and never reaches the attempt row.

**Evidence (live).** Job #6 shows `completed 1/1`, contact `sent`, at 12:37:31 IST. The log at 12:37:32 shows `RuntimeError: send_text failed: ... code=400, text='bad-request'`. No message arrived. Job #1 shows `1/2 (1 failed)` for the same reason.

**Impact.** The History page overstates delivery. A real failure is only visible in a log file.

**Suggested direction (not applied).** Make the worker report the result back to the attempt (wait on a future or write the outcome), and add an unknown/queued state distinct from sent.

### F-02 — One failed send disables all later sends  ·  HIGH

**What happens.** Any exception in the worker sets the whole client state to `error` (`whatsapp.py:570-572`). The sender then refuses every send unless the state is `ready` (`sender.py:93-96`). Nothing moves the state back to `ready`.

**Evidence (live).** After the `bad-request` at 11:33:47, job #2 (3 contacts) failed all three with `wa_not_ready:error`. The state stayed `error` until the backend restart at 12:10:35. The same chain recurred at 12:12:16: jobs #4 and #5 failed instantly, including a send to your own number.

**Impact.** A single bad recipient silently takes the service down until someone restarts it.

**Suggested direction.** Treat a per-recipient send error as that attempt's failure only; reserve `error` for connection-level failures and add recovery.

### F-03 — Phone validation accepts numbers WhatsApp cannot route  ·  HIGH

**What happens.** `jid.normalize_phone` only strips non-digits and checks length 6–15. It does not require a country code. The column is named `phone_e164` but holds whatever digits were typed. The UI hint says "digits + optional country code" (`groups/page.tsx:177`).

| Probe | Input | Result |
|---|---|---|
| P-03 | `9876543210` (10 digits, no country code) | **accepted** |
| P-08 | `09876543210` (national leading zero) | accepted |
| P-11 | `123456` (6 digits) | accepted |
| P-09 | fullwidth digits `９８７６…` | accepted, **stored as non-ASCII** |
| P-10 | Arabic-Indic digits `٩٨٧٦…` | accepted, **stored as non-ASCII** |
| P-01 | `+91 98765 43210` | accepted, stored `919876543210` (correct) |
| P-04 / 05 / 06 / 07 | `12345`, `abc`, `+++`, 16 digits | rejected (correct) |

**Evidence (live).** All four stored contacts in your install are 10-digit numbers with no country code. WhatsApp answered `400 bad-request` every time. This is the trigger for F-01 and F-02.

**Suggested direction.** Require a country code (or a default region), reject leading `0`, restrict to ASCII digits (`re.ASCII` or `isascii()`), and raise `MIN_DIGITS`.

### F-04 — Authentication is disabled when the secret is empty  ·  MEDIUM

When `WATIFY_APP_SECRET` is empty, `AuthMiddleware` lets every `/api/*` request through (`auth_middleware.py`, bypass 2). **Verified:** on a throwaway instance with no secret, an unauthenticated `POST /api/groups` returned `201`, and `GET /api/groups` returned `200`. Only a WARN line is logged. `register` correctly answers `503 auth_not_configured`, so the owner is told, but the data API stays open, including `/api/send` and `/api/wa/test/*`.
`install.sh` generates the secret, and `.env.example` ships it commented out, so a manual install that skips it is exposed.

### F-05 — Scheduled jobs missed by more than 5 minutes are silently lost  ·  MEDIUM

`misfire_grace_time=300` (`routers/jobs.py`). **Verified:** a job scheduled while the server was down for ~340 s logged `Run time of job ... was missed by 0:05:15`, was removed from the scheduler store (`apscheduler_jobs` empty), and its row stays **`scheduled` forever** with no `started_at`. Nothing tells the user it never ran.

### F-06 — A job interrupted by a restart stays `running` forever  ·  MEDIUM

**Verified:** a job killed mid-flight was still `running` after restart, with every attempt `pending` and no `finished_at`. There is no startup reconciliation. These rows also count as in progress on the dashboard.

### F-07 — "One message at a time per group" is not enforced  ·  MEDIUM

The README states it; `sender.py` has no per-group lock. **Verified (J-16):** two jobs on the same group were `running` at the same time. Interleaved sends to the same recipients defeat the randomised-delay design the README describes as the anti-ban measure.

### F-08 — Logout does not invalidate the access token  ·  MEDIUM → LOW in practice

**Verified (A-17):** after `/api/auth/logout`, the old `watify_session` cookie still returned `200`. Access tokens are stateless and live 15 minutes (`jwt_access_minutes`). Refresh tokens are revoked by rotating `user.refresh_secret`, so the exposure is limited to that 15-minute window.

### F-09 — API docs are public  ·  LOW

`/docs`, `/redoc` and `/openapi.json` return `200` without a session (`S-OPE`, `S-DOC`, `S-RED`). The auth gate only covers paths under `/api`. This discloses the full API surface.

### F-10 — Backend sends no security headers  ·  LOW (informational in production)

`X-Content-Type-Options`, `X-Frame-Options`, HSTS and CSP are absent on direct backend responses. `install.sh` adds them in nginx, so this matters for dev or direct access only. The Next.js frontend was not header-checked.

### F-11 — Duplicate number in one group is allowed  ·  LOW

Single add accepts the same number twice (G-07) while bulk skips duplicates. The contact is then messaged twice per job.

### F-12 — Login form can leak the password into the URL  ·  LOW

`login/page.tsx:91` and `register/page.tsx:91` use `<form onSubmit=...>` with no `method`. If the form is submitted before the JavaScript has loaded, the browser sends a native GET with the fields in the query string. **Reproduced in your session:** `/login?username=...&password=...`. The password lands in browser history. The login endpoint correctly refuses GET (`405`).

### F-13 — Cosmetic state and display issues  ·  LOW

- A mid-flight cancel leaves the remaining attempts `pending` forever (J-18).
- **Timestamps** are returned without a zone (`2026-12-10T08:26:05.545076`) and the History page shows UTC with no label. Your 12:14:51 IST send displays as `6:44:51 AM`. The Send page itself converts schedules to UTC correctly (`toISOString()`), so scheduling is right.

### F-14 — Login lockout and rate limit are keyed on one address behind nginx  ·  LOW (static analysis)

The limiter uses `get_remote_address`. `install.sh` runs uvicorn on a Unix socket with no `--proxy-headers`, so all clients likely share one key, and five failed logins from anyone could lock the owner out for 15 minutes. Lockout itself works (A-18, A-19) but the probe **cannot separate it from the 5/min limiter**, and the production topology was **not executed**. Treat as unconfirmed.

### Info

- **F-15 — Plaintext session by default.** Without `WATIFY_SESSION_ENCRYPTION_KEY`, the WhatsApp session sits unencrypted in `backend/whatsapp.db` (your install is in this mode). Documented in the README.
- **F-16 — QR regenerated after pairing succeeded.** The log shows five `on_qr` events at 20 s intervals after `is_connected()==True` (11:30:55–11:32:09). Cosmetic.
- **F-17 — Phone validation on `/api/wa/test/to` not verifiable while disconnected** (`409 not_ready` is returned first).
- **F-18 — Group names are case-sensitive** (`Alpha` and `alpha` both allowed) and HTML in names is stored verbatim; the frontend has no XSS sinks (the only `dangerouslySetInnerHTML` is a static theme script).

---

## 5. Lint and static results

| Tool | Result |
|---|---|
| `tsc --noEmit` | 0 errors |
| Vitest | 9 / 9 pass (`safeNextPath.test.ts`) |
| Biome | 4 warnings: `useExhaustiveDependencies` at `app/connect/page.tsx:42`; `noUnusedVariables` at `app/page.tsx:102` (+2 related). 32 "errors" are all formatting, from CRLF on this checkout (`autocrlf=true`); not a code defect. |
| Smoke: `smoke_db`, `smoke_crypto`, `smoke_auth` | all pass (hashing, register-once lock, timing-padded unknown-user check, Fernet round trip, wrong-key rejection) |

---

## 6. Test-coverage gap (the eval loop itself)

The README says Watify was "built by a multi-agent loop" with a ticket trail in `docs/.support/`. The repository does **not** contain the checks that loop would need to re-run:

- Backend: **no automated test suite** — three smoke scripts that need a manual run, and which write to the live database by default.
- Frontend: one unit-test file (9 tests, all for `safeNextPath`) and one e2e spec (`e2e/hero.spec.ts`).
- Nothing covers sending, scheduling, phone validation, or the WhatsApp state machine, which is where all three High findings sit.

The probe in this folder covers part of that gap.

---

## 7. Not tested

- **Real delivery** to WhatsApp (a live `ready` state with a valid, country-coded number). The `ready` → delivered path was not exercised by the probe; F-01 and F-02 come from your real sends.
- **Playwright e2e** (needs browser install) and **`next build`** (would overwrite the `.next` directory your running dev server uses).
- **Production topology**: nginx, TLS, the unix socket, systemd (F-14, F-10 production behaviour).
- **Frontend visual behaviour** beyond what your screenshots showed.
- **Session encryption in use** (smoke test covers the crypto only; a live encrypted session was not set up).
- Refresh-token rotation and reuse, and concurrent logins.

---

## 8. Reproducing

Files in `evals/`:

| File | Purpose |
|---|---|
| `probe.py` | 83 HTTP checks. `python -X utf8 -I probe.py <port> <out.json>` from `Watify/backend` using its `.venv` python. Needs a **fresh** instance (it registers the admin). Takes ~6 min (waits out rate-limit windows). |
| `probe_results.json`, `probe_run.out` | Raw results from this run. |
| `phase2.py`, `phase2.sh` | Kill-mid-job and long-outage scenarios (~8 min). Stops and starts the instance on port `18765`. |
| `phase2_run.out` | Output of this run. |
| `wa_probe.py` | `/api/wa/*` checks (after the corrections in §3). |

Run the probe only against a throwaway instance with its own `WATIFY_APP_DB`, `WATIFY_WHATSAPP_DB`, `WATIFY_LOG_FILE` and `WATIFY_APP_SECRET`. Never point it at a live instance. Note `-I` makes Python ignore `PYTHONUTF8`; use `-X utf8`.

---

## 9. Relevance for OpenAlgo

If Watify is used to send order or alert notifications from OpenAlgo, F-01 and F-02 apply directly: a trade alert could be marked delivered when it was not, and one bad recipient could stop all later alerts. Until those are addressed, any integration should treat the WhatsApp log, not the Watify status, as the source of truth, and should only send to numbers stored with the full country code.
