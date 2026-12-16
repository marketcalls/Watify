# Watify agent API, phase 3: docs, agent instructions, drift check

Date: 2026-12-11. Auto-approve mode was deliberately left out (owner decision; revisit after about two
weeks of approval-mode use).

## Done
- **Guide verified against the code.** `docs/API.md` corrected (default delays 5 and 30 s, job statuses, send fields, send rate limit, no "reply STOP" example) and its error section rewritten from real responses. 33 error cases were exercised on a throwaway backend; one real bug found and fixed (a key could delete a group holding a job awaiting approval, `6ac31a1`).
- **Docs gated behind login:** `/api/docs`, `/api/openapi.json` (phase 1), each operation carries its key scope or "browser login only".
- **Job filters:** `status`, `group_id`, `limit`, `before` (phase 2).
- **`docs/GROK_SKILL.md`:** short instruction file for an agent: rules (no reply handling, owner approves, retry with the same Idempotency-Key, respect limits, never guess numbers), the two usual jobs, an error table.
- **Drift check `backend/scripts/check_api_docs.py`:** compares the endpoint table and permissions table with the app's routes and scopes. Verified to catch a missing row, a wrong scope and a ghost row (3 injected faults, 3 reported). Passes now: 21 key-callable routes, 25 documented rows, 11 scopes.

## Not done
- Auto mode (by decision).
- The two helper scripts in `scripts/` are not committed (owner decision).
- The drift check is not wired into CI or a Makefile target; run it by hand.
