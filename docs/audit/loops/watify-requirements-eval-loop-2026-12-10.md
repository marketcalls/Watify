# Watify — Requirements-Based Eval Loop

| | |
|---|---|
| **Date** | 2026-12-10 |
| **Target** | Watify 0.1.0, commit `3002b3b`, `C:\Openalgo_v2\Watify` |
| **Use case evaluated** | Sending WhatsApp promotions and timing details for bootcamps, meetups and webinars. Next stage: a Grok bot with agents that send, track and report. |
| **Mode** | Validation only. **Nothing in Watify was changed or fixed** when sections 1–8 were measured. |
| **Update 2026-12-11** | The auth area was then fixed on branch `auth_eval_loop` (see `watify-auth-eval-loop-2026-12-10.md`). **Section 9 (new)** adds security, production-grade and robustness ratings, measured before and after that fix. Sections 1–8 are left as originally written; where the fix changed a result it is marked "updated". |
| **Relation to the first report** | `watify-eval-loop-validation-2026-12-10.md` was a general quality audit. This report replaces its last section ("Relevance for OpenAlgo"), which assumed the wrong use case. Its findings are reused here where they matter, marked "carried". |

---

## 1. What this report is

An **eval loop** is a fixed list of checks, run the same way every time, that produces a score. You change something, run it again, and see whether the score moved and whether anything that used to pass now fails.

This report starts from what you actually do with Watify, writes that down as requirements, tests each one, and scores two stages:

| Stage | Who operates Watify | What has to be true |
|---|---|---|
| **A. Today** | You or a team member, from the website | Promotions reach the right people, at the right time, once, and you can trust the status page |
| **B. Next** | A Grok bot and agents, through the API | Everything in A, plus a bot can log in, schedule safely, read reports and cope with errors without a person watching |

**Assumptions I made (please correct any that are wrong).** Audiences of 100–300 people per event. Phone numbers come from sign-up sheets, usually as 10-digit Indian numbers. Messages contain dates and times in IST. Nobody sends from a second number. The bot would call Watify's API directly.

---

## 2. Verdict

> **Watify is not ready for either stage yet.** Stage A scores **24%** and stage B **26%**. The failures are concentrated in a few places, and the same five gaps block both stages.

| | Stage A (today) | Stage B (agents) |
|---|---|---|
| Weighted score | **24%** | **26%** |
| Must-have checks passed | 2.5 of 12 | 4.0 of 20 |
| Should-have | 4.5 of 15 | 5.5 of 15 |
| Could-have | 0 of 3 | 1 of 2 |

Scoring: Must = 3 points, Should = 2, Could = 1. PASS counts fully, PARTIAL counts half, FAIL counts zero. This weighting is my judgement, not a standard; change the weights and the scores move, but the must-have failures below do not.

> **Updated after the auth fix:** stage A **27%**, stage B **33%**. Only G-01 changed (FAIL to PASS: the bot can now authenticate with a key). Must-have failures: stage A 9, stage B 13 (was 15). The five gaps below are unchanged. See section 9 for the security, production and robustness ratings.

### The five gaps that block both stages

| # | Gap | What it means for a bootcamp promotion |
|---|---|---|
| 1 | **A 10-digit number is accepted, then silently fails** (A-05) | Sign-up sheets hold numbers without `+91`. Watify stores them, WhatsApp rejects them, and nobody is told. |
| 2 | **The status page says `sent` for messages that were only queued** (D-01) | You think 300 people were reached. Some were not, and the page cannot tell you. |
| 3 | **One bad number stops every later send** (X-01) | A single typo in the list can end a 300-person broadcast partway through. |
| 4 | **A time typed without a zone fires 5.5 hours late** (S-01) | "Webinar at 19:00" written as `19:00` without `+05:30` goes out at 12:30 AM IST the next day. |
| 5 | **A retried request sends the whole campaign twice** (S-04) | A double-click, or a bot that retries after a timeout, messages everyone two times. |

