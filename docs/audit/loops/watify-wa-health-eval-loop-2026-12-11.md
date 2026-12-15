# Watify eval loop: WhatsApp connection health

Date: 2026-12-11. Origin: requirement checks C-04 (a lost link is not noticed) and C-05 (health says nothing about
WhatsApp), plus W-01..W-03 error cases from the 83-check probe.

Method: the real `WaSingleton`, `sender` and FastAPI app run in one process against a scripted fake `wars`
(drop with and without the callback, reconnect that works, fails, or asks for a new QR). Temp databases, no
network, no real messages. Script: `evals/wa_health/wa_health_eval.py`. Weights M=3 S=2 C=1.

## Result
Baseline (committed code): **14%** (3/21 checks). After the fix: **100%** (21/21).
No check got worse. Baseline and after files: `wa_health_baseline.json`, `wa_health_after1.json`.

| Check | Tier | What | Before | After |
|---|---|---|---|---|
| H-01 | M | an unexpected drop is reported as a lost link (flag + since time) | FAIL | PASS |
| H-02 | M | the state endpoint gives a human sentence for the problem | FAIL | PASS |
| H-03 | M | a manual disconnect is not reported as a lost link | FAIL | PASS |
| H-04 | M | after an unexpected drop Watify reconnects by itself | FAIL | PASS |
| H-05 | S | once recovered the lost-link flag clears | FAIL | PASS |
| H-06 | M | a silent drop (no callback) is noticed by a periodic check | FAIL | PASS |
| H-07 | M | when WhatsApp wants a new QR the problem says 're-link needed' | FAIL | PASS |
| H-08 | S | it does not keep reconnecting forever | PASS | PASS |
| H-09 | M | with the link gone for good, a send fails at once (not 30 s per run) | FAIL | PASS |
| H-10 | M | the recipients' error says WhatsApp needs re-linking, not just 'not ready' | FAIL | PASS |
| H-11 | S | a short drop mid-job is recovered and the remaining people are still sent | FAIL | PASS |
| H-12 | S | /api/health reports the WhatsApp state for monitoring | FAIL | PASS |
| H-13 | S | the problem is visible in the state answer when a QR is needed | FAIL | PASS |
| H-15 | M | after the owner re-links, the problem clears and the state is ready | FAIL | PASS |
| H-16 | S | pressing Disconnect during an outage stops the retries and clears the problem | FAIL | PASS |
| H-17 | S | after the last retry it stops and still says the link is lost | FAIL | PASS |
| H-18 | S | pressing Connect afterwards reconnects and clears the problem | FAIL | PASS |
| W-01 | M | GET /api/wa/state answers 200 with a state | PASS | PASS |
| W-02 | S | test/to with an invalid phone is 422 | PASS | PASS |
| W-03 | S | test/to with a 10-digit number and no country code is 422, even while disconnected | FAIL | PASS |
| H-14 | C | the log has a clear line when the link is lost and when it is restored | FAIL | PASS |

W-01 and W-02 were already fine on current code (the old probe results were stale or hit a setup problem);
W-03 was real (the connection check ran before the phone check).

## What was wrong
- An unexpected disconnect set the state to "disconnected" and nothing else: no flag, no log line, no retry. Every message due afterwards waited 30 s and failed as `wa_not_ready:disconnected`.
- A drop that sent no event was never noticed.
- If WhatsApp had unlinked the device, nothing distinguished that from a plain drop.

## What changed
- **Detect.** `on_disconnect` while the link was `ready` is a lost link, unless the owner pressed Disconnect or the QR-refresh cycle is running. A probe every `WATIFY_WA_PROBE_S` (15 s) marks a "ready" link lost after two misses in a row.
- **Recover.** Reconnect attempts after 5, 15, 45, 120, 300 s (`WATIFY_WA_RECONNECT_DELAYS`; empty turns it off). The owner's Disconnect cancels them; Connect starts over.
- **Re-link.** If a reconnect makes WhatsApp ask for a new QR, the state becomes `relink_needed` and retrying stops.
- **Say so.** `/api/wa/state` gains `link_lost`, `lost_since`, `problem_code`, `problem`; `/api/health` gains `whatsapp`; a banner (amber while recovering, red when a QR is needed) appears on every page for the signed-in owner; the state is polled every 15 s while ready. Log lines "WhatsApp link lost" and "WhatsApp link restored".
- **Fail early.** A send does not wait 30 s when the link cannot come back: `wa_not_ready:relink_needed` and `wa_not_ready:manual_disconnect` fail at once, with plain-English text in History.
- `POST /api/wa/test/to` validates the number before checking the connection (422 before 409).

## Regression (all unchanged)
smoke_sending 22/22, smoke_phone_time pass, agent_api_eval 61/61, agent_send_eval 36/36, restart eval 15/15,
vitest 20/20 (5 new), tsc clean, check_api_docs match. `docs/API.md` section 6 documents the behaviour.

## Not verified
- Against real WhatsApp. The fake encodes assumptions: that `wars` fires `on_disconnect` on a drop, that `on_qr` fires when a reconnect needs re-pairing, and that `is_connected()` is reliable. After a restart, watch the live log for a false "link lost" in the first hour; if the probe misfires, raise `WATIFY_WA_PROBE_S` or set it very high.
- The banner was type-checked and its text logic unit-tested but not looked at in a browser.
- Open: a lost link does not yet send an alert outside the app (email or message); the dashboard banner and `/api/health` are the signals.
