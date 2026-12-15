# Watify — Eval Loop by Aspect (fit for Watify)

| | |
|---|---|
| **Date** | 2026-12-11 |
| **Target** | Watify 0.1.0 on branch `auth_eval_loop` (the auth fixes applied, uncommitted), `C:\Openalgo_v2\Watify` |
| **Use case** | WhatsApp promotions for bootcamps, meetups and webinars, soon operated by a Grok bot and agents |
| **Mode** | Validation only. **No code was changed in this pass.** |
| **Related reports** | `watify-requirements-eval-loop-2026-12-10.md` (requirements, plus section 9 security / production / robustness), `watify-auth-eval-loop-2026-12-10.md` (auth fix), `watify-eval-loop-validation-2026-12-10.md` (first general audit) |

---

## 1. What this report is

The general list of aspects an app eval loop can cover is long. This report keeps the ones that matter for Watify, says which are already measured elsewhere, and runs **new checks for the gaps**: data integrity, API contract, sending behaviour, performance and user experience in a real browser. It also re-runs the restart checks (`F-05`, `F-06`) on the current code, which were only carried over before.

Same method as the earlier reports: fixed checks, same weights (Must 3, Should 2, Could 1; PASS 1, PARTIAL 0.5, FAIL 0), and the same rule that **any failed Must-have caps the band at "needs work"**. Bands: 90+ production-ready, 75–89 near, 50–74 needs work, under 50 not ready. Weights and tiers are my judgement.

## 2. Which aspects suit Watify

| Aspect | Fits Watify? | Why | Measured in |
|---|---|---|---|
| Functional correctness | **Yes, core** | Right people, right time, once | requirements report (stage A) |
| Security and auth | **Yes, core** | Bot access, internet-facing install | auth report, requirements report §9 |
| Robustness and resilience | **Yes, core** | A campaign must survive a bad number or a restart | requirements §9, **this report §5** |
| Reliability of sending | **Yes, core** | Messages that look sent but were not | **this report §4.3** |
| Data integrity and privacy | **Yes** | Contact lists, deletes, duplicates, phone redaction | **this report §4.1** |
| API and bot integration | **Yes** | Agents will parse its responses | **this report §4.2** |
| User experience | **Yes** | Operators schedule real campaigns from the page | **this report §4.5** (real browser) |
| Performance | Partly | One operator; matters for job history growth and bursts | **this report §4.4** |
| Production readiness | **Yes** | Runs unattended on a server | requirements §9 |
| Messaging compliance (opt-out, consent, volume) | **Yes, domain-specific** | Promotions to people who signed up | requirements report |
| Multi-user authorization | No | Single admin by design | n/a |
| Trading, payments | No | Not part of the product | n/a |

## 3. Scoreboard (all aspects, after the auth fix)

| Aspect | Score | Band | Must-haves still failing |
|---|---|---|---|
| Authentication alone | **100%** | production-ready | 0 |
| Security overall | 89% | needs work (capped) | 1: vulnerable dependencies |
| Sending behaviour | 64% | needs work | 3: duplicate sends, no delay floor via the API, `sent` means only queued |
| Production-grade | 56% | needs work | 1: no backend tests or CI |
| Data integrity | 56% | needs work | 2: duplicate contacts, times without a zone |
| Robustness | 50% | needs work | 3: failure isolation, late jobs lost, interrupted jobs stuck |
| Performance | 50% | needs work | 0 |
| Functional correctness (stage A) | 27% | not ready | 9 |
| API quality | 27% | not ready | 0 (Should-level gaps) |
| User experience | 27% | not ready | 2: wrong times on History, no warning for a bad number |
| Messaging compliance | 8% | not ready | 3: no opt-out, no volume cap, no disconnect alert |

**Reading it:** nothing is production-ready except authentication. The server core is sound (it survives bad input, parallel writes and a hard kill). The weak spots are all on the **campaign side**: what time is shown, which numbers are accepted, whether a message really went, and what happens after a restart.

The auth fix changed none of the new checks. I ran the same checks on the pre-fix code (taken from git): every result is identical except one timing, covered in §4.4.

---

## 4. New results

### 4.1 Data integrity