Five more must-haves also fail: nothing handles "STOP" replies (C-01), nothing warns when the number gets disconnected (C-04), there is no daily volume ceiling (C-02), a restart can lose or freeze jobs (X-02), and the bot has no way to log in with a key (G-01).

---

## 3. The eval loop

```
 1. Requirements (this report, section 4)       <- you confirm or edit
        |
 2. Probe: run the checks on a throwaway copy   <- probe2.py, tz_probe.py
        |
 3. Score: PASS / PARTIAL / FAIL per check, weighted per stage
        |
 4. Gate: stage passes only if every Must is PASS and score >= target
        |
 5. Change one thing, go back to step 2, compare with the last run
```

### Gates (exit criteria)

| Stage | Every Must must be... | Score target |
|---|---|---|
| A. Today | PASS (currently 9 failing) | 85% |
| B. Agents | PASS (currently 15 failing) | 90% |

A stage is ready only when **both** hold. A high score does not excuse a failed Must.

### Rules for running it

- **Always on a throwaway instance** with its own database, port and secret. The probe creates groups, seeds thousands of rows and fires failures on purpose.
- **Run the same set after every change.** The checks do not change between runs; only the code does. A check that passed last time and fails now is a regression.
- **Keep every run's output** (`req_results.json`) so scores can be compared over time.
- **Real delivery is a separate manual step** (section 8). The probe never talks to WhatsApp.

---

## 4. Results by requirement

Priority columns show **M**ust, **S**hould or **C**ould for each stage. A dash means not applicable.

### Audience: who gets the message

| ID | Requirement | A | B | Result | Evidence |
|---|---|---|---|---|---|
| A-01 | A whole bootcamp batch (100–300) fits in one group | M | S | PARTIAL | Works with 300 contacts, 15 bulk calls in 0.6 s, but only because this test set `WATIFY_GROUP_MAX_CONTACTS=300`. The default and the README say **20**. Bulk upload is fixed at 20 rows per request. |
| A-02 | The group size limit is enforced | S | S | PASS | The 301st contact was refused with `group_full`, max 300. |
| A-03 | People can be tagged or segmented (batch, city, interest) | C | S | FAIL | A contact is name and phone only. Segments mean separate groups. |
| A-04 | One campaign can target several groups | S | S | FAIL | `group_id` is a single number. A person in two groups is messaged twice. |
| A-05 | An uploaded attendee list is checked so every number can be reached | M | M | FAIL | `9876543210` and `09876543211` were both accepted. They fail later at WhatsApp. |

### Message: what is sent

| ID | Requirement | A | B | Result | Evidence |
|---|---|---|---|---|---|
| M-01 | Emoji, Tamil text, line breaks and links survive | M | M | PASS | A message with an emoji, Tamil text, a link with `&` and a line break came back byte-for-byte identical. |
| M-02 | Each recipient can be greeted by name or event | S | S | FAIL | No personalisation field. `{name}` would reach every student as the literal text `{name}`. |
| M-03 | A poster, brochure or PDF can be sent | S | C | FAIL | The send request has no image or document field. Text only. |

### Scheduling: when it goes out

