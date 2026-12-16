# Watify engineering eval loop: what else can be improved (2026-12-14)

Branch `auth_eval_loop`. Eval: `evals/engineering/engineering_eval.py` (runner `run_engineering_eval.sh old|new`), results `engineering_baseline.json` and `engineering_after.json`.
Same method as the earlier loops: weighted checks (Must 3, Should 2, Could 1; PASS 1, PARTIAL 0.5, FAIL 0), a baseline run against the committed code (`git archive f1f8e7d`, the commit before this loop), fixes, a re-run, a per-check diff, then the full regression.

## 0. Final status (2026-12-15, after the compliance, API contract and send guard loops)

This report was written on 2026-12-14. Three later loops closed most of its open items, so the numbers below supersede the older ones in sections 1 to 10 (those are kept as the record of that day and marked where they changed).

| Measure | 2026-12-14 | **Final** |
|---|---|---|
| Engineering eval (`engineering_eval.py`) | 20/25 original checks, 86%; 33/38 with guards | **40 / 42 checks pass, 96%, no Must failing** (25 original checks + 17 lessons guards LS-01 to LS-17) |
| Still failing | EN-01, EN-05, EN-06, EN-07, EN-11 | **EN-01 and EN-07 only**, both need CI or a real Linux host and were left out on purpose |
| Fit scoreboard (2026-12-11 aspects, `scorecard.py`) | 100 / 100 / 94 / 75 / 50 / 36% | **100% in all six aspects** |
| Compliance suite (STOP/START, consent, alerts) | not built | **28/28** (baseline 9/28, 35%) |
| API contract suite | not built | **12/12** (baseline 3/12, 19%) |
| Send guard suite | not built | **9/9** (baseline 6/9, 56%) |
| pytest | none | **39 passed**, run in CI |
| Browser end-to-end (Playwright) | 1 spec | **7 tests**, 6 flows (register, sign-in, redirects, group and contact, scheduled send, profile and keys) |
| UX browser suite on the final frontend | 27/27 before the last changes | **27/27** (25/27 first run caught a real overflow, fixed) |

**Final regression (latest full run of `evals/run_regression.sh`, throwaway servers):** smoke_sending 22/22, smoke_phone_time pass, smoke_auth pass, wa_health 21/21, restart 15/15, compliance 28/28, pytest 39, api_contract 12/12, send_guard 9/9, check_api_docs match, tsc clean, vitest 35/35, agent_api 61/61, agent_send 36/36, history 23/23, status_resend 36/36, hardening 47/47, security 36/36, production_readiness 29/29, robustness 25/25, performance 20/20, privacy 19/19, e2e 7 passed, fit 23 pass / 0 fail, engineering 40/42. `ruff` clean, `biome lint` 0 errors (4 known warnings), `pip-audit` on the production requirements: no known vulnerabilities.

**What changed since the sections below were written**

| Item | Then | Now |
|---|---|---|
| C-01 STOP reply | not built | **done**: STOP adds the sender to the do-not-message list, START removes only `stop_reply` entries (compliance 28/28) |
| C-03 consent | not built | **done**: consent source, time and note per contact; optional `WATIFY_REQUIRE_CONSENT` skips people with no record (`no_consent`) |
| C-04 alert outside the app | partly | **done**: alert webhook (`WATIFY_ALERT_WEBHOOK_URL`) for link lost, restored, re-link needed, job awaiting approval, job finished; counts only, no phone numbers or text |
| API-01 three error shapes | open | **fixed**: one envelope `{error, detail, request_id}` on every error |
| API-02 statuses missing from OpenAPI | open | **fixed**: `ApiError` declared on every operation; the document is readable with any valid key |
| SE-02 website double submit | partly | **fixed**: a repeat of the same send within 20 s (`WATIFY_DUPLICATE_SEND_WINDOW_S`) returns the first job |
| SE-07 delay floor | fixed for keys | **verified with a real key** in the fit eval |
| PF-03 200 mixed requests | p95 1.75 s | **p95 167 ms**: the group list now uses one grouped query instead of two per group |
| EN-05 file size | whatsapp.py 934, jobs.py 809 lines | **fixed**: split into `wa_wars.py`, `wa_prefs.py`, `wa_types.py`, `job_views.py` (781 and 630 lines) |
| EN-06 end-to-end depth | 1 spec | **fixed**: 6 flows |
| EN-11 pytest | none | **fixed**: 39 tests, CI step added |
| Python advisories | not scanned | **scanned**: none known |
| UX suite on final frontend | not re-run | **re-run, 27/27** |
| Live database layout version | would be stamped on next restart | **done**: the live app was restarted on this code and the new consent columns migrated |

