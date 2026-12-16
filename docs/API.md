# Watify API guide

Everything on the Groups page can be done from code: create, rename and delete groups, add, change, remove
and sync contacts, and ask Watify to send a message. **A message sent through a key is never sent on its
own: it waits until you approve it on the website** (section 4).

- **Base URL:** `http://localhost:8000` (the backend; the website is on port 3000).
- **Format:** JSON in and out. Times are UTC and end in `Z`.
- **Try it:** sign in to the website, then open `http://localhost:8000/api/docs`.

## 1. Keys

Open **API** in the website menu, name the key (for example `Grok bot`), tick what it may do, choose when it
expires and press **Create key** (no password is asked; being signed in is enough). The key is shown **once**. Watify keeps only a
fingerprint, so a lost key cannot be recovered; use **Replace** to get a new one.

- Make one key per agent. **Revoke** switches one off immediately. **Replace** issues a new key with the same name and permissions and revokes the old one.
- A new key defaults to read-only permissions (`groups:read`, `jobs:read`, `wa:read`). Tick the rest on purpose.
- Keys expire after 90 days unless you choose otherwise.
- Every change made with a key, and every refused request, is listed under **Recent activity** on the API page.
- The old `WATIFY_API_KEY` in `.env` is **retired** and no longer works.

Send the key on every request, in a header (never in the body or the address):

```
X-API-Key: wfy_...
Authorization: Bearer wfy_...
```

```bash
export WATIFY=http://localhost:8000
export KEY=wfy_your_key_here
curl -s $WATIFY/api/whoami -H "X-API-Key: $KEY"
```

### What a key can never do

These need you signed in on the website, and a key gets `403 session_only`: manage keys or read the audit
log, change your account, send a test to any number, and unlink WhatsApp. A key also cannot start pairing a
phone and never sees the QR code or pair code.

### Permissions (scopes)

| Scope | Allows |
|---|---|
| `groups:read` | List and view groups, and the do-not-message list. Phone numbers are shown hidden (`91XXXXXX3210`) unless the key also has `contacts:read`. |
| `contacts:read` | See full phone numbers. |
| `groups:write` | Create and rename groups. |
| `groups:delete` | Delete groups. Nobody can delete a group that still has waiting, held or running messages (`409 group_has_active_jobs`); the history of past sends is kept. |
| `contacts:write` | Add, bulk-add, change, remove and sync contacts. |
| `jobs:read` | List jobs and see per-recipient results. |
| `jobs:cancel` | Cancel jobs **created by the same key** (`403 not_your_job` otherwise). |
| `wa:read` | See the WhatsApp state. |
| `wa:control` | Reconnect the saved session, disconnect, send a test message to yourself. |
| `send:create` | Ask to send or schedule a message to a group, or to resend a finished job's failed recipients. Held until you approve it on the website. |
| `optout:write` | Add a number to the do-not-message list. |

A request without the needed scope gets `403 insufficient_scope` and the scope's name.

## 2. Endpoints