| ID | Requirement | A | B | Result | Evidence |
|---|---|---|---|---|---|
| S-01 | A time with no zone fires at the intended IST moment, or is refused | M | M | FAIL | Intended 19:00 IST. Scheduler `next_run_time` was **19:00 UTC = 00:30 IST next day**, 5.5 hours late. Accepted without a warning. |
| S-02 | A time with `+05:30` fires correctly and is reported consistently | S | M | PARTIAL | It fires correctly at 13:30 UTC (19:00 IST). But the API returns `scheduled_at=2026-12-13T19:00:00`: the offset is dropped and no zone is shown, while `started_at` and `finished_at` on the same job are UTC. A campaign can read "scheduled 19:00, started 13:30". |
| S-03 | A reminder series (1 day, 1 hour, 10 minutes before) can be set up | S | S | FAIL | One-time schedules only. Each reminder is a separate job, and each counts against the 5 per minute job-creation limit. |
| S-04 | A retried request does not double-message the audience | M | M | FAIL | The identical request twice produced two jobs (ids 5 and 6). |
| S-05 | A far-future event can be scheduled | S | C | PASS | 400 days ahead was accepted. |
| S-06 | A batch finishes soon enough for "starts in 1 hour" messages | S | S | PARTIAL | Computed from the code's random delay: 20 people take about 5.5 min, 100 take 27.5 min, **300 take 82.5 min** at the default 3–30 s. At a fixed 3 s: 15 min for 300. This is arithmetic from the code, not a timed run. |

### Delivery and reporting: what happened

| ID | Requirement | A | B | Result | Evidence |
|---|---|---|---|---|---|
| D-01 | Status separates queued, sent, delivered, read, failed, and is truthful | M | M | FAIL | Only `pending`, `sent`, `failed` exist. `sent` is written when the message is queued, not when WhatsApp accepts it (carried from the first report, F-01). |
| D-02 | Reports can be filtered by date, group and status, and paged | C | M | FAIL | `/api/jobs` has no query parameters and returns every job. |
| D-03 | The bot can poll campaign status cheaply as history grows | C | M | FAIL | With 2,000 jobs of 20 recipients each, `GET /api/jobs` took **2.74 s** (median of 3) and returned 0.69 MB. It runs four count queries per job. Cost grows with every campaign ever sent. |
| D-04 | "Who has not received it?" is answerable per campaign | S | S | PASS | The job detail lists every recipient's status. Phones are masked, names are shown. |
| D-05 | A report can be exported or summarised | S | M | FAIL | No export, summary or CSV endpoint. Only list and detail. |
| D-06 | Campaign history survives tidying up groups | S | M | FAIL | Deleting a group deleted its jobs: reading one afterwards returned 404. |

### Safety and compliance

| ID | Requirement | A | B | Result | Evidence |
|---|---|---|---|---|---|
| C-01 | A recipient who replies STOP is left out of later sends | M | M | FAIL | Incoming messages are not stored or acted on. `on_message` only learns your own number (`whatsapp.py:458-484`). |
| C-02 | Daily volume has a hard ceiling to protect the number | M | S | FAIL | The 100-per-24-hours figure is a dashboard banner (`SoftCapBanner.tsx`). The API limit is 5 job creations per minute, counted per job, not per message. |
| C-03 | Consent is recorded (source, date, opted in) | S | S | FAIL | A contact has no consent fields. |
| C-04 | You are told when the WhatsApp link drops or the number is flagged | M | M | FAIL | There is no handler for disconnect or logout; state only changes on connect, QR and pair callbacks. A lost link appears later as failed sends. (Found by reading the code; not triggered live.) |
| C-05 | One health call shows whether sending will work | S | S | PARTIAL | `/api/health` covers the API and database only. WhatsApp state needs a separate logged-in call. |

### Agent integration: the Grok bot

| ID | Requirement | A | B | Result | Evidence |
|---|---|---|---|---|---|
| G-01 | The bot authenticates with a long-lived key | - | M | FAIL | `X-API-Key` and `Authorization: Bearer` both returned **401**. `WATIFY_API_KEY` is generated and has a compare function, but no middleware uses it. The settings comment says "for future programmatic clients". |
| G-02 | A scripted client can keep a session alive | - | M | PARTIAL | Login, refresh and call all returned 200. But the bot must store cookies, send `X-Requested-With` on every write, and refresh every 15 minutes (access cookie lifetime 900 s). Login is limited to 5 per minute. |
| G-03 | Every failure has one machine-readable shape | - | S | PARTIAL | 401, 403, 404 and 409 all carry an `error` code. Validation errors (422) use a different list shape with no `error` field. |
| G-04 | Tool definitions can be generated for the bot | - | S | PASS | OpenAPI lists 25 operations with schemas. (It is also public without login, F-09 in the first report.) |
| G-05 | The bot is told when something happens, without polling | - | S | FAIL | No webhook, event or stream endpoint. |
| G-06 | The bot can back off correctly when limited | - | S | PARTIAL | `429` carries `Retry-After`, but it is a fixed 60 and there are no `X-RateLimit-*` headers. |
| G-07 | Two agents acting at once cannot corrupt data | - | M | PASS | 8 parallel creates of one group name gave one 201 and seven 409. |

