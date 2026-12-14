# Watify eval loop: truthful status and resend to failed recipients

Date: 2026-12-14. Script `docs/audit/watify-eval/status_resend_eval.py`, server with a fake WhatsApp layer
`status_resend_server.py`, runner `run_status_resend_eval.sh old|new`.

Method: a throwaway backend (port 18899, temp databases) whose WhatsApp layer is faked: numbers ending 9999 are refused,
ending 8888 time out (the message "may still be delivered"), everything else is accepted, and every call is logged so the
eval can see exactly who would have been messaged. Nothing real is ever sent. The backend is restarted halfway to check
crash recovery and the upgrade of old rows. Baseline = `git archive HEAD`, after = working tree. Weights M=3 S=2 C=1.

## Result
Baseline **24%** (10/36) -> after **100%** (36/36). No check got worse. (R-02 passes on the baseline only vacuously: with no resend endpoint nobody is messaged twice.)

| Check | Tier | What | Before | After |
|---|---|---|---|---|
| R-01 | M | resend creates a new job with only the recipients that definitely failed | FAIL | PASS |
| R-02 | M | ...so the unconfirmed one is not included by default and the accepted ones are not messaged again | PASS | PASS |
| R-03 | M | the new job links back to the original | FAIL | PASS |
| R-04 | S | after that resend failed again the same recipient can be resent (a failed resend frees it) | FAIL | PASS |
| R-05 | M | four resends at the same moment make exactly one job (no duplicate resend) | FAIL | PASS |
| R-06 | M | with the owner's explicit say-so the unconfirmed recipient is included too | FAIL | PASS |
| R-07 | S | a job with nothing to resend is refused (409), no empty job is made | FAIL | PASS |
| R-08 | S | a job that is still running cannot be resent yet (409) | FAIL | PASS |
| R-09 | S | resend of an unknown job is 404 | PASS | PASS |
| R-10 | S | resend without a login is 401 | PASS | PASS |
| R-11 | M | resend works after the group is deleted and uses the number as it was when it failed, not the edited one | FAIL | PASS |
| R-12 | S | the resend job still shows the deleted group's name | FAIL | PASS |
| R-13 | M | once a resend delivered, the same failure cannot be resent again (409) | FAIL | PASS |
| R-14 | M | a failed recipient who has since opted out is not messaged by the resend | FAIL | PASS |
| R-15 | M | a key must send an Idempotency-Key to resend (400 without) | FAIL | PASS |
| R-16 | M | a key's resend is held for approval and nothing is sent yet | FAIL | PASS |
| R-17 | S | the same Idempotency-Key replays the same job (200) and a different request under it is 409 | FAIL | PASS |
| R-18 | S | a key without send:create cannot resend (403) | FAIL | PASS |
| R-19 | M | after approval the key's resend sends only to the failed recipient | FAIL | PASS |
| R-20 | S | a key's resend counts against the daily cap (429 when it would exceed it) | FAIL | PASS |
| R-21 | S | History offers 'resend failed' with a confirmation and labels resend jobs | PASS | PASS |
| T-01 | M | a send that timed out (may still arrive) is not reported as a plain failure: it has its own state | FAIL | PASS |
| T-02 | M | a refused send is 'failed' and says why in plain words | PASS | PASS |
| T-03 | M | the counts add up to the total (accepted + failed + unconfirmed + skipped + pending) | PASS | PASS |
| T-04 | M | counts say 1 failed and 1 unconfirmed, not 2 failed | FAIL | PASS |
| T-05 | M | a job with some accepted and some not does not read as a plain failure: it has an outcome 'partly_accepted' | FAIL | PASS |
| T-06 | S | accepted messages carry WhatsApp's message id, others do not | PASS | PASS |
| T-07 | S | outcome tells all-refused, only-unknown and all-accepted jobs apart | FAIL | PASS |
| T-08 | S | API.md explains that sent means accepted by WhatsApp (not delivered) and documents 'unconfirmed' and resend | PASS | PASS |
| T-09 | C | the dashboard does not call accepted-by-WhatsApp messages plain 'Sent' | PASS | PASS |
| T-10 | S | the UI has a state and hint for 'unconfirmed' and shows the job outcome | PASS | PASS |
| T-11 | M | after a crash, the recipient that may have been in flight is 'unconfirmed', not 'failed' | FAIL | PASS |
| T-12 | M | ...and the ones never attempted are 'failed' with 'nothing was sent' (safe to resend) | FAIL | PASS |
| T-13 | S | the crashed job reads honestly: nothing counted as accepted, one unconfirmed, two failed | FAIL | PASS |
| T-14 | S | after upgrading, old send_timeout rows become 'unconfirmed' and refused ones stay 'failed' | FAIL | PASS |
| T-15 | M | the 24-hour cap counts messages that may have gone out (unconfirmed), not only accepted ones | FAIL | PASS |