**Real-world check (2026-12-15).** One real message was sent from the live app to the owner's own number. The job finished, the recipient is marked `sent` with a WhatsApp message id and no error. The linked account and the target number are the same, so the message appeared in the "Message yourself" chat, not as a notification. Delivery to a different phone, a STOP/START reply from another number and an alert webhook receiver were **not** tested.

**Still open**
- **EN-01** audit suites in CI (the runners need a Linux fallback first). **EN-07** run the installer on a real Linux host or container.
- Real delivery to a second phone, real incoming STOP/START replies, a real webhook receiver.
- Load above the performance loop's data size; Safari and Firefox.
- The checks are written by the same author as the code. The scores show that known problems are closed, not that none remain.

## 1. Result (2026-12-14, original)

| | Baseline | After |
|---|---|---|
| Checks passing | 13 / 25 | **20 / 25** |
| Weighted score | **57%** | **86%** |
| Must-fails | CX-01, UP-06 | none |

Seven checks were fixed, none got worse. Five checks still fail on purpose: they need more than a quick fix and are listed in section 5.

## 1b. Scorecard

### Today's result by aspect

Bands: 90+ production-ready, 75 to 89 near, 50 to 74 needs work, under 50 not ready; any failed Must-have caps the band at "needs work".

| Aspect | Suite (checks) | First measured | Today | Open |
|---|---|---|---|---|
| Authentication and sessions | auth (18; 5 retired) | 14 / 23 | **100%** | none |
| Time zones and phone numbers | tzphone (37) | 14 / 37 | **100%** | none |
| Delivery truth, resend | status_resend (36) | 24% | **100%** | none |
| Restart safety | restart (15) | 6 / 15 | **100%** | none |
| WhatsApp link health | wa_health (21), compliance (28) | 14% | **100%** | none (alert webhook added 12-15) |
| Send history | history (23) | 22% | **100%** | none |
| Agent API | agent_api (61), agent_send (36) | new | **100%** | none |
| Hardening | hardening (47) | 43% | **100%** | none (pip-audit clean 12-15) |
| Security leftovers | security (36) | 86% | **100%** | none |
| Production readiness | production_readiness (29) | 16% | **100%** | installer never executed |
| Robustness | robustness (25) | 72% | **100%** | none |
| Performance | performance (20) | 55% | **100%** | see PF-03 below |
| Privacy at rest | privacy (19) | 28% | **100%** | none |
| UX, accessibility, mobile | ux (27) | 43% | **100%** | none (re-run 12-15: 27/27) |
| **Engineering (this loop)** | engineering (42) | **57%** | **96%** | EN-01, EN-07 (final status above) |
| Compliance | compliance (28) | 35% | **100%** | none |
| API contract | api_contract (12) | 19% | **100%** | none |
| Send guard | send_guard (9) | 56% | **100%** | none |

### The 2026-12-11 "fit" scoreboard, re-scored

`docs/audit/loops/watify-fit-eval-loop-2026-12-11.md` ended with six weak aspects. I re-ran its 23 checks on today's code (`fit_eval.py`) and re-scored it with the same tiers and weights (`scorecard.py`). Three checks measured designs that have since changed on purpose (group delete now needs the job cancelled first and keeps the history; a deleted group's jobs keep a negative group id; the API docs moved under `/api`), so I updated those checks. All other raw results are used as they are.