---

## 5. Carried from the first validation

These were measured earlier on a throwaway or on your live install and are still true. Details are in `watify-eval-loop-validation-2026-12-10.md`.

| ID | Requirement | A | B | Result | Evidence |
|---|---|---|---|---|---|
| X-01 | One bad recipient must not stop later sends | M | M | FAIL | On your live install, one `bad-request` put the client in an `error` state and every later send failed until a restart (F-02). |
| X-02 | A restart does not lose or freeze jobs | M | M | FAIL | A job missed by more than 5 minutes was dropped and stayed `scheduled` forever. A job killed mid-run stayed `running` forever (F-05, F-06). |
| X-03 | Campaigns do not overlap on one audience | S | M | FAIL | Two jobs on the same group ran at the same time (F-07). Matters most once several agents can start campaigns. |
| X-04 | Login, CSRF, token forgery and lockout work | M | M | PASS | 18 auth checks and 7 CSRF/CORS checks passed. |
| X-05 | The API refuses to run without a secret | S | M | FAIL | With `WATIFY_APP_SECRET` empty, an unauthenticated request created a group (F-04). |

---

## 6. What this means in practice

Four plausible days, using only what was measured above.

1. **Webinar reminder to 300 people.** You upload the sign-up sheet. All 300 numbers are accepted (A-05). You must have raised `WATIFY_GROUP_MAX_CONTACTS` first (A-01). The send takes about 80 minutes (S-06). The history shows `completed 300/300`, but the 10-digit numbers failed at WhatsApp and the page cannot say so (D-01). One bad number partway through stops all the rest (X-01).
2. **"Webinar tonight at 7 PM IST" scheduled by a bot.** If the bot writes `19:00` without `+05:30`, the message goes at 12:30 AM (S-01). Even when it is right, the API reports `19:00` beside UTC start times (S-02).
3. **The bot's request times out and retries.** The group is messaged twice (S-04). If you use two groups for two segments and a person is in both, they are messaged twice again (A-04).
4. **A student replies STOP.** Nothing records it, so they receive the next promotion (C-01). Past a point WhatsApp may flag the number, and nothing in Watify warns you (C-02, C-04).

### Safe operating rules until these are addressed

These are working rules, not code changes.

- Store every number with the full country code (`+91…`) before uploading.
- Always include `+05:30` in a schedule time. Never send a time without a zone.
- Check `backend.log` after every campaign. It is the only place real failures appear.
- Keep each group under about 20 people, or raise the limit deliberately and expect long send times.
- Do not retry a send without first checking the history for the job.
- Keep one campaign running at a time.
- A bot should not be given the admin password. *(Updated: key-based access now exists on branch `auth_eval_loop`; give the bot `WATIFY_API_KEY`, never the admin login. The key reaches the whole data API, including WhatsApp unlink.)*

---

## 7. Gaps in this evaluation

- **Real delivery was not tested.** The probe never contacted WhatsApp. Whether a correctly formatted number is delivered, and how fast, needs a manual run with a few real numbers.
- **The Grok bot was not available.** Stage B is judged on the API's behaviour, not on a real bot's calls.
- **Disconnect and ban behaviour (C-04) comes from reading the code.** It was not triggered.
- **WhatsApp's own thresholds are unknown.** The 100-per-24-hours figure is Watify's own hint, not a verified WhatsApp limit.
- **Opt-out and consent (C-01, C-03)** are requirements I proposed for promotional broadcasts. Confirm them against your own policy and the rules that apply to you.
- **Scores depend on my weights and on the assumptions in section 1.**
- **Timing figures** in S-06 are computed. D-03's timing is from a seeded copy of 2,000 jobs, on one machine.