| ID | Result | What was measured |
|---|---|---|
| `DI-01` | PASS | Deleting a group removed its contacts, jobs, attempts **and** the scheduled trigger (scheduler entries went 1 to 0). |
| `DI-02` | **FAIL (Must)** | `+91 98765 43210`, `919876543210` and `+91 98765 43210` again were **all stored (3 rows for one person)**. That person would be messaged three times per send. |
| `DI-03` | FAIL | The per-group limit is 20. Forty parallel adds stored **34** (31 on the pre-fix run). One at a time the limit holds; parallel requests race past it. |
| `DI-04` | **FAIL (Must)** | The API returns times with **no time zone** (`2026-12-12T04:30:00`). These are UTC, but nothing says so. This is the root of `UX-01` below. |
| `DI-05` | PASS | Job detail and job list do not expose full phone numbers. |
| `DI-06` | PASS | Renaming to an existing name returns 409. A different-case duplicate (`DI-REN-A` vs `di-ren-a`) is accepted (201), so "Test" and "test" can coexist. |
| `DI-07` | PASS | After 1,000+ jobs, 300+ groups and parallel writes, the database passed `integrity_check` and `foreign_key_check`. |

### 4.2 API contract (what a bot sees)

| ID | Result | What was measured |
|---|---|---|
| `API-01` | FAIL | Errors come in **three shapes**: 404 and 409 carry `error` + `detail`; validation (422) carries only `detail`. A bot needs more than one parser. |
| `API-02` | FAIL | **5 of 17 operations** return statuses missing from the OpenAPI document (for example `404` on group and contact routes). A client generated from the schema will not expect them. |
| `API-03` | FAIL | `GET /api/jobs?limit=1` ignored the limit and returned all 4 rows. No paging or filtering. |
| `API-04` | PASS | A throttled login returns `429` with `Retry-After: 60`. (I checked that the header exists, not that 60 is the true wait.) |

### 4.3 Sending behaviour (WhatsApp not linked, so nothing is ever delivered)

| ID | Result | What was measured |
|---|---|---|
| `SE-01` | PASS | A send that reaches nobody ends as `failed`, with every attempt `failed` and the reason recorded (`wa_not_ready:disconnected`). |
| `SE-02` | **FAIL (Must)** | The identical send submitted twice created **two jobs** (ids 6 and 7). No de-duplication, so a bot retry doubles the broadcast. |
| `SE-03` | PASS | Sending to an empty group is refused (422). |
| `SE-04` | PASS | A schedule time in the past is refused (`schedule_in_past`). |
| `SE-05` | PASS | 4096 characters accepted, 4097 refused. |
| `SE-06` | PASS | Minimum delay above maximum delay is refused. |
| `SE-07` | **FAIL (Must)** | The API accepts a **1-second** gap between recipients. The page defaults to 3–30 s, but a bot can send to 300 people at one message per second, which is the pattern WhatsApp flags. |
| `SE-08` | PASS | Cancelling a scheduled job returns 204 and leaves a readable `cancelled` record. |

Carried (still failing, not re-run): `D-01` (`sent` means only queued) and `F-02` (one failure blocks later sends; needs a linked WhatsApp to re-measure).

### 4.4 Performance

| ID | Result | Fixed code | Pre-fix code |
|---|---|---|---|
| `PF-01` list 300+ groups, p95 | PASS | median 89 ms, p95 105 ms | 97 ms, 107 ms |
| `PF-02` create a send job, p95 | PASS | 37 ms | 39 ms |
| `PF-03` 200 mixed requests, 10 threads, p95 | FAIL (under 1 s) | **1,172 ms** (0 errors, 7.4 s total) | 1,146 ms |
| `PF-04` `GET /api/jobs` with ~1,000 jobs | FAIL (under 1 s) | **1.11 s** | 1.13 s |

- **The auth fix did not slow Watify measurably.** This closes the open caveat from the auth report ("extra database read per request not benchmarked"): the two builds are within noise of each other.
- `PF-04` is the unpaged job list again (`API-03`): about 1.1 s at 1,000 jobs, 2.7 s at 2,000 (earlier measurement). It grows with every campaign ever sent.
- `PF-03` is a throughput limit, not an error: about 27 requests a second on this machine. Fine for one operator and a careful bot; not for many agents in parallel.
- On the pre-fix run, one of the 1,000 parallel job creations returned a `500`. It did not repeat on the fixed code. I can't attribute it; I'm noting it.
- Timing caveat: a second test server was running on the same machine for part of this, so all timings are noisy.

### 4.5 User experience (real browser, throwaway copy of the app, test account)