| Method and path | Scope | What it does |
|---|---|---|
| `GET /api/health` | none | Is the backend up. |
| `GET /api/ready` | none | Can it work right now: `200 {"ready": true, "checks": {"database": "ok", "scheduler": "ok"}}`, or `503` with the failing check set to `error`. For load balancers and uptime monitors. |
| `GET /api/whoami` | any key | Which key this is and its scopes and expiry. |
| `GET /api/groups` | groups:read | List groups, each with `contact_count` and `consent_missing` (contacts with no consent record). `?name=Bootcamp Jan` finds one by name (capitals ignored); returns a list, empty if none. |
| `POST /api/groups` | groups:write | `{"name": "Bootcamp Jan"}` returns 201, or `409 group_name_taken`. |
| `GET /api/groups/{id}` | groups:read | A group with its contacts. |
| `PATCH /api/groups/{id}` | groups:write | `{"name": "..."}` renames. |
| `DELETE /api/groups/{id}` | groups:delete | Deletes the group and its contacts; 204. **The send history is kept**: its jobs stay in `GET /api/jobs` with `group_deleted: true` and the group's old name, and every recipient's name and number as they were. A group with a held, waiting or running job cannot be deleted, by a key or on the website (`409 group_has_active_jobs`, with the job ids). |
| `POST /api/groups/{id}/contacts` | contacts:write | `{"name": "Asha", "phone": "+919876543210"}`. Optional consent record: `"consent_source"` (`signup_form`, `in_person`, `phone_call`, `existing_customer`, `whatsapp_inquiry`, `imported_with_consent`, `other`), `"consent_at"` (a time with its zone; default now) and `"consent_note"` (up to 200 characters). `409 duplicate_contact` if the number is already in the group. |
| `GET /api/contacts` | contacts:read | **Find a person in every group:** `?q=` is part of a name (capitals ignored) or at least 3 digits of a number (`?q=95915`, spaces and `+` are ignored). Returns a list of contacts, each with `group_id` and `group_name`, sorted by group then name; the same person in three groups appears three times. `?limit=` up to 200 (default 50). `422` if `q` is under 2 characters. To remove someone from a group, use the delete below with that `group_id` and the contact `id`. |
| `POST /api/groups/{id}/contacts/bulk` | contacts:write | `{"contacts": [...]}` up to 20; skips numbers already there. |
| `PATCH /api/groups/{id}/contacts/{cid}` | contacts:write | Change `name`, `phone` and/or the consent fields. |
| `DELETE /api/groups/{id}/contacts/{cid}` | contacts:write | Remove one contact. 204. |
| `PUT /api/groups/{id}/contacts` | contacts:write | **Sync**: make the group equal a list (section 3). |
| `POST /api/send` | send:create | Ask to send a message (section 4). Needs an `Idempotency-Key` header. |
| `GET /api/jobs` | jobs:read | Recent jobs, newest first. Filters: `?status=awaiting_approval`, `?group_id=1`, `?limit=50`, `?before=<job id>`. |
| `GET /api/jobs/summary` | jobs:read | Exact counts straight from the database: `{"sent_24h": 284, "jobs_24h": 296, "jobs_since": null}`. `sent_24h` is what the daily cap counts. Add `?since=2026-12-14T00:00:00+05:30` (any zone-aware time) to get `jobs_since`, the jobs created since then. Use this instead of adding up `GET /api/jobs`, which is capped at 500 rows.|
| `GET /api/jobs/{id}` | jobs:read | One job with each recipient's result. |
| `DELETE /api/jobs/{id}` | jobs:cancel | Cancel a job created by this key that has not finished (held, scheduled or running). |
| `POST /api/jobs/{id}/resend` | send:create | Send again to the recipients of a **finished** job whose send **failed**. Body `{"include_unconfirmed": false}` (optional). Needs an `Idempotency-Key` from a key; the new job is held for approval like any key send. People who were accepted, skipped, opted out, or already have a resend underway or delivered are left out; so are `unconfirmed` ones unless `include_unconfirmed` is true. Works after the group or contact was deleted or edited (it uses the saved copy of who each message went to). Returns the new job (`resend_of` = the original). `409 job_not_finished`, `409 nothing_to_resend`, `429` over the cap. |
| `POST /api/jobs/{id}/approve` | website only | The owner releases a held job. A key gets `403 session_only`. |
| `POST /api/jobs/{id}/reject` | website only | The owner refuses a held job; nothing is sent. |
| `GET /api/optout` | groups:read | The do-not-message list. |
| `POST /api/optout` | optout:write | `{"phone": "+919876543210", "note": "asked to stop"}`. Adding twice is harmless. |
| `DELETE /api/optout/{phone}` | website only | Only the owner can take a number off the list. |
| `GET /api/privacy/info` | website only | `{"retention_days": 0, "session_encrypted": true}`: how long history is kept (`0` = until deleted) and whether the linked WhatsApp session is stored encrypted. |
| `GET /api/export` | website only | Everything Watify stores as one JSON file (groups, contacts, every job with its recipients, the do-not-message list, key names and scopes without secrets, the audit trail). |
| `POST /api/privacy/erase` | website only | `{"phone": "+919876543210", "confirm": true}` removes that person's number and name from contacts, from every job's recipient history and from the audit trail; job counts stay correct, the do-not-message entry (if any) is kept. Returns what was removed. Without `confirm: true` it is `422`. |
| `GET /api/wa/state` | wa:read | `{"state": "ready", "session_saved": true, "link_lost": false, "problem_code": null, ...}`. When the link drops unexpectedly `link_lost` is true with `lost_since`, and `problem_code` is `link_lost` (Watify is retrying) or `relink_needed` (the phone removed the device; the owner must scan a new QR). `problem` is a sentence for people. |
| `POST /api/wa/connect` | wa:control | Reconnect the saved session. A key cannot send a `phone`; with no saved session: `409 no_saved_session`. |
| `POST /api/wa/disconnect` | wa:control | Disconnect (stays off after a restart until reconnected). |
| `POST /api/wa/test/self` | wa:control | Send a test message to your own number. |