## What was wrong (truthful status)
- A send that **timed out** ("it may still be delivered") was stored as a plain `failed`, indistinguishable from a refusal, and looked safe to retry.
- After a **crash or restart** every recipient still waiting was marked `failed` ("interrupted"), including the ones that were never attempted and the one that may have been in flight.
- A job where 9 of 10 were accepted showed the job status **`failed`**; one with a timeout read the same as one refused outright. Counts did not say which.
- The 24-hour cap ignored messages that may have gone out without an answer.
- The dashboard called WhatsApp-accepted messages plain "Sent".

## What changed
- **New recipient state `unconfirmed`**: no answer from WhatsApp, or the first recipient still waiting when the backend stopped. Everything else that was never attempted after a crash is `failed` with "nothing was sent" (safe to resend). Old `send_timeout` / `interrupted` rows are converted at upgrade (idempotent; the new "nothing was sent" rows are not touched).
- **Counts add up** (`total = pending + sent + failed + unconfirmed + skipped`), with `counts.unconfirmed`.
- **`outcome`** on every job once finished: `all_accepted`, `partly_accepted`, `none_accepted`, `unconfirmed`, `nothing_sent`. The raw job `status` is unchanged (so filters and scripts keep working); the UI badge now reads "partly sent", "unconfirmed" or "failed" from `outcome`, with hints. The History row shows `(N unconfirmed)`; the dashboard tile says "Sent to WhatsApp (24h)".
- **Unconfirmed messages count toward the daily cap** (they may have gone out).
- Documented in `docs/API.md` and `docs/GROK_SKILL.md`: what `sent` means, the new state, `outcome`, `resendable`.

## Resend to failed recipients
`POST /api/jobs/{id}/resend` (scope `send:create`; body `{"include_unconfirmed": false}`).
- Only recipients that **definitely failed**; accepted, skipped and opted-out are never included, `unconfirmed` only when the owner ticks the box ("they may already have received it").
- Website: starts at once. Key: needs an `Idempotency-Key`, is **held for approval**, replays on the same key, 409 on a different request under it, counts against the key's cap (429), key without `send:create` gets 403, no login 401.
- **No duplicate resend**: one failure can have only one live resend (checked and written under the same lock as sends; four simultaneous requests made one job and three 409s). A resend that failed, or was cancelled/rejected, frees the person again; one that was accepted or is still underway, or where the person opted out, does not.
- Works after the **group is deleted** or the **contact is edited or deleted**: it uses the saved copy of the number each message went to (the edited number was never messaged).
- Opt-out is still honoured at send time; caps are checked before the job exists and again before every message.
- The new job keeps `resend_of`, shows "resend of #N" in History, and appears in the job list like any other.
- History: details panel has **Resend failed (N)**, a confirmation with the number of people and the optional unconfirmed box, a toast with the new job number.

## Feasibility finding: delivery receipts
Inspecting the installed `wars` 0.1.4 (read only): `WhatsApp.send_text()` returns a message id and the client exposes `on_qr`, `on_pair_code`, `on_message`, `on_connected`, `on_disconnect`. There is **no receipt, delivered or read callback** anywhere in the package. We already store the id WhatsApp returns (`message_id`, shown in the job detail). Real delivery status is therefore not possible until `wars` adds receipts; "accepted by WhatsApp" is the strongest truthful statement, and the UI and API now say exactly that. Nothing was built for receipts.

## Regression (all pass)
smoke_sending 22/22 (DS-05/DS-06 updated: a hung send is now `unconfirmed`), smoke_phone_time, wa_health 21/21, restart 15/15, agent_api 61/61, agent_send 36/36, history_retention 23/23, hardening 47/47, check_api_docs, vitest 24/24 (4 new), tsc clean.

## Limits and open items
- `include_unconfirmed` is also allowed to keys (the owner still approves the held job); say if keys should be website-only for that.
- The History resend dialog and the badges are type-checked and unit-tested, not yet looked at in a browser.
- Old crashed jobs cannot tell which recipient was in flight: all their `interrupted` rows become `unconfirmed` at upgrade (conservative).
- The raw job `status` still says `failed` for a partly accepted job (kept for compatibility); read `outcome`.
- A resend repeats the original delays; a key's resend raises them to the key minimum.
