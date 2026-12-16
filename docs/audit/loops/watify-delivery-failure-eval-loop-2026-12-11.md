# Watify — Delivery Status and Failure Isolation: Eval Loop Run

| | |
|---|---|
| **Date** | 2026-12-11 |
| **Areas** | What "sent" means (`D-01`, `SE-01`), and one failure stopping the rest (`F-02`) |
| **Result** | Area eval **6 of 18 → 18 of 18**. 83-check probe unchanged at **73** (no check changed). Auth **23 of 23**. Time zone and phone eval **37 of 37**. Fit eval **15 of 23**, unchanged. |
| **Code** | Branch `auth_eval_loop`, **uncommitted** on top of `82b2695`. |
| **Real send** | After the simulated run, one job of 2 messages was sent to two numbers the owner approved: both accepted by WhatsApp with real message ids, job finished in about 9 s (section 7). |

---

## 1. What was wrong

1. **`sent` was recorded before WhatsApp was asked.** The runner put the message on an internal queue and immediately marked the recipient `sent`. A number WhatsApp refused still showed `sent`. This is why your earlier test job said "sent" while nothing arrived.
2. **One failure broke the client.** If one send raised an error, the whole WhatsApp client was flipped to `error`. Every later recipient was then failed with `wa_not_ready:error`, although WhatsApp was fine. A 300-person campaign with one bad number at position 2 lost 298 sends.
3. **A crash inside the runner left the job `running` forever,** with unreached recipients stuck `pending`.
4. **A short reconnect failed recipients instantly,** even if WhatsApp was back two seconds later.

## 2. What changed

| File | Change |
|---|---|
| `backend/app/whatsapp.py` | `send_to()` now waits for the worker's real answer and returns the message id, or raises `SendFailed` / `SendTimeout` (30 s). A failed send no longer sets the client to `error`. The worker still serializes all sends (the `wars` handle is single-threaded). |
| `backend/app/sender.py` | `sent` is recorded only after WhatsApp accepted the message, together with its id. Failures store WhatsApp's own error (cut to 512 characters). Waits up to 30 s for a reconnect; after one full wait with no recovery, the remaining recipients fail fast. Any unexpected error finishes the job as `failed` and marks unreached recipients `failed` (`job_aborted: …`) instead of leaving them `pending`. |
| `backend/app/models.py`, `db.py` | New `send_attempt.message_id` column, added to existing databases at startup by a guarded `ALTER TABLE` (checked on a copy of your real database: column added, idempotent, existing rows untouched). |
| `backend/app/routers/jobs.py`, `frontend/src/lib/api.ts` | The attempt in the API carries `message_id`. |
| `backend/app/routers/whatsapp.py` | `POST /api/wa/test/to` now returns **502 `send_failed`** when WhatsApp refuses, instead of "queued" success. |
| `backend/scripts/smoke_sending.py` (new) | The 18 checks below as a permanent offline test (about 40 s, exits non-zero on failure). |
| `README.md`, History page, status badge | "Sent" is explained as accepted by WhatsApp, delivery not confirmed (page subtitle and hover text). |

## 3. Results

| Check | Tier | Before | After |
|---|---|---|---|
| `FI-01` one failing recipient of five does not stop the other four | Must | FAIL (2 sent including the bad number, 3 failed) | PASS (4 sent, 1 failed) |
| `FI-02` client stays `ready` after a per-recipient failure | Must | FAIL (`error`) | PASS |
| `FI-03` failed recipient recorded `failed` with WhatsApp's error | Must | FAIL (`sent`) | PASS |
| `FI-04` job ends with `finished_at`, status `failed` | Should | PASS | PASS |
| `FI-05` no recipient blamed for another's failure | Should | FAIL | PASS |
| `DS-01` nothing is `sent` when every message was refused | Must | FAIL (1 sent) | PASS |
| `DS-02` accepted message stores the id WhatsApp returned | Must | FAIL | PASS |
| `DS-03` sent attempt has a timestamp | Should | PASS | PASS |
| `DS-04` API exposes `message_id` | Should | FAIL | PASS |
| `DS-05` a hung send is `failed` with a timeout, not `sent` | Must | FAIL (`sent`) | PASS |
| `DS-06` recipients after a hung send are still attempted | Should | PASS | PASS (the hung one fails, the rest send) |
| `DS-07` an unexpected error never leaves the job `running` | Must | FAIL | PASS |
| `DS-08` unreached recipients are not left `pending` after a crash | Should | FAIL | PASS |
| `DS-09` a 2-second reconnect does not fail recipients | Should | FAIL (1 failed) | PASS |
| `DS-10` with WhatsApp down, every recipient fails `wa_not_ready` and the job ends | Must | PASS | PASS (3.1 s for 2 recipients with a 1 s test wait) |
| `DS-11` cancelling mid-job still works | Must | PASS | PASS |
| `DS-12` a 3,000-character error is stored truncated, job continues | Should | FAIL | PASS |
| `DS-13` "send test to my own number" still works | Must | PASS | PASS |
| **Total** | | **6 of 18** | **18 of 18** |

