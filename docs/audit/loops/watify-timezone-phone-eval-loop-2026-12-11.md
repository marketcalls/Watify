# Watify — Time Zones and Phone Numbers: Eval Loop Run

| | |
|---|---|
| **Date** | 2026-12-11 |
| **Areas** | Time zones (scheduling and display) and phone numbers |
| **Result** | Area eval **14 of 37 → 37 of 37**. The 83-check regression probe went **67 → 73 passing with no PASS→FAIL**. Auth eval still **23 of 23**. |
| **Code** | Branch `auth_eval_loop`, **uncommitted** on top of the pushed commits (`dcd57f4`). Nothing was run against your live data. |
| **Follows** | `watify-fit-eval-loop-2026-12-11.md` (ranked these two areas first) |

---

## 1. How the loop ran

```
1. Baseline   37 fixed checks written first (9 time zone, 28 phone)  -> 14 / 37, 7 Must-have failures
2. Change     fix only what a failing check points at
3. Re-run     same 37 checks                                          -> 37 / 37
4. Regress    83-check probe, 32 requirement checks, 23 auth checks, the 23 data/API/sending/performance
              checks, the 36 security/production/robustness checks, type-check, unit tests, smoke tests
5. Browser    the two things you actually saw (wrong time on History, a bad number accepted) re-checked
              in a real browser on a throwaway copy
```

Each check that now passes was shown to **fail on the old code first**.

## 2. What was wrong (baseline)

**Times.** The API returned times with no zone (`2026-12-12T04:30:00`), and the History page read that as local time, so a job set for 10:00 IST showed as 4:30 AM. A schedule written with an offset (`19:00+05:30`) was **stored as 19:00**, not 13:30 UTC. A schedule with no zone was silently taken as UTC, so "7 PM" typed without `+05:30` would have fired 5.5 hours late.

**Phones.** A bare 10-digit number (`9876543210`) was accepted and stored, then rejected later by WhatsApp. That is what happened with your test numbers. The validator also stripped *any* non-digit character, so `98765abcde12` became `9876512`, `++91…` and `919876543210x` passed, Arabic and Devanagari digits were accepted, a 6-digit number was accepted, a country code of `0…` was accepted, and `00` was not understood as "international prefix". The same person could be added many times in different formats from the single-add form.

## 3. What changed

| File | Change |
|---|---|
| `backend/app/timeutil.py` (new) | `UtcDatetime` type: every time in a response is returned as UTC with a `Z`. `parse_schedule()`: the one place a client time is read. It needs a zone, converts to UTC, and refuses everything else with a named error. |
| `backend/app/routers/jobs.py` | Schedules go through `parse_schedule` (stored as UTC, so `19:00+05:30` is now stored as `13:30Z`). Job and attempt times use `UtcDatetime`. |
| `backend/app/schemas.py`, `routers/auth.py` | Group, contact and account times use `UtcDatetime`. |
| `backend/app/jid.py` | New phone rules, below. |
| `backend/app/settings.py` | New optional `WATIFY_DEFAULT_COUNTRY_CODE` (validated at startup: 1–3 digits, no leading 0). |
| `backend/app/routers/groups.py` | Adding a number that is already in the group returns **409 `duplicate_contact`** (bulk add already skipped duplicates). |
| `frontend/src/app/groups/page.tsx` | Shows the API's own explanation for a bad number, and a correct message for a duplicate (it used to say "group is full" for any 409). |
| `backend/scripts/smoke_phone_time.py` (new) | 28 phone cases plus schedule-parsing and UTC-serialization checks, permanent and with no database; the first real backend tests in the repo. |
| `README.md`, `backend/.env.example` | Document both behaviours and the new setting. |

**The phone rules** (all stored as digits only, country code included, unchanged format):

| Input | Result |
|---|---|
| `+91 98765 43210`, `+919876543210`, `(+91) 98765-43210` | accepted → `919876543210` |
| `0091 98765 43210` | accepted (`00` = international prefix) |
| `919876543210` (11–15 digits) | accepted, taken as already holding a country code |
| `9876543210` (10 digits) | **refused**: "phone has no country code (10 digits); write it as +<country code><number>, for example +91 98765 43210" |
| `09876543210` (leading 0) | **refused** (national format) |
| letters, `++`, a trailing `x`, Arabic/Devanagari digits | **refused** |
| under 7 or over 15 digits, or a country code starting with 0 | **refused** |
| with `WATIFY_DEFAULT_COUNTRY_CODE=91` | a bare 10-digit number (with or without a leading 0) gets `91`. Nothing else is guessed: 9 digits is still refused, and a number that already has a country code is never changed. |