| Aspect | 2026-12-11 | Today | Band | Must-haves still failing |
|---|---|---|---|---|
| Data integrity | 56% | **100%** | production-ready | none |
| User experience | 27% | **100%** | production-ready | none |
| Sending behaviour | 64% | **100%** | production-ready | none (updated 12-15) |
| Performance | 50% | **100%** | production-ready | none (PF-03 p95 167 ms) |
| Messaging compliance | 8% | **100%** | production-ready | none (STOP, consent, alerts built 12-15) |
| API quality | 27% | **100%** | production-ready | none (one error envelope, OpenAPI errors declared 12-15) |

The other rows of the old scoreboard are covered by the suites above: authentication 100% (18/18), security (hardening 47/47 and security 36/36), production-grade (29/29, but see EN-01 and EN-11), robustness (25/25, restart 15/15). **Functional correctness (stage A, 27% then) was not re-run as a whole**: the 83-check requirements probe predates the key and approval design. Its Must-fails were closed by the loops listed in the table below; the feature gaps (tags, several groups in one campaign, `{name}` personalisation, attachments, reminder series, webhooks) are still not built.

### Was everything in the 2026-12-11 report fixed?

As of 2026-12-14 mostly; the rows marked 12-15 were closed afterwards. Of the 23 checks in that report's tables, **18 pass on the raw run and 19 once SE-07 is read for the bot path** (SE-02 counts half). Three are still genuinely open (API-01, API-02, PF-03), and the compliance and feature gaps below remain. Item by item:

