# Watify compliance eval loop: STOP replies, consent, alert outside the app

| | |
|---|---|
| **Date** | 2026-12-15 |
| **Scope** | The three compliance gaps left open by the 2026-12-11 fit report: C-01 (a STOP reply is honoured), C-03 (consent recorded), C-04 (told outside the app when the WhatsApp link drops) |
| **Method** | Same as the earlier loops: baseline on the committed code, fix, re-run, per-check diff, regression. 25 checks, weights Must 3 / Should 2 / Could 1 |
| **Eval** | `evals/compliance/compliance_eval.py` (runner `run_compliance_eval.sh old|new OUT.json`). Real `WaSingleton`, sender and API against a fake WhatsApp layer, plus a local receiver for the alert. Nothing real is sent |
| **Result** | **34% (8 of 25) to 100% (25 of 25).** All 6 Must failures cleared, nothing got worse |

## 1. What was missing

- **C-01.** Watify never read replies. Someone answering STOP stayed on the list and was messaged again; the owner had to add the number by hand.
- **C-03.** A contact was a name and a number. There was no record of who agreed to be messaged, where, or when, and no way to see how many contacts had none.
- **C-04.** A lost WhatsApp link showed a banner in the app and in `/api/health`. An owner who was not looking at the page learned of it when customers complained.

## 2. What was built

**STOP replies** (`backend/app/replies.py`, hooked into the incoming-message handler):
- An exact short request counts: `stop`, `stop all`, `unsubscribe`, `opt out`, `please stop`, `remove me` and similar, any capitals or punctuation. "I will not stop buying", "bus stop" or "stopwatch sale?" do nothing.
- The number goes on the do-not-message list with source `stop_reply`; the next send skips it (checked just before each message, as for every opt-out).
- The person gets one short confirmation saying how to come back. A repeated STOP sends nothing more. `WATIFY_OPTOUT_REPLY=false` turns the confirmation off.
- `START` brings back someone who unsubscribed this way, never someone the owner added by hand.
- Ignored on purpose: group chats, the owner's own messages, images, senders that are not a phone number (WhatsApp's hidden ids), and numbers Watify has never had as a contact or messaged (so a stranger cannot grow the list).
- A malformed incoming message can never take the connection down (the handler never raises).

**Consent** (`Contact.consent_source`, `consent_at`, `consent_note`; columns added to existing databases on start):
- Set when adding or editing a contact, from the website or with a key (`contacts:write`): `signup_form`, `in_person`, `phone_call`, `existing_customer`, `whatsapp_inquiry`, `imported_with_consent`, `other`. A source without a date means "now". Anything else is refused with 422.
- Optional, so nothing existing breaks. `GET /api/groups` now says how many contacts have none (`consent_missing`); the Groups page has an "Agreed to messages" choice, an "Agreed" column and a plain-words notice with the count; the data export includes it.
- `WATIFY_REQUIRE_CONSENT=true` makes a send skip contacts with no record (`skipped`, `no_consent`). Off by default, because every existing contact has none.

**Alert outside the app** (`backend/app/alerts.py`): `WATIFY_ALERT_WEBHOOK_URL` takes any address that accepts a JSON POST (Slack and Discord webhooks, ntfy, Zapier). One message when the link is lost, one when it is back, one if WhatsApp was unlinked from the phone (a new QR scan is needed). It runs in the background with a 5 second limit, never blocks sending or reconnecting, logs `alert sent` or `alert failed`, sends nothing when no address is set, and keeps phone numbers out of the text.

## 3. Per-check result

