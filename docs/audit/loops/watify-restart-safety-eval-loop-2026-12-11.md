# Watify — Restart Safety: Eval Loop Run

| | |
|---|---|
| **Date** | 2026-12-11 |
| **Area** | What happens to jobs when the backend crashes, is killed, or is down when a job is due (`F-05`, `F-06`) |
| **Result** | Area eval **6 of 15 → 15 of 15**. 83-check probe **73 → 73** (no check changed). Auth **23/23**, time zone and phone **37/37**, sending **18/18**, fit **15/23** (unchanged). |
| **Code** | Branch `auth_eval_loop`, **uncommitted** on top of `13ff998`. |
| **How it was measured** | Real backend processes on a throwaway database, **hard-killed** (the same as a crash or power cut), restarted, and the jobs inspected. WhatsApp was not linked in these runs, so sends fail at the WhatsApp step; the check is the job bookkeeping, not delivery. |

---

## 1. What was wrong

1. **A job killed mid-send stayed `running` forever,** with its recipients `pending`. Nothing ever looked at it again, and History showed an active job that was not active.
2. **A job due while the backend was down was sent late with no trace.** The scheduler runs anything up to 5 minutes late. In the baseline a job due 16 s before the restart simply ran, and History gave no hint it was late. Past 5 minutes the scheduler silently drops it while the database still says `scheduled`: it is never sent and never marked.
3. **A job with no scheduler entry stayed `pending` forever** (for example the process dying between saving the job and scheduling it).

For a promotion tool, point 2 is the sharp one: a webinar reminder arriving after the webinar.

## 2. What changed

| File | Change |
|---|---|
| `backend/app/recovery.py` (new) | `reconcile_jobs()` runs once at boot with the scheduler **paused**, so nothing fires until the repair is done. A `running` job becomes `failed` with its unconfirmed recipients `failed` ("interrupted: backend stopped before this message was confirmed sent"). A waiting job more than the grace late becomes `missed` and its scheduler entry is removed. A waiting job inside the grace with no scheduler entry is queued again. A job still scheduled normally is left alone. |
| `backend/app/main.py`, `scheduler.py` | Start the scheduler paused, reconcile, then resume. A failure in the repair is logged and never blocks startup. |
| `backend/app/models.py` | New job status `missed` (no database migration needed; statuses are stored as text). |
| `backend/app/settings.py` | New `WATIFY_MISSED_JOB_GRACE_S`, default 300 (the same value the scheduler used, now explicit and adjustable). |
| `backend/app/routers/jobs.py` | The grace comes from the setting. A `missed` job is final (cancel returns 409). If scheduling fails when a job is created, the job is marked `failed` and the API returns 503 instead of leaving a `pending` job behind. |
| Frontend (`api.ts`, `StatusBadge.tsx`) | `missed` is a known status with an amber badge and an explanation on hover. |
| `README.md`, `backend/.env.example` | "If the backend stops" section and the new setting. |

**Deliberately not done:** an interrupted job is **not resumed**. A message may have been in flight when the process died, so resuming could message someone twice. You resend if you want the remaining people to receive it.

## 3. Results

| Check | Tier | Before | After |
|---|---|---|---|
| `RS-00` precondition: the job was `running` when killed | Should | PASS | PASS |
| `RS-01` interrupted job is not left `running` | Must | FAIL (`running`) | PASS (`failed`) |
| `RS-02` its recipients are not left `pending` | Must | FAIL (3 pending) | PASS |
| `RS-03` recipients say why (interrupted) | Should | FAIL | PASS |
| `RS-04` interrupted job has a finished time | Should | FAIL | PASS |
| `RS-05` interrupted job is not resumed | Must | FAIL (still `running`) | PASS |
| `RS-06` job missed by more than the grace is `missed`, not run, not left `scheduled` | Must | FAIL (ran late, 2 attempts) | PASS |
| `RS-07` a missed job is final (cancel → 409) | Should | FAIL (204) | PASS |
| `RS-08` job late by less than the grace still runs | Must | PASS | PASS |
| `RS-09` future job survives a restart and fires on time (regression) | Must | PASS | PASS |
| `RS-10` cancelled job stays cancelled | Should | PASS | PASS |
| `RS-11` old job that never got scheduled becomes `missed` | Must | FAIL (`pending` forever) | PASS |
| `RS-12` recent job that lost its entry is queued and runs | Should | FAIL | PASS |
| `RS-13` finished jobs untouched by the startup check (regression) | Must | PASS | PASS |
| `RS-14` restart with nothing to repair is quick | Should | PASS | PASS (2.6 s) |
| **Total** | | **6 of 15 (39%)** | **15 of 15 (100%)** |

### Regression
| Suite | Result |
|---|---|
| 83-check probe | 73 → **73**, no check changed state |
| 32 requirement checks | unchanged |
| Auth eval | **23 / 23** |
| Time zone and phone eval | **37 / 37** |
| Sending eval (`smoke_sending.py`) | **18 / 18** |
| Fit eval | 15 → **15** of 23 |
| Phone/time smoke test, `tsc --noEmit`, frontend tests | pass / 0 errors / 9 of 9 |

## 4. What you will notice

- After a crash or restart, History shows interrupted jobs as `failed` with "interrupted" on the unconfirmed recipients, and late jobs as `missed`. Previously they showed `running` or `scheduled` indefinitely.
- A planned restart during a campaign now ends that campaign as `failed`; restart between campaigns.
- If you want a looser or tighter rule for lateness, set `WATIFY_MISSED_JOB_GRACE_S`.
- Your live database has no jobs, so nothing there is affected.

## 5. Still open

- **A message in flight at the moment of the crash is unknown.** It is recorded `failed (interrupted)` although WhatsApp may have accepted it. Re-sending to those people could duplicate it.
- **No "resend only the failed" action** and no automatic retry.
- **Duplicate-send protection (`SE-02`)**, the API-enforced minimum delay (`SE-07`) and the group-limit race (`DI-03`) are untouched.
- **`database is locked` 500s** under heavy parallel job creation (found earlier) are untouched.
- A graceful shutdown (Ctrl+C) during a job is handled by the same startup repair on the next start, not at shutdown.

## 6. Not measured

- Real WhatsApp (as in the earlier delivery report); a crash during a real send.
- A multi-hour outage (the 5-minute grace was exercised with a 6-second grace in the test to keep it fast; the logic is the same).
- The Linux production install, and two backend processes at once (not supported by Watify).

## 7. Files and running it again

`evals/restart/restart_eval.py`: run from `backend/`, about 4 minutes, port 18820, temp directory only. Results: `restart_baseline.json`, `restart_after1.json`, `probe_results_rs.json`, `req_results_rs.json`.