### Regression
| Suite | Result |
|---|---|
| 83-check probe | 73 → **73**, no check changed state |
| 32 requirement checks | unchanged (10 pass / 6 partial / 16 fail) |
| Time zone and phone eval | **37 / 37** |
| Auth eval | **23 / 23** |
| Fit eval (data, API, sending, performance) | 15 → **15** of 23 |
| `tsc --noEmit` / frontend tests / earlier smoke test | 0 errors / 9 of 9 / pass |

One probe check had to be changed: `J-14` (send while WhatsApp is disconnected) used to wait 8 s because the job failed instantly. A job now waits up to 30 s for a reconnect first, so the probe polls up to 90 s for the end state. The expected outcome (`failed`, `wa_not_ready:disconnected`) is the same.

## 4. Behaviour you will notice

- With WhatsApp down, a job stays `running` for about 30 s before its recipients fail. (A job with 20 recipients still takes 30 s, not 10 minutes.)
- A bad number now shows as `failed` with WhatsApp's text, in History, and the remaining people still get the message.
- The Connect page's "send test to a number" shows an error when WhatsApp refuses.
- Re-running a failed job is not provided; failed recipients are not retried automatically.

## 5. Score movement

| Aspect | Before | After |
|---|---|---|
| This area's eval | 33% | **100%** |
| Robustness: `F-02` (Must) | FAIL | **PASS** (simulated) |
| Sending behaviour (fit eval) | 64%, 3 Musts failing (`SE-02`, `SE-07`, `D-01`) | unchanged in that eval, which has no delivery-status check for this; `D-01` below |
| Requirements `D-01` "status shows delivered/read, not just sent/failed" | FAIL | **still FAIL, and cannot pass with `wars` 0.1.4** |

The honest position: `sent` now means something true (WhatsApp accepted it, with a message id), but **delivered and read cannot be shown**. The `wars` Python package does not expose receipts. Getting them needs a newer `wars`, or reading its events if a later version adds receipt events.

## 6. Still open in this area (not fixed)

- **No retry** of failed recipients and no "resend failed only" action.
- **Duplicate-send protection** (`SE-02`): a double click or bot retry creates two jobs and messages everyone twice.
- **Restart safety** (`F-05`, `F-06`): a backend crash mid-job still leaves the job `running` (this change handles errors *inside* the runner, not the process being killed), and jobs due during an outage are never sent.
- **A timed-out send may still arrive.** The message is shown `failed` with "may still be delivered"; a manual resend could duplicate it.
- The sender is single-file: a 300-person job takes at least 300 × the minimum delay.

## 7. Not measured

- **Real WhatsApp, partly measured.** One job of two messages to two approved numbers: both accepted with real ids, `wars` answers within seconds, and the linked session reconnected in about 2 s. One of the two phones was switched off, and was still accepted, so **acceptance is not delivery** (the message waits for the phone). Not tested: a number that is not on WhatsApp, which may be accepted and fail later; whether the switched-off phone received the message afterwards.
- Real disconnect/reconnect timing, and the `wars` behaviour when the connection drops mid-send.
- The Linux production install and phone layout (as before).

## 8. Files and running it again

`backend/scripts/smoke_sending.py` (run from `backend/`, about 40 s). Evidence in `evals/`: `delivery_baseline.json`, `delivery_after3.json`, `probe_results_deliv2.json`, `req_results_deliv2.json`, updated `probe.py`.