| ID | Result | What was seen |
|---|---|---|
| `UX-01` | **FAIL (Must)** | A job scheduled for **10:00 IST** (04:30 UTC) appears on History as **"scheduled 12/12/2026, 4:30:00 AM"**, **5.5 hours early**, directly beneath the message text "Webinar tomorrow 10:00 IST". The browser's zone was Asia/Calcutta. The page reads the zone-less API time as local time (`DI-04`). Anyone checking what time a promotion will go out is told the wrong time. |
| `UX-02` | **FAIL (Must)** | Adding `9876543210` (no country code) on the Groups page succeeded silently and was stored as typed, even though the placeholder shows `+91`. This is the cause of the live failures you saw (`A-05`), now shown in the UI. |
| `UX-03` | FAIL | On the Send page, 2 of 4 form controls (the group select and the message box) have captions that are not tied to them, so a screen reader announces them without a name. |
| `UX-04` | PASS | Login, Groups (add contact), Send and History loaded and worked on desktop. |
| `UX-05` | PASS | Page language set, one `h1`, a `main` landmark. Every page title is just "Watify". |
| `UX-06` | FAIL | A scheduled job for a 2-person group shows progress **"0 / 0"**, not "0 / 2" (counts come from attempts, which do not exist until the job runs). |
| `UX-07` | FAIL (cosmetic) | The "Create" group button extends past the edge of its sidebar panel. |
| `UX-08` | not measured | Phone-width layout. The window resize did not change the page's viewport, so I cannot say anything either way. |

---

## 5. Restart checks, re-run on the fixed code

One clean run (an earlier attempt was discarded because two copies overlapped).

| Check | Before (first audit) | Now | Meaning |
|---|---|---|---|
| `F-06` job mid-send when the server is killed | stuck `running`, two attempts `pending` | **same** | After any crash, a half-sent job is `running` forever and nobody is told. |
| `F-06` job due during a short outage | `running`, one failed, one pending | **same** | It started late and was left half done. |
| `F-05` job due during a ~340 s outage (beyond the 300 s grace period) | still `scheduled`, never ran | **same** | It is **never sent and never marked missed**. It sits as `scheduled` indefinitely. |

These two Must-haves are now measured on the current code, not carried over. The auth fix does not touch scheduling, as expected.

---

## 6. What to fix, in order

The order is by what hurts a bootcamp promotion first, and by root cause, so one fix clears several checks.

1. **Time zones.** Return every time with an explicit zone, and refuse or define naive input. Clears `DI-04`, `UX-01`, and the earlier `S-01` and `S-02` (a time typed without a zone fires 5.5 hours late). One root cause, four failing checks.
2. **Phone numbers.** Require or add the country code, and store one canonical form so the same person cannot be added twice. Clears `UX-02`, `DI-02`, and the earlier `A-05` and `P-03`.
3. **Truthful delivery and failure isolation.** `sent` must mean sent, and one bad number must not stop the rest (`D-01`, `F-02`).
4. **Restart safety.** Mark interrupted jobs, and handle late ones instead of silently skipping them (`F-05`, `F-06`).
5. **Duplicate sends and speed.** An idempotency key (`SE-02`), and a minimum delay enforced by the API (`SE-07`).
6. **The group-limit race** (`DI-03`): enforce the limit inside one transaction.
7. **Opt-out and volume cap** (the compliance Must-haves).
8. Then the rest: dependency upgrade and backend tests (earlier report), API consistency (`API-01`..`03`, paging), accessibility labels (`UX-03`), the 0 / 0 progress display (`UX-06`).

I recommend doing 1 and 2 next: they are small, they fix what you actually hit, and the time-zone fix also corrects what the History page displays.

---

## 7. What this pass did not measure

- **Real delivery.** WhatsApp was never linked in any test; `D-01` and `F-02` need a linked number and a few real recipients.
- **Phone layout and screen-reader behaviour.** The resize did not work; no assistive technology was used and colour contrast was not checked.
- **One browser, one time zone.** Chrome, Asia/Calcutta. `UX-01` was seen once, in that setup; the cause (zone-less times) is also visible in the raw API.
- **Load beyond this machine:** 10 threads, about 1,000 jobs, one Windows host with a second server running part of the time.
- **Python dependencies** (a scanning tool could not be downloaded earlier) and the **Linux production deployment** (read from `install.sh`, not run).
- **The compliance Must-haves** come from the requirements report and are my proposal for promotional messaging, not a legal check.
- **Scores depend on my tiers.** Changing them moves the percentages; the failing Must-haves do not move.
- The UX test used a throwaway copy of the frontend and a throwaway backend with a test account I created. Your live Watify and your data were not touched.

## 8. Files and how to run again

In `evals/`:

| File | Purpose |
|---|---|
| `fit_eval.py`, `run_fit_eval.sh` | The 23 data-integrity, API, sending and performance checks. `bash run_fit_eval.sh <label>`; set `BACKEND_DIR` to run another copy of the code. Raises the send rate limit for the test only. About 2 minutes. |
| `fit_before.json`, `fit_after.json` | Results on the pre-fix code and on the fixed code. |
| `ux_results.json` | The user-experience findings (recorded by hand from the browser session). |
| `rate2.py` | Turns the results into the scoreboard above. `python rate2.py <folder>`. |
| `phase2_run_after.out` | The restart and late-job probe on the fixed code. |

Run only against throwaway instances with their own databases.
