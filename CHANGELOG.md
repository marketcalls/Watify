# Changelog

What changed in each Watify release, in plain language. Newest first. The version is set in
`backend/app/__init__.py` (and kept the same in `backend/pyproject.toml`, `frontend/package.json` and the two
lock-files; `backend/tests/test_release.py` checks this). Each release is a git tag, for example `v0.1.0`.

To go back to an earlier release on a server: `sudo install/rollback.sh <release>` (see README, "Updating and going back").

To make a release: write the changes under `[Unreleased]`, then run `python scripts/bump_version.py x.y.z`. It updates every file above and turns `[Unreleased]` into the new section. Then run the tests, commit, and tag (the script prints the exact commands).

## [Unreleased]

### Added
- **Find a person.** The Groups page has a search box that looks through every group by part of a name or at least 3 digits of a number, shows which groups each match is in, and removes the person from one group (after a confirm). The same search is available to API keys with `contacts:read` as `GET /api/contacts?q=`.

## [0.1.0] - 2026-12-16

The first tagged release: contact groups, immediate and scheduled WhatsApp sends, History, a single owner login, the Connect page and the installer, plus everything the audit "eval loops" added. Each area was measured with weighted checks, fixed, and re-measured; details and scores are in `docs/audit/`.

The code as it stood before the eval loops is commit `3002b3b` (`origin/main` at that time). To run that older code: `sudo install/rollback.sh 3002b3b`. The database stays; the newer tables and columns are ignored by the older code.

### Added
- **STOP and START replies.** A person who replies STOP is put on the do-not-message list automatically; START takes them off again (only if they were added by a STOP reply).
- **Consent records.** Each contact can carry where and when the person agreed to be messaged. The Groups page shows it. An optional setting (`WATIFY_REQUIRE_CONSENT`) skips contacts with no record.
- **Alerts outside the app.** An optional webhook (`WATIFY_ALERT_WEBHOOK_URL`) is told when the WhatsApp link drops or returns, when a send made with an API key waits for approval, and when a send finishes. It carries counts only, never phone numbers or message text.
- **API keys for bots and agents**, with named scopes, an expiry, an audit log and owner approval for sends. A key can only send with an `Idempotency-Key` and a minimum delay between messages.
- **Resend to failed recipients**, and truthful job status (accepted, failed, not confirmed, skipped, opted out).
- **Privacy tools**: export my data, erase a person, retention, and encrypted backups.
- **A guard against double sends from the website**: the same message to the same group within 20 seconds returns the first job.
- **`backend/.env` is created on the first start**, with a fresh app secret and WhatsApp-session encryption key. An existing file is never changed.
- **`install/rollback.sh`**, and `update.sh` now remembers a rollback so it cannot silently move you forward again.
- Backup and restore (`scripts/backup.py`), `/api/ready`, request ids on every response.

### Changed
- **One error format** (`{error, detail, request_id}`) on every API error, declared in the OpenAPI document.
- **No password is asked to create, replace or change an API key.** Being signed in is enough. An older client that still sends a password is accepted.
- **Sending is safer**: one failed recipient no longer stops the rest; interrupted jobs are repaired at start-up; the WhatsApp session reconnects by itself after a restart; a lost link is noticed and reported.
- **Faster pages**: job counts and the group list use single queries (the 200-request p95 went from 1.75 s to 0.17 s).
- **Phone layouts, contrast and keyboard use** were fixed on every page; the Groups page shows consent under the number on small screens.
- **Time zones and phone numbers**: every time ends in `Z` (UTC) and numbers are checked and normalised.
- **Database layout version** is recorded; an older release refuses to start on a newer database. A busy or full database answers `503` with `Retry-After`.
- `whatsapp.py` and `jobs.py` were split into smaller modules.

### Security
- Sign-in fails closed without an app secret; tokens are revoked on logout; dependencies, headers and cookies were hardened; oversized ids and short secrets are refused; the access log is redacted.
- The WhatsApp session can be stored encrypted (`WATIFY_SESSION_ENCRYPTION_KEY`); an existing plain session is migrated when a key is set.
- `pip-audit` and `npm audit` report no known issues.

### Tests
- 53 backend tests (pytest), 35 frontend unit tests, 7 browser end-to-end tests, and about 20 eval suites under `evals/`.

### Starting up
- Nothing to run when upgrading: the database is upgraded when the app starts (new tables and columns only; nothing is removed).
- Keep your `backend/.env`. A different session key makes the saved WhatsApp login unreadable (scan the QR code again).