**The time rules:** a schedule must be `now` or an ISO time with a zone (`…+05:30` or `…Z`). No zone is a 422 `schedule_needs_timezone` with an example. Free text is `schedule_invalid`. The UI already sent explicit UTC, so the website is unaffected.

## 4. Results

| Group | Checks | Before | After |
|---|---|---|---|
| Times: explicit zone on every API time (`TZ-01`) | 1 | FAIL (12 of 12 zone-less) | PASS |
| Times: offset, `Z`, and negative offset schedules are the right instant (`TZ-02/03/06`) | 3 | FAIL | PASS |
| Times: scheduler fires at 13:30 UTC for all three (`TZ-05`, read from the job store) | 1 | PASS | PASS |
| Times: zone-less / date-only schedule refused with a clear message (`TZ-04/07`) | 2 | FAIL | PASS |
| Times: free text refused, past time refused (`TZ-08/09`) | 2 | PASS | PASS |
| Phones: bare 10-digit refused with a helpful message (`PH-01`) | 1 | FAIL | PASS |
| Phones: all international forms accepted and canonical (`PH-02a–f`) | 6 | 5 PASS, `00…` FAIL | 6 PASS |
| Phones: leading 0, non-ASCII digits, letters/symbols, short, `+0…` refused (`PH-03…08`) | 13 | 3 PASS | 13 PASS |
| Phones: same person twice, any format, stored once (`PH-09`) | 1 | FAIL (3 stored) | PASS (1 stored, 409) |
| Phones: bulk add names the bad row and why; bulk dedupe unchanged (`PH-10/11`) | 2 | 1 PASS | 2 PASS |
| Phones: default country code (`PH-13a–e`) | 5 | 2 PASS | 5 PASS |
| **Total** | **37** | **14** | **37** |

### In a real browser (throwaway copy, your live app untouched)

| What I did | Before | After |
|---|---|---|
| Scheduled a job for 10:00 IST and opened **History** | "scheduled 12/12/2026, **4:30:00 AM**" (5.5 h early, next to the text "10:00 IST") | "scheduled 12/12/2026, **10:00:00 AM**" |
| Added `9876543210` on **Groups** | accepted silently and stored | refused: "phone has no country code (10 digits); write it as +<country code><number>, for example +91 98765 43210". Nothing added (still 2 of 20). |
| Added the same number again as `+91 98000 00101` | stored a second copy | "That number is already in this group." |

## 5. Regression evidence

| Suite | Result |
|---|---|
| 83-check probe from the first audit | **67 → 73 pass. Six FAIL→PASS** (`P-03, P-08, P-09, P-10, P-11, G-07`). **No PASS→FAIL.** |
| 32 requirement checks | `A-05` (no country code) FAIL→PASS and `S-02` (offset honoured) FAIL→PASS. `S-01` is now refused, which the check allows ("handled as IST **or refused**"). |
| Auth eval (23 checks) | **23 / 23**, unchanged |
| Data-integrity / API / sending / performance (23 checks) | 13 → **15 pass**: `DI-02` (duplicates) and `DI-04` (zone-less times) now pass. Nothing else moved. |
| Security / production / robustness (36 + 2 checks) | unchanged (23 + 2 pass) |
| `tsc --noEmit` | 0 errors |
| Frontend unit tests | 9 / 9 |
| New smoke test (`smoke_phone_time.py`) | all pass (28 phone cases, schedule parsing, UTC output) |
| Speed, old vs new code, two back-to-back rounds each | no difference beyond noise (list of 1,000 jobs: 1.35 / 1.37 s old, 1.37 / 1.39 s new; the machine was busier than earlier today, so absolute numbers are higher than the previous report) |

