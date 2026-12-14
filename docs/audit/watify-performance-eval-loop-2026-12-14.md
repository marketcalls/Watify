# Watify performance: eval loop, 2026-12-14

Scope: API latency against data size, query counts, indexes, start-up, concurrency, memory, disk, bundle size and polling. Method as before: 20 checks (Must 3, Should 2, Could 1; PASS 1, PARTIAL .5, FAIL 0), baseline on a `git archive HEAD` copy, fix, re-run, per-check diff, regression. Throwaway backend (port 18971, fake WhatsApp, query-counting launcher `perf_server.py`) on a database seeded with 10,000 send jobs (about 60,000 recipient rows), 300 groups of 20 contacts, 50,000 audit rows, 3,000 opt-outs and 6 keys; also measured at 2,000 jobs. The frontend was built in a scratch copy. Eval: `docs/audit/watify-eval/performance_eval.py`, runner `run_performance_eval.sh old|new`; results `performance_baseline.json` / `performance_after.json`.

## Result

| | Weighted | Passed | Must failures |
|---|---|---|---|
| Baseline (HEAD) | 55% | 11 / 20 | P-01, P-02, P-12 |
| After | 100% | 20 / 20 | none |

(The first baseline run showed one check passing wrongly: the polling check matched a function in a different hook. It was tightened and the baseline re-run before any fix.)

## Numbers

| Measure | Before | After |
|---|---|---|
| History list, 200 rows, 10,000 jobs | 443 ms | 19 ms |
| History list, 200 rows, 2,000 jobs | 358 ms | 25 ms |
| Largest page (limit=500) | 943 ms | 46 ms |
| Filtered/paged lists (status, group, before) | 420 ms | under 300 ms (indexed) |
| SQL statements for one History list | 1,249 | 4 |
| 20 simultaneous History loads | 10.8 s, `/api/ready` took 4.7 s meanwhile | 0.7 s, `/api/ready` 31 ms |

The earlier "about 20 s at 2,000 jobs" did not reproduce on this machine (about 0.36 s); the cause was the same: six count queries and a key lookup for every row, so cost grew with rows and with contention, and a few simultaneous loads starved the whole server (readiness included).

## Findings and fixes

| Check | Finding | Fix |
|---|---|---|
| P-01, P-02, P-03, P-12, P-14 | The job list ran six COUNT queries and one key lookup per job (1,249 statements for 200 rows). | `routers/jobs.py`: `_job_counts_many` (two grouped queries for all rows) and `_key_names` (one query); `_job_to_read` accepts them, single-job callers unchanged. Same response shape. |
| P-07, P-13 | The newest-first listing, and the status and group filters, sorted every job in a temporary b-tree. | `db.py`: indexes `ix_send_job_created_id`, `ix_send_job_status_created`, `ix_send_job_group_created` (created on start with `IF NOT EXISTS`, so existing databases get them). |
| F-02, F-03 | The website asked for the 200-job list every 3 s on every page that touched `useJobs`, including the Send page (which only needed to create a job), forever. | `hooks/useJobs.ts`: polling every 3 s only while a job is pending, scheduled, running or awaiting approval, else every 20 s; new `useJobActions()` for creating a send without subscribing; the Send page uses it. |

## What already held

Job detail (22 ms), group list (133 ms at 300 groups), group detail, audit (50,000 rows, 9 ms) and key list; oversized limits are refused with 422 and the default pages are small (job page 110 KB, group list 29 KB); start-up with 10,000 jobs 3.3 s; login 94 to 122 ms; `/api/health` 16 ms; server memory about 5 MB reported by `tasklist` (the figure is low, treat as indicative), WAL 0.1 MB; all JavaScript the site can load is 222 KB gzipped, largest chunk 72 KB.

## Regression

smoke_sending 22/22, smoke_phone_time pass, wa_health 21/21, restart 15/15, agent_api 61/61, agent_send 36/36, history 23/23, status_resend 36/36, hardening 47/47, security 36/36, production_readiness 29/29, vitest 24/24, tsc clean, check_api_docs "API docs match the code". Robustness 25/25 (see note below).

## Open items

- The Dashboard still derives its tiles from the 200 newest jobs. At more than 200 jobs in 24 hours the "Sent to WhatsApp (24h)" tile undercounts; a small summary endpoint would fix that (not done: it is an API addition and a correctness issue more than a speed one).
- Memory was sampled once after the load; a multi-hour soak was not run. Disk growth with real traffic is untested.
- The measurements are one Windows machine with a fake WhatsApp layer; the production host, nginx and real sends were not measured.