### Phone numbers

Always include the country code: `+919876543210`, `91 98765 43210` and `+91-98765-43210` are the same person.
A bare 10-digit number is refused with `422` unless the server has `WATIFY_DEFAULT_COUNTRY_CODE` set.
A group holds at most 20 contacts by default (`WATIFY_GROUP_MAX_CONTACTS`); going over is `409 group_full`.

## 3. Sync a whole list (recommended)

`PUT /api/groups/{id}/contacts` makes the group equal the list you send. It is **safe to repeat**.

```bash
curl -s -X PUT $WATIFY/api/groups/1/contacts -H "X-API-Key: $KEY" -H "Content-Type: application/json" -d '{
  "contacts": [
    {"name": "Asha", "phone": "+91 98765 43210"},
    {"name": "Ravi", "phone": "+14155552671"}
  ],
  "remove_missing": true,
  "dry_run": false
}'
```

```json
{"created": 1, "updated": 0, "unchanged": 1, "removed": 0, "dry_run": false, "contacts": [ ... ]}
```

- People are matched by phone number after cleaning. A new number is added; a changed name is updated.
- `remove_missing` (default `false`): remove anyone in the group who is not in your list.
- `dry_run` (default `false`): report what would change and write nothing. Use it to check before a destructive sync.
- Every row is checked first. If any row is bad, **nothing changes** and you get `422 sync_rejected` listing the rows.

Typical agent flow: `GET /api/groups?name=...`, create the group if the list is empty, then sync.

## 4. Sending with a key

```bash
curl -s -X POST $WATIFY/api/send -H "X-API-Key: $KEY" -H "Idempotency-Key: bootcamp-jan-2026-reminder-1" \
  -H "Content-Type: application/json" -d '{
  "group_id": 1,
  "message": "Bootcamp starts Monday 7 pm. See you there!",
  "schedule": "now",
  "min_delay_s": 5, "max_delay_s": 10
}'
```

The answer is `201` with `"status": "awaiting_approval"`. **Nothing has been sent.** The job shows on the
website's History page with the key's name, the message and the people; you press **approve** or **reject**.
Approve sends it (now, or at its scheduled time); reject sends nothing.

