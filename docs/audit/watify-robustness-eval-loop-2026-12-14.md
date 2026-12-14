# Watify robustness: eval loop, 2026-12-14

Scope: hard kills, locked database, storage faults, damaged files, a misbehaving WhatsApp layer, concurrency. Method as before: 25 checks (Must 3, Should 2, Could 1; PASS 1, PARTIAL .5, FAIL 0), baseline on a `git archive HEAD` copy, fix, re-run, per-check diff, regression. Throwaway backends only (ports 18961 to 18969, temp databases, fake WhatsApp layer with switchable faults, nothing real sent). Eval: `docs/audit/watify-eval/robustness_eval.py` with fault launcher `robust_server.py`, runner `run_robustness_eval.sh old|new`; results `robustness_baseline.json` / `robustness_after.json`.

## Result

| | Weighted | Passed | Must failures |
|---|---|---|---|
| Baseline (HEAD) | 72% | 19 / 25 | L-01, L-03, D-01, D-02, C-01, C-02 |
| After | 100% | 25 / 25 | none |

(Two eval mistakes were found on the way and fixed before the baseline counted: phone numbers that did not end in the intended fault digits, and logging in while the database was locked. A truncated-database test copied a file whose data still sat in the write-ahead log; it now checkpoints first so the file really is cut.)

## Findings and fixes

| Check | Finding | Fix |
|---|---|---|
| L-01, L-03 | A database locked for more than the 5 s busy timeout turned every write into a `500` (and with it logins), with no hint to retry. | `main.py`: `OperationalError` handler maps "locked/busy" to `503 database_busy` with `retry_after` and a `Retry-After` header. Documented in `docs/API.md`. |
| D-01 | A full or read-only disk also gave `500`. | Same handler: `503 storage_unavailable` (disk full, I/O error, read-only, unable to open), logged at error level. Reads and `/api/health` kept working. |
| D-02 | **A short storage fault in the middle of a send job left the job `running` forever with every recipient `pending`**: the sender's commit raised outside its error handling and killed the job thread. | `sender.py`: results are saved through `_commit_retry`, which rolls back and re-applies up to 8 times over about 30 s (the WhatsApp answer is held in variables, so a retry never sends twice). Covers job start, each recipient result, aborted recipients and the final status. If storage never returns, the start-up repair still closes the job. |
| C-01, C-02 | A truncated database file started the app on a broken file; a garbage file died with "Application startup failed" and no hint. | `preflight.py`: read-only `quick_check` before anything opens the file. A damaged database stops start-up with a message naming `WATIFY_APP_DB`, stating the file was not changed, and giving the `backup.py restore` command. Verified: the original file is byte-identical afterwards. |

## What already held

- Hard kill (process terminated, no shutdown code) mid-job: the job is closed as `failed`, finished recipients stay `sent`, the one in flight becomes `unconfirmed`, the rest are `failed` "nothing was sent", nothing is sent twice, and the cut-off job is not resumed (K-01, K-02).
- A scheduled job survives a hard kill and goes out exactly once (K-03). Hard kill in a burst of 51 confirmed writes: none lost, integrity ok (K-04). Five kills in a row, and four restarts with a waiting job: one scheduler entry (K-05, R-01).
- A 2 s lock is absorbed by the busy timeout (L-02). The app stays ready after a fault (D-03).
- A corrupt saved WhatsApp session row does not stop the app; it starts and reports not connected (C-03).
- Unexpected exceptions from the WhatsApp layer (RuntimeError, KeyError) fail only that recipient (W-01); a 5 s-per-message layer leaves the website responsive and a second job waits then runs (W-02); a failing connection-state check or runner error ends the job as failed (W-03, W-04); the next job still completes (W-05).
- 30 parallel creates of one name give one 201 and 29 conflicts; 20 parallel identical phones give one; 20 parallel requests with one Idempotency-Key make exactly one job; deleting a group while its job runs gives `409` and the job finishes with history kept; 150 mixed parallel requests finish in 3 s with no 500 (X-01 to X-05).

## Regression

smoke_sending 22/22, smoke_phone_time pass, wa_health 21/21, restart 15/15, agent_api 61/61, agent_send 36/36, history 23/23, status_resend 36/36, hardening 47/47, security 36/36, production_readiness 29/29, check_api_docs "API docs match the code".

## Not simulated, and open items

- A real full disk, a real hang inside the `wars` WhatsApp client, and system clock jumps were not reproduced here: storage fullness was injected at the database driver, the hang is covered only by reading `send_to` (30 s timeout, then `unconfirmed`), and clock handling was not tested.
- If a send was accepted by WhatsApp but the result could not be saved even after the retries, the recipient is closed as `unconfirmed` at the next start (safe, may be over-cautious).
- A job cut off between two recipients marks the next waiting recipient `unconfirmed` although it had not been attempted; resending it is harmless but the label is cautious.
- Very large history (thousands of jobs) is a performance question, not covered here.
- The website shows the raw 503 detail sentence; no dedicated screen for "database busy".