---

## 8. Running it again

Files are in `evals/`.

| File | Purpose |
|---|---|
| `probe2.py` | The 32 requirement checks. Needs a **fresh** instance started with `WATIFY_GROUP_MAX_CONTACTS=300`. `python -X utf8 -I probe2.py <port> <scratch-db-path> <out.json>`. About 2 minutes. |
| `tz_probe.py` | Reads the scheduler's real fire time for a no-zone and a `+05:30` schedule (S-01, S-02). |
| `req_results.json`, `req_run.out` | This run's output. S-01 and S-02 were corrected from the `tz_probe.py` result. |
| `probe.py`, `phase2.py`, `wa_probe.py`, `nosecret_probe.sh` | The first validation's checks, still valid for the carried items. |
| `prod_eval.py`, `run_prod_eval.sh` | Section 9: 38 security, production and robustness checks, including a forced kill and restart. `bash run_prod_eval.sh <label>` (set `BACKEND_DIR` to run against another copy of the code; set `SCRATCH_DIR` to a folder that contains these scripts). About 3 minutes. |
| `rate.py` | Turns the result files into the section 9 ratings. `python rate.py <folder holding the json files>`. |
| `prod_before_p1/p2.json`, `prod_baseline_p1/p2.json` | Section 9 results on the pre-fix code and on the fixed code. |
| `auth_eval.py`, `run_auth_eval.sh`, `auth_baseline.json`, `auth_after1.json` | The 23 auth checks (auth report). |

Run only against a throwaway instance with its own database. Never point it at your live Watify.

**To add a real-delivery step (suggested next):** with the live instance linked, send one message to three numbers you control (one with `+91`, one without, one invalid), then compare what the History page says with what each phone received. That is the check that turns D-01 and A-05 from "FAIL by design" into measured delivery.

---

## 9. Security, production-grade and robustness rating

*Added 2026-12-11, before any further fix pass. Measured on throwaway instances, the pre-fix code (taken from git) and the fixed code, with the same checks each time.*

### 9.1 How it was rated

| Dimension | What it asks | Checks |
|---|---|---|
| **Security** | Can an outsider, a leaked key or a bad input get in, read, change or learn something they should not? | 23 auth checks + 18 scored hardening checks (`SEC-*`; `SEC-03` is unverified and not scored) |
| **Production-grade** | Could this run unattended on a server, be upgraded, diagnosed and recovered? | 12 checks (`PRD-*`) |
| **Robustness** | Does it keep working, and stay correct, under bad input, parallel use, crashes and partial failure? | 7 new checks (`ROB-*`) + 10 carried from the earlier probes |

Same weights as before (Must 3, Should 2, Could 1; PASS 1, PARTIAL 0.5, FAIL 0). Bands: **90+ production-ready, 75–89 near, 50–74 needs work, under 50 not ready.** One extra rule: **any failed Must-have caps the band at "needs work"**, however high the percentage. A system that is 89% right and has one open door is not "near". The tiers and weights are my judgement for a single-operator promotion tool that is about to get bot access.

### 9.2 The ratings

| Dimension | Before auth fix | After auth fix | Must-haves still failing |
|---|---|---|---|
| **Security** (auth + hardening) | 69%, needs work | **89%, needs work (capped)** | 1: dependencies (`SEC-14`) |
| &nbsp;&nbsp;of which authentication | 66%, needs work | **100%, production-ready** | 0 |
| &nbsp;&nbsp;of which hardening and exposure | 74%, needs work | 74%, needs work | 1: `SEC-14` |
| **Production-grade** | 44%, **not ready** | **56%, needs work** | 1: no backend tests or CI (`PRD-02`) |
| **Robustness** | 50%, needs work | **50%, needs work** | 3: `F-02`, `F-05`, `F-06` |