- **Who gets it is fixed when it is asked for.** People added to or removed from the group afterwards do not change an approved send.
- **`Idempotency-Key` is required** (8 to 128 letters, digits or `. _ : -`). If a request times out, repeat it with the same key and body: you get the same job back (`200`, header `Idempotent-Replay: true`), never a second one. Keys are remembered per API key, so two agents cannot clash. Reusing a key with a different message is `409 idempotency_conflict`. Make a new key for each new message.
- **Fields.** `group_id`, `message` (1 to 4096 characters), `schedule` (`"now"`, or a time that **includes its zone**, such as `2026-12-12T18:00:00+05:30` or `...Z`; a time without a zone is refused, and so is one in the past), and optionally `min_delay_s` and `max_delay_s` (each up to 300). Each pause is random between the two.
- **Pauses.** A key must leave at least 5 seconds between messages (`422 delay_too_short`). If you leave the delays out, 5 and 30 seconds are used.
- **STOP replies are honoured.** When a person Watify already knows (a contact, or someone it has messaged) answers with a plain request to stop (`STOP`, `stop all`, `unsubscribe`, `opt out`, `please stop`, `remove me`, any capitals or punctuation), their number goes on the do-not-message list with source `stop_reply`, and they get one short confirmation (turn it off with `WATIFY_OPTOUT_REPLY=false`). Only an exact short request counts, so "I will not stop buying" does nothing. `START` brings back someone who unsubscribed this way, never someone the owner added. Group chats, the owner's own messages and senders that are not a phone number are ignored. Not handled: other languages, and numbers WhatsApp shows as a hidden id instead of a phone number. For those, add the number by hand (`POST /api/optout`, or on the website).
- **Consent.** Each contact can carry where and when the person agreed to be messaged (see the contacts rows above). It is optional. Set `WATIFY_REQUIRE_CONSENT=true` and a contact with no record is skipped (recipient status `skipped`, error `no_consent`).
- **Alert when WhatsApp drops.** Set `WATIFY_ALERT_WEBHOOK_URL` to an address that accepts a JSON POST (Slack and Discord incoming webhooks, ntfy, Zapier and similar). Watify sends `{"event", "text", "content", "at"}` once when the link is lost, once when it is back, and once if WhatsApp was unlinked from the phone (a new QR scan is needed). The same address also hears when a send made with a key is **held for approval** (which key, which group, how many people) and when any send **finishes** (counts of sent, failed, not confirmed and skipped). These messages never contain phone numbers or the message text. A bot can use that address, or the website's History page, to know when the owner has acted. It never blocks sending or reconnecting, and sends nothing when the setting is empty.
- **Limits.** In any 24 hours: 100 messages in total and 50 per key (`WATIFY_DAILY_CAP_GLOBAL`, `WATIFY_DAILY_CAP_PER_KEY`). Messages still waiting count as used, so queueing cannot get around it. The website's own sends count toward the total too, and are refused when it is reached. Over the limit is `429 daily_cap`, with `limit`, `used`, `requested` and which limit (`"this key"` or `"all messages"`).
- **Do-not-message list.** Numbers on it are skipped (recipient status `skipped`, error `opted_out`), checked just before each message, so a number added while a job runs is still honoured. This applies to every send, including the website's.
- **Pressing Send twice.** An identical send from the website (same group, message and time) within 20 seconds of another is answered with the first job (`200`, header `Idempotent-Replay: true`) instead of a second one, so a double click, a retry or a second tab cannot message everyone twice. A cancelled job does not count, and after 20 seconds the owner can send the same message again on purpose. `WATIFY_DUPLICATE_SEND_WINDOW_S` changes the window; `0` turns it off. Sends by a key use their `Idempotency-Key` instead.
- **One job at a time.** Jobs never send together; later ones wait their turn.
- **Not approved in time.** A held job with a schedule whose time passes before you approve it is `missed` and never sent late.
- **Cancel.** A key can cancel its own job with `DELETE /api/jobs/{id}`; recipients not yet messaged become `skipped`.
- Poll `GET /api/jobs/{id}`: `awaiting_approval`, then `scheduled` or `pending`, `running`, and finally `completed`, `failed`, `cancelled` (you rejected it, or it was cancelled) or `missed`.

**What the results mean.** WhatsApp only tells us that it *accepted* a message, not that it was delivered or read (the client library has no receipts), so `sent` is not proof of delivery.
- Recipient `status`: `sent` (accepted by WhatsApp, with its `message_id`; delivery is not confirmed), `failed` (refused, or never attempted: certainly not sent), `unconfirmed` (WhatsApp gave no answer, or the backend stopped while this message was being sent: it may or may not have arrived, do not assume either), `skipped` (deliberately not sent: opted out, rejected, cancelled), `pending`.
- `counts` always add up: `total = pending + sent + failed + unconfirmed + skipped`.
- `outcome` (only once the job has finished): `all_accepted`, `partly_accepted` (some accepted, some failed or unconfirmed), `none_accepted`, `unconfirmed` (nothing accepted but some may have gone out), `nothing_sent` (cancelled, missed or all skipped). The raw job `status` is `failed` if any recipient failed or is unconfirmed, so read `outcome` and `counts` rather than `status` alone.
- After a backend crash mid-send, only the first recipient that was still waiting can have been in flight: it becomes `unconfirmed`; the rest become `failed` with "nothing was sent". Old rows are converted the same way at upgrade.
- Messages that are `unconfirmed` count toward the daily cap, because they may have gone out.
- `GET /api/jobs/{id}` also returns `resendable` (`failed`, `unconfirmed`): how many a resend would pick up now.

