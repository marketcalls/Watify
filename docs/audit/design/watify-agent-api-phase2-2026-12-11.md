# Watify agent API, phase 2: sending with owner approval

Date: 2026-12-11. Builds on phase 1 (named, scoped keys; groups and contacts API).

## What was built
- **`send:create` scope.** A key may ask `POST /api/send`. The job is created `awaiting_approval`, nothing is scheduled, and the audience (phone and name per recipient) is copied into the job at that moment.
- **Approval.** `POST /api/jobs/{id}/approve` and `/reject` are browser-only (no scope, so keys get `403 session_only`). Each is one conditional UPDATE, so approve against reject, or two approvals, have exactly one winner. History page shows a violet badge, the key's name, approve and reject buttons.
- **Idempotency.** Required for keys (`Idempotency-Key`). Unique index on (key, idempotency key); same body replays the job (200 + `Idempotent-Replay`), a different body is 409; parallel retries make one job.
- **Delay floor.** Keys must leave at least 5 s between messages (`WATIFY_KEY_MIN_DELAY_S`); defaults 5 to 10 s. The website is unchanged.
- **Caps.** Rolling 24 h, 100 global and 50 per key (`WATIFY_DAILY_CAP_GLOBAL`, `WATIFY_DAILY_CAP_PER_KEY`). Sent plus still-waiting recipients count. Checked at creation (429 `daily_cap`) and again before each message.
- **Do-not-message list.** `opt_out` table; `GET/POST /api/optout` (scope `optout:write` to add), delete is owner only. Checked after each pause, just before the message, for every send including the website's.
- **Sender.** One job at a time (lock); sends the stored audience when present; cancel leaves no recipient `pending` (they become `skipped`); new `skipped` attempt status.
- **Recovery.** A held job whose scheduled time has passed beyond the grace period is marked `missed` at startup.
- **Job list filters:** `status`, `group_id`, `limit`, `before`.
- Database: new columns and tables are added automatically at startup.

## Results (throwaway backends and fake WhatsApp; nothing real was sent)
| Check set | Result |
|---|---|
| Phase 2 API eval (`agent_send_eval.py`, 34 checks) | 34/34 |
| Phase 1 API eval (61 checks, three updated for the grantable send scope) | 61/61 |
| Sending smoke with fake wars (18 old + 4 new) | 22/22 |
| Restart safety | 15/15 |
| Time zone and phone | all pass |
| Frontend tests / type check | 12/12 / clean |

## Notes and open items
- A running job is not stopped by the cap mid-way: its own recipients are already counted when it is accepted, so the cap only bites if other jobs grew the total after it. This is by design, and is covered by a check.
- The cap counts recipients, not jobs; a website send counts toward the global cap and can be refused by it.
- Per the owner's decision, auto-approve mode is not built; revisit after about two weeks of approval-mode use.
- Not run: browser click-through of the approve/reject buttons; a real approved send through WhatsApp.
- Group size limit left at 20 (`WATIFY_GROUP_MAX_CONTACTS`).
- Phase 3 (not started): Grok skill file, route-coverage test for the docs, optional auto mode.