**Overall: not production-grade yet.** The auth fix moved security from 69% to 89% and production-grade from 44% to 56%. It did nothing for robustness, which is where the next fix pass should go, because that is where the delivery problems are.

### 9.3 Security

| ID | Result | Finding |
|---|---|---|
| `SEC-14` | **FAIL (Must)** | `npm audit` on the shipped frontend: **1 critical (Next.js 16.2.6, direct), 4 high, 1 moderate.** The critical one is a middleware/proxy bypass. Watify has no Next.js middleware or proxy file and its auth lives in the backend, so that specific path looks unreachable, but I did not prove it. The highs are image-library and build-time packages. Upgrading is a small, routine change. **Python dependencies were not scanned** (the scanning tool download was blocked). |
| `SEC-01` | FAIL | The backend sends **none** of the four basic security headers. The production installer adds three of them at nginx; opening the backend directly, or any non-nginx deployment, has none. CSP is missing everywhere. |
| `SEC-08` | FAIL | `/docs` and `/openapi.json` are public. Left that way on purpose for building the bot; it is still an exposure on a public server. |
| `SEC-11` | FAIL | 150 reads in 2.5 s: no throttling. Only login, register and send are rate-limited. A leaked API key can read or hammer everything at full speed. |
| `SEC-18` | FAIL | One shared key, whole-API access, no log of which caller used it, no rotation but editing `.env`. |
| `SEC-03` | **UNVERIFIED** | Whether the session cookie is marked `Secure` behind nginx on a unix socket. The code sets it only when the request scheme is `https`. Over TCP with `X-Forwarded-Proto: https` it works (`SEC-03a` passes); the unix-socket path needs a Linux host to check. Not scored. |
| PASS | | CORS locked to one origin with credentials (`SEC-02`); SQL-injection strings stored as text and the tables survived (`SEC-04`); error pages leak no paths, traces or SQL (`SEC-06`); 3 MB body refused (`SEC-07`); weak password refused (`SEC-09`); **no password or token in the log** (`SEC-10`); 15-minute access token (`SEC-12`); traversal and TRACE refused (`SEC-13`); secrets and WhatsApp session git-ignored (`SEC-15`); nginx adds HSTS, frame and nosniff (`SEC-16`); WhatsApp session encrypted at rest, presence only (`SEC-17`). |

### 9.4 Production-grade

| ID | Result | Finding |
|---|---|---|
| `PRD-02` | **FAIL (Must)** | **No backend tests and no CI.** Only manual smoke scripts. The frontend has two test files. Nothing stops a change from breaking sending without anyone noticing. This is why the eval loop in this folder exists. |
| `PRD-03` | FAIL | **No schema migrations.** The database schema is created at startup. A future column change has no upgrade path for an existing install (your jobs and group data). |
| `PRD-01` | FAIL | `/api/health` is liveness only. It does not report the database, the scheduler or the WhatsApp link. |
| `PRD-07` | FAIL | Logs are plain lines with no request id, so tracing one failed send means reading around timestamps. |
| `PRD-08` | FAIL | No metrics, alerts or notifications. A disconnected WhatsApp number or a failed campaign makes no noise (same gap as requirement `C-04`). |
| `PRD-12` | FAIL (Could) | One process, one WhatsApp account, no failover, by design. Fine for one operator; a ceiling for "agents at scale". |
| `PRD-11` | PASS (updated) | A server with no secret now refuses to serve (503). It failed on the old code. |
| PASS | | Backup location defined in the installer, presence only, **restore never rehearsed** (`PRD-04`); systemd with `Restart=always`, non-root user (`PRD-05`); log rotation and phone redaction (`PRD-06`); lock files for both stacks (`PRD-09`); README covers install, config, update (`PRD-10`). |