Suggested rollout: keep using approval for a couple of weeks and watch the History page before trusting an agent more.

## 5. Errors

Every error has the same envelope: a short machine code in `error`, a sentence in `detail`, the `request_id`
(see below), and sometimes extra fields. Test on `error`, show `detail` to a person. The OpenAPI document
(`GET /api/openapi.json`, readable with any valid key or the website login) declares this as the `ApiError` schema on every operation's error statuses. Real answers:

```json
{"error": "group_not_found", "detail": "Group not found.", "request_id": "3f9a..."}
{"error": "group_full", "detail": "Group full.", "max": 20}
{"error": "duplicate_contact", "detail": "Asha already has this number in the group", "contact_id": 1}
{"error": "insufficient_scope", "scope": "groups:delete", "detail": "this key does not have the 'groups:delete' scope"}
{"error": "auth_required", "detail": "api key invalid"}
{"error": "rate_limited", "detail": "5 per 1 minute", "retry_after": 60}
{"error": "too_many_failed_keys", "detail": "Too many wrong API keys from this address. Try again in 899 seconds."}
{"error": "daily_cap", "scope": "this key", "limit": 50, "used": 38, "requested": 19, "detail": "..."}
{"error": "sync_rejected", "detail": "Sync rejected.", "reasons": [{"index": 0, "reason": "phone has no country code (3 digits); ..."}]}
{"error": "not_found", "detail": "Not Found"}
```

A refused value is `422` with `error` `validation_error`, a `detail` sentence and a `fields` list that says which
field is wrong. A value a route refuses (a phone number with no country code) uses the same shape, with the
field named `request` when no single field is to blame:

```json
{"error": "validation_error", "detail": "name: String should have at least 1 character",
 "fields": [{"field": "name", "message": "String should have at least 1 character"}], "request_id": "3f9a..."}
```

An unknown path (`404`) or a wrong method (`405`) answers in the same envelope, with `error` `not_found` or `method_not_allowed`.

The `detail` of a `401` says why: `api key invalid`, `api key revoked` or `api key expired` (with no key at all it says `missing watify_session cookie`, because the website uses a cookie). A sync that would push a group over its limit is `409 group_full` with `max` and `would_have`.

Every reply carries an `X-Request-ID` header, and every JSON error body carries the same value as `request_id`. Quote it when you report a problem: it is in the server log next to the failure (`rid=...`). You may send your own `X-Request-ID` (8 to 64 letters, digits, `.`, `_` or `-`) and it is echoed back; anything else is replaced.