| ID | Tier | Check | Baseline | After | Change |
|---|---|---|---|---|---|
| CP-01 | M | a STOP reply from a contact puts that number on the do-not-message list | FAIL | PASS | fixed |
| CP-02 | M | the list records that it came from the reply (so the owner can tell it from one they added) | FAIL | PASS | fixed |
| CP-03 | M | the next send skips that person and still messages the others | FAIL | PASS | fixed |
| CP-04 | M | the usual ways of saying it work (any capitals, punctuation, 'unsubscribe', 'opt out', 'stop all', 'please stop') | FAIL | PASS | fixed |
| CP-05 | M | an ordinary message that merely contains the word does not unsubscribe anyone | PASS | PASS | kept |
| CP-06 | S | STOP in a group chat, an echo of the owner's own message, an image, or an unreadable sender is ignored | PASS | PASS | kept |
| CP-07 | S | a stranger we never messaged cannot fill the list (only known numbers are recorded) | PASS | PASS | kept |
| CP-08 | S | the person gets one short confirmation that says how to come back, and a repeated STOP does not send another | FAIL | PASS | fixed |
| CP-09 | S | START brings back a number that unsubscribed by reply, but never one the owner added | PASS | PASS | kept |
| CP-10 | M | an odd or broken incoming message never takes the connection down | PASS | PASS | kept |
| CN-01 | M | a contact can be saved with where and when they agreed, and it reads back | FAIL | PASS | fixed |
| CN-02 | S | a contact with no consent record is still accepted but shows as 'not recorded' | PASS | PASS | kept |
| CN-03 | S | the group list says how many contacts have no consent record | FAIL | PASS | fixed |
| CN-04 | C | an over-long or unknown consent source is refused with a clear message (422) | FAIL | PASS | fixed |
| CN-05 | S | the data export includes each contact's consent record | FAIL | PASS | fixed |
| CN-07 | S | a contact written by a script or an older release (no consent columns) is accepted and reads as 'not recorded' | FAIL | PASS | fixed |
| CN-06 | C | an owner who switches on 'require consent' has contacts without a record skipped, with the reason shown | FAIL | PASS | fixed |
| AL-01 | M | when the link drops, the configured address is told (a JSON message with a text line) | FAIL | PASS | fixed |
| AL-02 | S | the message says what happened in plain words and names the app, with no phone numbers | FAIL | PASS | fixed |
| AL-03 | S | while it stays down it is told once, not at every check | FAIL | PASS | fixed |
| AL-04 | S | when the link is back, a second short message says so | FAIL | PASS | fixed |
| AL-05 | M | an address that never answers cannot freeze the app or stop it reconnecting | PASS | PASS | kept |
| AL-06 | S | an address that answers with an error is tolerated (logged, no crash, link still recovers) | PASS | PASS | kept |
| AL-07 | S | with no address configured nothing is sent anywhere | FAIL | PASS | fixed |
| AL-08 | C | the log has a line when an alert was sent or could not be sent | FAIL | PASS | fixed |

Some checks passed on the baseline because the old code did nothing in those cases (an ordinary message, a group STOP, a broken message, an unresponsive address). They stay in the eval as guards: the new code must keep doing nothing there.

## 4. Found by the regression

The performance suite failed after the first version of the consent change: `NOT NULL constraint failed: contact.consent_source`. A fresh database made the new column NOT NULL with no default, so any row written by a script or an older release was refused. Both text columns now carry a database-level default (`''`), and `CN-07` guards it. This is the kind of break the full regression exists to catch; the compliance suite alone did not see it.

## 5. Eval note

AL-04 first failed for an eval reason: the test ladder for reconnecting (1 s, 2 s) was used up while the link was held down, so the link never came back by itself. The eval now has the owner press Connect, as they would. No product change.

## 6. Still open in this area

- STOP in other languages, and replies from numbers WhatsApp shows as a hidden id, are not recognised; the owner adds those by hand. The list of phrases is `STOP_PHRASES` in `replies.py`.
- The alert goes to a web address. There is no e-mail or SMS option; most chat and push services accept a webhook.
- Consent is a record, not proof: it says what the owner told Watify. Watify cannot check it.

## 7. Regression

All run on the final code of this loop, on throwaway servers.

| Suite | Result | Suite | Result |
|---|---|---|---|
| smoke_sending | 22/22 | agent_api | 61/61 |
| smoke_phone_time | pass | agent_send | 36/36 |
| smoke_auth | pass | history | 23/23 |
| wa_health | 21/21 | status_resend | 36/36 |
| restart | 15/15 | hardening | 47/47 |
| compliance (new) | 25/25 | security | 36/36 |
| check_api_docs | docs match code | production_readiness | 29/29 |
| tsc | clean | robustness | 25/25 |
| vitest | 34/34 | performance | 20/20 (after the default fix) |
| biome lint | 0 errors, 4 warnings | privacy | 19/19 |

`evals/run_regression.sh` now runs all of this in one command (about 15 minutes) and prints one line per suite.