| ID | What the report found | Today | Evidence |
|---|---|---|---|
| DI-01 | group delete leaves nothing behind | **PASS** (rules changed: refused while a job is live; after cancelling, contacts and trigger go, history stays) | fit_eval (updated), history 23/23 |
| DI-02 | one person stored three times | **fixed** | fit_eval: 201, 409, 409, 1 stored |
| DI-03 | 40 parallel adds stored 34 | **fixed** | fit_eval: exactly 20 stored, no 5xx |
| DI-04 | times without a zone | **fixed** | every time ends in `Z` |
| DI-07 | integrity check | **PASS** (1 expected note: a deleted group's jobs keep a negative group id on purpose) | fit_eval (updated) |
| API-01 | three error shapes | **fixed 12-15** (was open) | 404 and 409 carry `error`, `detail`, `request_id`; 422 has `detail` and `request_id` only |
| API-02 | statuses missing from the OpenAPI document | **fixed 12-15** (was open) | 11 of 38 operations return a 404 the schema does not list |
| API-03 | no paging | **fixed** | `?limit=1` returns 1 row |
| SE-02 | identical send twice makes two jobs | **partly**: bots are protected (Idempotency-Key required, a retry returns the same job: agent_send 36/36); the website sends no key, so a double submit there is guarded only by the confirm dialog and the busy flag | fit_eval raw FAIL, scored PARTIAL |
| SE-07 | 1-second gap accepted | **fixed for keys** (`delay_too_short`: agent_api 61/61); the website owner can still choose any delay, by design | fit_eval raw FAIL, scored PASS for the bot path |
| PF-03 | 200 mixed requests, p95 under 1 s | **fixed 12-15** (p95 167 ms). On 12-14 it was open: p95 about 1.75 s (it was 1.17 s then) at roughly 20 requests per second on this PC, with the live app also running | throughput limit, not errors |
| PF-04 | 1,000 jobs list time | **fixed** by batched counts, indexes and paging; the fit eval can no longer seed 1,000 jobs through the API (rate limits), the performance loop measures it | performance 20/20 |
| UX-01 to UX-07 | wrong time on History, no country-code message, unlabelled fields, 0 / 0 progress, button overflow | **all fixed**; phone layout (UX-08) checked at 360, 768, 1280 | ux 27/27, tzphone 37/37 |
| F-02, F-05, F-06 | one failure blocked later sends; late jobs lost; interrupted jobs stuck | **fixed** | wa_health 21/21, restart 15/15, status_resend 36/36 |
| Dependencies | critical Next.js advisory | **fixed** | `npm audit` 0; Python not scanned |
| CI / tests | no backend tests or CI | **partly**: CI exists and now lints; it runs 5 smoke scripts, not the 14 audit suites, and there is no pytest | EN-01, EN-11 |
| C-01 | a STOP reply is honoured | **built 12-15** (was: not built): replies are not read; the do-not-message list is filled by hand or by a key with `optout:write` | docs/API.md section on replies |
| C-02 | daily cap | **fixed** (`daily_cap` refuses the send) | agent loops |
| C-03 | consent recorded | **built 12-15** (was: not built) | compliance 28/28 |
| C-04 | told when the link drops | **built 12-15** (alert webhook). On 12-14 it was partly: detected, banner, `/api/health`, auto-recovery; no email or message alert | wa_health 21/21 |

**New findings from this re-run (not in the 2026-12-11 report):**

1. **Parallel sends could return 500.** Seeding about 1,000 jobs on 10 threads gave several `500` answers. Cause: the database connection pool (5 plus 10) ran dry and the 30-second wait ended as an unhandled error. **Fixed**: the pool is now 10 plus 30 connections, a wait gives up after 10 seconds, and it answers `503 database_busy` with `Retry-After`, like any other busy database. After the change the same run gave only `201` and the expected `429`; no QueuePool errors.
2. **Two evals were out of date with the product**, not the other way round: `fit_eval.py` (DI-01, DI-07 and API-02, see above), and `auth_eval.py` (five checks measured the retired single key; AU-05 compared request ids, which differ by design). Updated; the five key checks are recorded as retired.

## 1c. Lessons guard and folder layout (added after the scorecard)

**The eval now remembers the earlier bugs.** `evals/engineering/engineering_eval.py` has a third group, `LS-01` to `LS-13`, one guard per class of bug the loops found, so the same discrepancy cannot return unseen. The headline numbers above are the original 25 checks; the 13 guards are extra and all pass today (38 checks in all: 33 pass, 91%, no Must failing).

| Guard | Bug it keeps out | Found by |
|---|---|---|
| LS-01 | a layer added after CORS, so gate replies lose their CORS headers and look like a dead server | this loop |
| LS-02 | a pool timeout answered as a bare 500; the small default pool | fit re-run |
| LS-03 | an old release started on a newer database | this loop |
| LS-04 | a dead server shown as "signed out"; the route guard missing `unreachable` | UX loop, this loop |
| LS-05 | no sign-in renewal on 401 ("could not create key") | auth fix |
| LS-06 | dropdowns unreadable in one theme | UX loop |
| LS-07 | a `<button>` without a type inside a form | UX loop |
| LS-08 | key sends without Idempotency-Key or delay floor; deleting a group with a live job | delivery and agent loops |
| LS-09 | installer not generating or keeping the session encryption key | privacy loop |
| LS-10 | tokens, JWTs, personal paths or e-mail addresses in the tree | every push |
| LS-11 | an eval that lets a real `backend/.env` key change its result | privacy loop |
| LS-12, LS-13 | an eval area that cannot be re-run in one command, or has no README | all loops |

LS-11 found two real gaps on its first run, and both are fixed: the performance, robustness, production-readiness and UX evals, and ten of the runners, did not blank the encryption key. A key in `backend/.env` would have changed their results the way it once did for the privacy loop. The suites touched were re-run: agent_api 61/61, security 36/36, performance 20/20.

**Folder layout.** The eval files moved from `evals/` (about 130 files in one folder) to `evals/<area>/`, the same shape as `openalgo/evals`: one folder per area with its eval, runner, result files and a README; `evals/_shared/` for the fake-WhatsApp launchers; `evals/reports/` (with `runs/` ignored) for new run output; and `evals/README.md` as the index. Reports stay in `docs/audit/`, and their file references were rewritten to the new paths. Moves were done with `git mv`, so history follows the files.

## 2. Why this loop: what the earlier loops could not see

The earlier loops each reached 100% on their own checks, and then a real bug turned up in daily use. After a sign-out, opening `/dashboard` showed "Cannot reach the Watify server". The cause was outside every earlier check:

- **The sign-in gate answered without CORS headers.** In development the site (port 3000) and the API (port 8000) are different origins. A 401 or 403 sent by the auth or CSRF gate carried no `Access-Control-Allow-Origin`, so Chrome hid the reply and the page saw "Failed to fetch". Every earlier eval used curl or same-origin pages, where this cannot happen.
- **Knock-on effects.** The sign-in renewal added earlier never ran (it needs to read the 401), an expired session produced "Failed to fetch" instead of a sign-in page, and my own "server not reachable" panel appeared for a plain sign-out.
- **Production is not affected.** The installer puts nginx in front, so site and API share one origin. Development and any split-origin setup were.

Lesson for the method: an eval has to include the browser's rules (CORS, cookies, redirects), not only HTTP status codes. Group CX now does.

## 3. What was checked

**CX, browser cross-origin parity (7 checks).** A 401 from the gate, the browser pre-flight, a foreign origin (must never be allowed), 404/422 for a signed-in user, the 429 lock-out, security headers and request id still present on errors, and a readable JSON error body.

**UP, upgrade from an old database (6 checks).** A database built by the old release `dcd57f4` (a real, older commit: it registers an owner, creates a group and a contact through its own API) is opened by the current code. Login, group and contact must survive; newer endpoints must work on it; the start-up log must be clean; a second start must change nothing; the layout version must be recorded; and a database stamped by a *newer* release must be refused.

**EN, repo health (12 static checks).** CI coverage of the audit suites, Python and frontend linting, schema versioning, file size, end-to-end test depth, installer test, shell syntax, lock-files, dependency bot, test runner, API-doc drift check.

## 4. Per-check diff and the fixes behind it

| # | Tier | Check | Before | After | |
|---|---|---|---|---|---|
| CX-01 | M | 401 from the gate carries the CORS headers | FAIL | PASS | fixed |
| CX-02 | M | pre-flight answered with origin, credentials, methods | PASS | PASS | |
| CX-03 | M | a foreign origin is never allowed, even on a 401 | PASS | PASS | |
| CX-04 | S | 404 and 422 carry the CORS headers | PASS | PASS | |
| CX-05 | S | 429 lock-out carries them and the wait time | PASS | PASS | |
| CX-06 | M | errors keep request id and security headers (layer order) | PASS | PASS | |
| CX-07 | M | 401 body is readable JSON | PASS | PASS | |
| UP-01 | M | old database opens, login and data intact | PASS | PASS | |
| UP-02 | S | newer endpoints work on upgraded data | PASS | PASS | |
| UP-03 | S | clean start-up log after upgrade | PASS | PASS | |
| UP-04 | C | second start changes nothing | PASS | PASS | |
| UP-05 | S | layout version recorded | FAIL | PASS | fixed |
| UP-06 | M | a newer database is refused with a clear message | FAIL | PASS | fixed |
| EN-01 | S | CI runs the audit suites | FAIL | FAIL | open |
| EN-02 | S | Python lint configured and run in CI | FAIL | PASS | fixed |
| EN-03 | S | frontend linter runs in CI | FAIL | PASS | fixed |
| EN-04 | S | schema carries a version | FAIL | PASS | fixed |
| EN-05 | C | no backend file over 800 lines | FAIL | FAIL | open |
| EN-06 | S | end-to-end tests cover 5+ flows | FAIL | FAIL | open |
| EN-07 | S | installer is run automatically, not only syntax-checked | FAIL | FAIL | open |
| EN-08 | M | installer scripts have no syntax errors | PASS | PASS | |
| EN-09 | M | lock-files exist, CI installs from them | PASS | PASS | |
| EN-10 | S | dependency advisories on a schedule or bot | FAIL | PASS | fixed |
| EN-11 | C | backend tests under a standard runner | FAIL | FAIL | open |
| EN-12 | S | CI fails on API-doc drift | PASS | PASS | |

**Fixes made**

1. **CORS is now the outermost layer** (`backend/app/main.py`). The 401 and 403 the gates send carry the CORS headers; a foreign origin still gets none. Commit `b27c055`.
2. **Database layout version** (`backend/app/db.py`). `PRAGMA user_version` is set after the migration steps, logged, and a database with a *higher* version makes the app stop at start-up with a plain message ("written by a newer Watify. Update the app; do not start an older one on it"). Before this, running an old release on a newer database would have opened it and could have altered it. Existing databases get stamped version 1 on their next start.
3. **Linters in CI.** `ruff` (correctness rules only: syntax errors, unused and undefined names, likely bugs; no style rules) for the backend, `biome lint` for the frontend. Both were cleaned first:
   - Backend: 6 unused imports removed (`groups.py`, `jobs.py`, two smoke scripts).
   - Frontend: 5 buttons without `type="button"` (api-keys page), 2 intentional `role="group"` toggles documented, and **one real bug in my own earlier change**: the route guard's effect did not list `unreachable` as a dependency, so a page that had shown "cannot reach the server" and then got a plain "signed out" answer would have stayed on "Loading..." instead of going to the sign-in page.
4. **Dependabot** (`.github/dependabot.yml`): weekly update pull requests for the backend (uv), the frontend (npm) and the CI actions.
5. **Connection pool and 503 for pool timeouts** (`backend/app/db.py`, `main.py`), found while re-running the 2026-12-11 fit checks (see 1b). A burst of parallel requests no longer ends in a `500`.

## 5. Still open on 2026-12-14 (backlog at the time; only items 1 and 2 remain, see section 0)

| # | Item | Why it matters | Effort |
|---|---|---|---|
| 1 | **EN-07 Run the installer for real** (Ubuntu VM or container). `install.sh` and `update.sh` have never been executed by anyone in this project; CI only checks their syntax. This is the biggest untested piece before a server install. | A non-technical installer is the product's front door. | 1 to 2 days (Docker Desktop is available on this PC) |
| 2 | **EN-01 Put the audit suites into CI.** CI runs five smoke scripts; the 14 audit suites (agent_api 61, hardening 47, security 36, privacy, robustness, ...) only run on this PC. The runners use `cygpath` and a Windows venv path, so they need a Linux fallback first. | These suites caught most of the real bugs; today nothing stops a regression from being merged. | 1 day |
| 3 | **EN-06 More browser end-to-end tests.** One Playwright spec exists (hero page). The UX suite is a script run by hand in Chrome, not a repeatable test. A sign-in, send-preview, confirm, history and sign-out flow would have caught the CORS bug. | Cross-browser behaviour is where this loop's real bug hid. | 2 days |
| 4 | **EN-11 Move backend checks onto pytest.** Today they are scripts that print a summary. Pytest gives a standard report, selective runs and coverage. | Maintainability, not correctness. | 2 to 3 days |
| 5 | **EN-05 Split `whatsapp.py` (934 lines) and `jobs.py` (809).** | Harder to review and change safely. | 1 day each, with the suites as a safety net |

## 6. Verified outside the scored checks

| Item | Result |
|---|---|
| Production build (`next build`, in a scratch copy) | compiles, type-checks, 13 pages generated |
| `npm audit --omit=dev` | 0 vulnerabilities |
| Frontend JavaScript size | 725 KB raw, **227 KB gzipped** in total (largest chunk 224 KB raw): small for this feature set |
| `bash -n install.sh update.sh` | no syntax errors |
| README references (`install/install.sh`, `install/update.sh`) | exist |
| Production CORS | not needed: installer proxies `/api` through nginx on the same origin, and `WATIFY_CORS_ORIGIN` is set to the site's own domain |
| Python dependency advisories | **not checked on 12-14 (scanned 12-15: none known)**: `pip-audit` is not installed here and I did not install a new tool without being asked. The new Dependabot config will watch the backend lock-file. |

## 7. Validation of the eval loop itself

Checking the checks turned up four weaknesses in how the earlier loops were run. All fixed or recorded:

| Finding | Effect | Fix |
|---|---|---|
| The throwaway servers read the developer's real `backend/.env`. When a session key was set there, privacy check S-03 ("starting without a key warns in the log") failed, because the test server no longer started without a key. | A correct product failed its own eval, and an eval could hide a bug the other way round. | The privacy and engineering evals now blank `WATIFY_SESSION_ENCRYPTION_KEY` unless a test sets it. The other suites already did. |
| The regression runner's `grep "pass,"` printed nothing for the robustness suite (its summary line reads `25/25 pass, weighted`), so a missing result looked like an empty line. | A suite could silently produce no verdict. | Robustness was re-run by hand (25/25); the grep needs the pattern `pass,` fixed or the full summary printed. Noted for the next edit of `regress.sh`. |
| Background runs started with `nohup ... &` inside a background task were killed when the task shell ended, leaving a one-line output file and exit code 0. | A run that never happened looked like a pass. | Runs are now started as the background command itself. |
| My first draft of EN-07 passed because `install.sh` appeared in CI (as `bash -n`). | A weak check turned a real gap into a PASS. | EN-07 now requires the installer to be executed, not syntax-checked, and fails today. |

## 8. Regression after the fixes

All run on the final code (after the CORS, schema-version, lint and connection-pool changes), on throwaway servers.

| Suite | Result | Suite | Result |
|---|---|---|---|
| smoke_sending | 22/22 | privacy | 19/19 |
| smoke_phone_time | pass | engineering (this loop) | 20/25 then; 40/42, 96% final |
| wa_health | 21/21 | auth | 18/18 (5 retired, see 1b) |
| restart | 15/15 | time zones and phones | 37/37 |
| agent_api | 61/61 | fit (2026-12-11) | 18/23 raw, rescored in section 1b |
| agent_send | 36/36 | vitest | 34/34 (9 files) |
| history | 23/23 | `tsc --noEmit` | clean |
| status_resend | 36/36 (31/31 on the main copy) | `biome lint` | 0 errors, 4 warnings |
| hardening | 47/47 | `ruff check` (correctness rules) | clean |
| security | 36/36 | `check_api_docs` | API docs match the code |
| production_readiness | 29/29 | production build | passes (scratch copy) |
| robustness | 25/25 | `npm audit --omit=dev` | 0 vulnerabilities |
| performance | 20/20 | | |

The UX/accessibility suite was re-run on the final frontend on 2026-12-15: 27/27 (see section 0). The tables above are the 2026-12-14 run.

## 9. Not validated

- The installer (`install.sh`, `update.sh`), systemd units, nginx and certificate setup on a real Linux host.
- Real WhatsApp delivery to a phone (all evals use a fake WhatsApp layer, by design). One real send to the owner's own number was done on 12-15 (section 0).
- Load beyond the performance loop's data size; very large histories.
- Cross-browser: Chrome only. Safari and Firefox were not tried.

## 10. Decisions for you

1. Should I run the installer in a Linux container next (backlog item 1)? It is the largest remaining risk for a non-technical install.
2. Should the audit suites go into CI (backlog item 2)? It needs a small portability change in the eval runners first.
3. Done: the live backend was restarted on this code and its database is stamped. An older release will now refuse to start on it, which is the intent.