### 9.5 Robustness

| ID | Result | Finding |
|---|---|---|
| `F-02` | **FAIL (Must), carried** | One failed send puts the WhatsApp client into an `error` state and blocks later sends until restart. |
| `F-05` | **FAIL (Must), carried** | A job whose time passed by more than 5 minutes (for example, the server was down) is dropped silently. |
| `F-06` | **FAIL (Must), carried** | A job interrupted by a restart stays `running` forever. |
| `ROB-01` | FAIL (Should), **new** | Of 107 malformed requests, 103 were handled and **4 returned a server error**: any id larger than 2^63 (for example `GET /api/groups/99999999999999999999`, and the same on `DELETE` and on jobs) hits an `OverflowError` inside SQLite and answers 500. Authenticated callers only, and the page body is generic, but the traceback lands in the log, and a bot with a bad id will see a "server error" and may retry. |
| `J-16`, `G-07`, `P-03`, `D-03`, `J-18` | FAIL, carried | No per-group serialization; the same number can be added twice to a group; 10-digit numbers accepted; `/api/jobs` takes 2.7 s at 2,000 jobs; mid-flight cancel leaves rows `pending`. |
| PASS | | 40 parallel creates all stored, none lost (`ROB-02`); 20 identical simultaneous creates leave exactly one, rest refused 409 (`ROB-03`); emoji, RTL, blank and control-character names, no 5xx (`ROB-04`); 314 groups listed in 0.19 s (`ROB-05`); **after a forced kill (`taskkill /F`) and a restart, data and the existing session cookie both survived** (`ROB-06`, `ROB-07`); sending while WhatsApp is disconnected is reported as failed (`J-14`); cancelling a running job works (`J-17`). |

The robustness picture in one line: **the server itself is sturdy** (bad input, parallel writes and a forced kill all behave), **the sending pipeline is fragile** (a failure, a late job or a restart each leaves messages lost, stuck or unsent without any notice).

### 9.6 What to fix first, in this order

1. **Robustness of sending** (`F-02`, `F-05`, `F-06`, with `D-01` and `A-05`). These are the failures a promotion campaign will actually hit, and none has been touched yet.
2. **`SEC-14`**: upgrade Next.js and run `npm audit fix`. Small, and it clears the last security Must. Then run a Python dependency audit, which was not possible here.
3. **`PRD-02`**: a first backend test suite and a CI job that runs it and this eval. Every later fix pass is safer with it.
4. **`ROB-01`**: reject out-of-range ids with 404. A one-line guard per route.
5. Before more than one agent shares the key: per-request throttling (`SEC-11`), a key scope or per-caller log (`SEC-18`), then health detail and alerts (`PRD-01`, `PRD-08`).

### 9.7 What this section did not measure

- **Real delivery and real WhatsApp failure modes.** The link was never exercised; `F-02`, `F-05` and `F-06` are carried from the first audit's runs on the same code, not re-run here.
- **Python dependency vulnerabilities.** Not scanned.
- **The production deployment.** Everything ran on Windows against `uvicorn` on TCP. nginx, the unix socket, systemd, certbot and `SEC-03` were read from `install.sh`, not run.
- **Backups and restore.** The script exists; no restore was rehearsed.
- **Load.** 40 parallel requests and 314 groups. Nothing like a 300-contact send under real timing.
- **Browser-level security.** XSS rendering, clickjacking and CSP are not browser-tested; `SEC-05` checks only the response type.
- **The "before" run** used `git archive HEAD` code on the same Windows machine; `PRD-11` for that run is taken from auth check `AU-13`, which failed on that code.
- **Tiers and bands are mine.** Changing them moves the percentages; the failing Must-haves do not move.

Reproduce: `bash evals/production_readiness/run_prod_eval.sh <label>` then `python evals/production_readiness/rate.py <folder>`.