### Checks I had to update because they encoded the old behaviour
Five old checks asserted the behaviour that was the bug, so I changed them along with the fix instead of counting them as regressions:
`P-02` (a bare 10-digit number written with a dash was expected to be accepted: now expected refused), `J-10` (a zone-less schedule "interpreted as UTC": now expected refused with the zone message), `J-11` and `J-12` (they cancelled the job that `J-10` used to create, so they got their own valid job), and `S-01` in the requirements probe (now accepts a clean refusal).

## 6. What you will notice (behaviour changes)

1. **A bot or script that sends a time without a zone now gets a 422.** It must write `…+05:30` or `…Z`. The website is unchanged.
2. **Bare 10-digit numbers are refused**, in the website, bulk add, and the API. Write `+91 …`, or set `WATIFY_DEFAULT_COUNTRY_CODE=91` in `backend\.env` and restart if all your lists are Indian. I did **not** change your `.env`.
3. **Adding the same number twice to a group is refused (409).** Bulk add still skips duplicates quietly.
4. **API times now end in `Z`.** Anything reading them gets correct local times.
5. **Your existing contacts are unchanged** (no migration). See §7.
6. **Restart needed** for the live app to pick this up (not done; your live Watify still runs the earlier build).

## 7. Your live data (read-only check, no numbers printed)

Of **6 contacts**, **4 are bare 10-digit numbers** (3 in `Test_1`, 1 in `Test_2`) and 2 have a country code. The 4 are the ones that failed at WhatsApp. They were stored before this change, so they are **still there and will still fail** until you re-add them with `+91`. I have not edited your database. Say so if you want me to fix them (for example adding 91 to those four, after you confirm the country).

Old jobs that were scheduled with a non-UTC offset before this fix have a wrongly *displayed* time. The job itself fires at the right time (the scheduler was given the correct instant). Jobs created from the website were never affected.

## 8. Things this pass found or corrected

- **New finding, not caused by this change:** under heavy parallel job creation (20 threads, 1,000 jobs) one or two requests return **500** with `sqlite3.OperationalError: database is locked`. It happens on the old and the new code. In the previous report I said it appeared only on the pre-fix code and had not repeated; that was wrong, it simply had not shown up in that one run. Not fixed here.
- Still failing and untouched (as planned for other passes): the group-limit race (`DI-03`: 34 stored against a limit of 20), duplicate sends (`SE-02`), no delay floor in the API (`SE-07`), job-list paging, error-shape consistency, restart safety, and the delivery-status problem (`sent` = queued).

## 9. Score movement (same weights and rules as earlier reports)

| Aspect | Before this pass | After | Must-haves failing |
|---|---|---|---|
| Time zones and phones (this eval) | 37% | **100%** | 7 → 0 |
| Data integrity | 56% | **89%, near** | 2 → 0 |
| User experience | 27% | **67%, needs work** | 2 → 0 |
| Functional correctness, stage A (today) | 25% | **37%** | 10 → 8 |
| Functional correctness, stage B (agents) | 31% | **41%** | 15 → 12 |
| Everything else (security, production, robustness, sending, API, performance, compliance) | unchanged | unchanged | |

Note: stage A and B read 25% and 31% here, not the 27% and 33% quoted earlier. This pass re-scored the starting point with the same method as the end point (a half-correct schedule check counted as failing, and a partly passing Must counted as open), so the two columns compare like with like.

## 10. Not measured

- **Real WhatsApp delivery.** Nothing was sent; whether a corrected number is delivered is untested.
- **Numbers from other countries** beyond format rules. Length and prefix are checked; whether a number *exists* is not.
- **`WATIFY_DEFAULT_COUNTRY_CODE` with non-Indian national lengths.** It completes exactly 10-digit numbers (India, US, Canada style); a country with other national lengths needs the `+` form.
- **The live app after restart**, and the browser's time zone other than Asia/Calcutta.
- **The Linux production install.**
- **Phone layout and screen readers** (as before).

## 11. Files and running it again

In `evals/`: `tzphone_eval.py` and `run_tzphone_eval.sh` (the 37 checks; set `SCRATCH_DIR`; `BACKEND_DIR` points at another copy of the code), `tzphone_baseline.json` / `tzphone_after1.json` (before and after), `probe_results_tz.json`, `req_results_tz.json`, `auth_tzphone.json`, `fit_tzphone.json`, `ux_results_after_tzphone.json`, and the updated `probe.py` and `probe2.py`. Permanent test: `backend/scripts/smoke_phone_time.py`.