| Status | Meaning |
|---|---|
| 400 | Missing or malformed `Idempotency-Key`. |
| 401 | Missing, wrong, revoked or expired key. |
| 403 | The key lacks the scope (`insufficient_scope`), the action is for the website only (`session_only`), or it is another key's job (`not_your_job`). |
| 404 | `group_not_found`, `contact_not_found`, `job_not_found`. |
| 409 | `group_full`, `group_name_taken`, `duplicate_contact`, `group_has_active_jobs`, `no_saved_session`, `idempotency_conflict`, `not_awaiting_approval`, `job_not_finished`, `nothing_to_resend`. |
| 422 | Invalid input: a phone without a country code (the sentence is in `error`), `group_has_no_contacts`, `schedule_invalid`, `schedule_in_past`, `delay_too_short`, `phone_not_allowed` (a key may not start pairing), `sync_rejected`, `number_out_of_range` (a number too large for the database, such as an id of 99999999999999999999), or a missing or too-long field (FastAPI's format). |
| 429 | `daily_cap` (section 4); more than 5 send requests a minute (wait and retry); or ten wrong keys within 10 minutes from one address locks that address out of key requests for 15 minutes (`too_many_failed_keys`; the `Retry-After` header says how long), even for a correct key. The send limit answer (`rate_limited`) gives `retry_after` in seconds. Your website login is not affected. |
| 503 | Temporary, nothing was saved, try again: `database_busy` (the database was locked for more than 5 seconds) or `storage_unavailable` (the server's disk is full or read-only). Both carry `retry_after` and a `Retry-After` header. `auth_not_configured` means the server has no valid app secret; `GET /api/ready` also answers 503 when the app cannot work. |

## Privacy and retention

- **Keeping history.** Nothing is deleted unless the owner sets `WATIFY_RETENTION_DAYS` (default `0`, keep everything). With a number, finished jobs (with their recipients) and audit rows older than that are deleted at start-up and then daily at 03:15 server time. Waiting, running and awaiting-approval jobs, groups, contacts and the do-not-message list are never purged.
- **Export and erase** are in the endpoint table above and in `backend/scripts/privacy.py` (`export`, `erase`, `purge`). After an erase or a purge the freed pages are zeroed and the write-ahead log is truncated, so the deleted text is not left in the database file.
- **Audit trail.** A phone number in a request path (for example `DELETE /api/optout/...`) is stored shortened (`91XXXXXX1234`).
- **WhatsApp session.** Set `WATIFY_SESSION_ENCRYPTION_KEY` (install.sh does) to store the linked-device session encrypted inside `app.db`. Without it the session is a plain file, `whatsapp.db`, and the log says so at start-up.
- **Backups** (`backend/scripts/backup.py`) leave out that plaintext file by default and can be encrypted with `--encrypt` and `WATIFY_BACKUP_PASSPHRASE`.

## 6. Connection problems and reconnecting

If WhatsApp drops while Watify runs, Watify notices (by the disconnect event, or by checking every
`WATIFY_WA_PROBE_S` seconds), shows a banner on every page, and reconnects after 5, 15, 45, 120 and 300
seconds (`WATIFY_WA_RECONNECT_DELAYS`). If WhatsApp answers with a request for a new QR, the phone removed the
device: `problem_code` becomes `relink_needed`, retrying stops, and sends fail at once with
`wa_not_ready:relink_needed` instead of waiting. A send fails the same way with `wa_not_ready:manual_disconnect`
after the owner pressed Disconnect. `GET /api/health` has a `whatsapp` field (`ready`, `lost`,
`relink_needed`, `pairing`, `disconnected`) for uptime monitors.

### Reconnecting after a restart

Link the phone once on the website (**Connect**). After a restart Watify reconnects by itself, with no new QR
code. Pressing Disconnect (website or API) is remembered, and Watify stays offline until you connect again.
`WATIFY_WA_AUTO_CONNECT=false` turns this off.

## 7. For an AI agent, and ready-made scripts

`docs/GROK_SKILL.md` is a short instruction file to give an agent (Grok or any other): the rules it must follow, the usual jobs, and how to read errors. `backend/scripts/check_api_docs.py` fails if this guide and the code's routes or permissions drift apart.

- `scripts/agent_add_contacts.py`: add people to a group from a CSV file or the command line (`--dry-run` to preview, `--create` to make the group).
- `scripts/agent_send_test.py`: ask to send a message to a group, then wait while you approve it on the History page.

Both need only Python and the `WATIFY_KEY` environment variable; run either with `--help`.

## 8. Python example

Needs `pip install requests`.

```python
import os, requests

S = requests.Session()
S.headers["X-API-Key"] = os.environ["KEY"]
BASE = "http://localhost:8000"

def ensure_group(name, people):
    found = S.get(f"{BASE}/api/groups", params={"name": name}).json()
    gid = found[0]["id"] if found else S.post(f"{BASE}/api/groups", json={"name": name}).json()["id"]
    r = S.put(f"{BASE}/api/groups/{gid}/contacts", json={"contacts": people, "remove_missing": True})
    r.raise_for_status()
    return gid, r.json()

gid, result = ensure_group("Bootcamp Jan", [{"name": "Asha", "phone": "+919876543210"}])
print(result["created"], "added")
```
