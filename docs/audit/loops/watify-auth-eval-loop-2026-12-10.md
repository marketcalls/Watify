# Watify — Auth Area: Eval Loop Run

| | |
|---|---|
| **Date** | 2026-12-10 |
| **Area** | Authentication and access control |
| **Branch** | `auth_eval_loop` in `C:\Openalgo_v2\Watify` (local, **not committed**) |
| **Result** | Auth eval **14 of 23 -> 23 of 23**. Full regression probe: **1 check changed (FAIL -> PASS), 0 regressions** across 83 checks. |
| **Context** | Follows `watify-requirements-eval-loop-2026-12-10.md`. This is the first area fixed from that report. |

> **Broader rating added 2026-12-11:** security, production-grade and robustness ratings (before and after this fix) are in section 9 of `watify-requirements-eval-loop-2026-12-10.md`. Auth alone is now 100%; overall security is 89% and capped by one open dependency finding.

---

## 1. How the loop ran

```
1. Baseline   run the auth eval on the unmodified code          -> 14 / 23
2. Change     fix only what a failing check points at
3. Re-run     same auth eval, same instances                    -> 23 / 23
4. Regress    re-run the full 83-check probe from the first audit, diff per check
5. Re-score   re-run the 32-check requirements probe, recompute the stage scores
```

The auth eval (`auth_eval.py`) uses three throwaway instances so that no check touches your live data: one normal (secret and API key set), one with no API key, one with no secret. Every check that now passes was shown to **fail on the old code first**, so each can fail.

---

## 2. Before and after

| ID | Check | Before | After |
|---|---|---|---|
| AU-01 | Register issues HttpOnly, SameSite=Lax cookies | PASS | PASS |
| AU-02 | No credentials is refused (401) | PASS | PASS |
| AU-03 | `alg=none`, wrong-key and garbage tokens refused | PASS | PASS |
| AU-04 | Cookie writes need `X-Requested-With` or the allowed Origin | PASS | PASS |
| AU-05 | Bad password and unknown user look identical | PASS | PASS |
| AU-05a | Login with the right password | PASS | PASS |
| AU-06 | Repeated failed logins are throttled | PASS | PASS |
| AU-07 | A valid `X-API-Key` authenticates a read | **FAIL** (401) | PASS |
| AU-08 | A valid `Authorization: Bearer` key authenticates a read | **FAIL** (401) | PASS |
| AU-09 | A key-authenticated write needs no browser CSRF header | **FAIL** (403) | PASS |
| AU-10 | A wrong key is refused, even when a valid cookie is also sent | **FAIL** (cookie request returned 200) | PASS |
| AU-11 | A key cannot reach `/api/auth/*` (account, profile) | PASS | PASS |
| AU-12 | With no key configured, no key value authenticates | PASS | PASS |
| AU-13 | Secret empty: data API refuses, health still answers | **FAIL** (200, 201, 200: open) | PASS (503, 503, 200) |
| AU-14 | After logout the access token stops working | **FAIL** (still 200) | PASS |
| AU-15 | After a password change the old access token stops working | **FAIL** (still 200) | PASS |
| AU-16 | Refresh issues a working access token | PASS | PASS |
| AU-17 | After logout the refresh token is refused | PASS | PASS |
| AU-17a | After a password change the old refresh token is refused | PASS | PASS |
| AU-18 | Login and register forms never put the password in the URL | **FAIL** (no `method`) | PASS |
| AU-19 | The API key never appears in the log | PASS | PASS |
| AU-20 | Key comparison is constant-time | PASS | PASS |
| AU-21 | Logout does not kill the API key | **FAIL** (key unsupported) | PASS |
| | **Total** | **14 / 23** | **23 / 23** |

---

## 3. What changed

Eight files, 148 lines added, 33 removed. Backend plus two one-attribute frontend edits.

| File | Change |
|---|---|
| `backend/app/auth_middleware.py` | Rewritten decision order: fail closed without a secret (503); accept a correct API key outside `/api/auth/`; refuse a wrong or empty key outright; check the session cookie's binding against the stored user. The database read runs in a worker thread. |
| `backend/app/identity.py` | New `presented_api_key()` reads `X-API-Key`, or `Authorization: Bearer`. Docstring corrected: it claimed the data API "runs fine" without a secret. |
| `backend/app/jwt_tokens.py` | Each access token now carries `rv`, a keyed fingerprint of the user's `refresh_secret`. `is_bound_to()` verifies it. Tokens without `rv` are refused. |
| `backend/app/csrf_middleware.py` | A correct API key outside `/api/auth/` skips the browser CSRF header check (no cookie, nothing to forge). A wrong key earns no exemption. |
| `backend/app/routers/auth.py` | New tokens carry the binding. `/me` and `/profile` enforce it too. |
| `backend/app/settings.py` | Comment on `api_key` updated to say how it is used. |
| `frontend/src/app/login/page.tsx`, `register/page.tsx` | `method="post"` on the form. |

### Why revocation needed no new storage
Logout and a credential change already rotated the user's `refresh_secret` (for refresh tokens). Binding each access token to that secret reuses it, so logout and password change now end the access token at once instead of letting it run to its 15-minute expiry.

---

## 4. What you will notice

1. **Everyone is signed out once.** Existing access tokens have no `rv`, so they are refused. Log in again after the backend restarts.
2. **A server with no `WATIFY_APP_SECRET` no longer serves the API.** Data requests get `503 auth_not_configured` (health and the auth endpoints still answer). Previously this state ran with no authentication. Your install has the secret set, so it is unaffected. A manual dev setup that never set one now needs it.
3. **A bot can use the key.** Send `X-API-Key: <key>` or `Authorization: Bearer <key>` (the value is `WATIFY_API_KEY` in `backend\.env`). No login, no cookies, no `X-Requested-With`. Example shape: `curl -H "X-API-Key: $WATIFY_API_KEY" http://127.0.0.1:8000/api/groups`. Keep the key out of chat, logs and git.
4. **A wrong key is a hard 401**, even if a valid session cookie rides along. This is deliberate: a bad credential is never quietly ignored.
5. **The key cannot touch the admin account.** `/api/auth/*` (profile, logout, session info) still needs a browser session.
6. **The login form can no longer leak the password into the address bar** if it is submitted before the page's JavaScript has loaded.
7. **Your live Watify is not running the new code.** It was stopped earlier and I did not restart it. Start it to pick up the changes.

---

## 5. Regression evidence

| Check | Result |
|---|---|
| Full 83-check probe from the first audit, before vs after, per check | **Exactly one change: A-17 FAIL -> PASS. No PASS became FAIL.** The 16 remaining FAILs are the same ones as before; 4 of them (W-01, W-02, W-03, J-19) are entries my own probe mis-specified, documented in the first report. |
| 32-check requirements probe, before vs after | **G-01 FAIL -> PASS.** S-01 and S-02 differ only because the probe compares stored strings; the real values were corrected by hand from the scheduler reading and nothing in this change touches scheduling. |
| `smoke_auth.py` | pass |
| `tsc --noEmit` | 0 errors |
| Vitest | 9 of 9 pass |
| Biome lint rules | the same 4 warnings as before, none new |

### Score movement (requirements report)

| | Before | After |
|---|---|---|
| Stage A, today | 24% | **27%** |
| Stage B, agents | 26% | **33%** |
| Must-have failures, stage A | 9 | 9 |
| Must-have failures, stage B | 15 | **13** |

Auth was not where most of the gap was. The remaining must-have failures (country-code validation, truthful delivery status, failure isolation, time zones, duplicate sends, opt-out, disconnect alerts, restart safety) are outside this area.

---

## 6. Deliberately not changed

| Item | Why left |
|---|---|
| **API key scope** | A valid key can call the whole data API, including `/api/wa/unlink` and `/api/wa/disconnect`. That is convenient for a bot and powerful if the key leaks. Restricting it (read-only, or no unlink) is **your decision**. |
| **One shared key, no rotation, no per-key log** | Rotating means editing `.env` and restarting. There is no second key and no record of which caller used it. Worth adding before several agents share it. |
| **`/openapi.json`, `/docs` public** (earlier F-09) | A bot builder benefits from a public schema, and removing it is a trade-off, so I left it. |
| **Lockout and rate limit behind nginx** (earlier F-14) | Unconfirmed, and it lives in the install script and deployment, not in this code. |
| **422 error shape** (G-03) | An API-shape item, not an auth one. |
| **Login without the CSRF header** | By design, and low impact for a single-user app. |
| **No rate limit specific to key requests** | The existing limits apply to routes only. |

---

## 7. What this run did not verify

- **A real browser.** The form change is verified by source check, type check and unit tests. I did not open the login page in a browser or run Playwright, so pre-load submission was not reproduced.
- **Cost of the extra database read.** Every protected request now does one local SQLite lookup. I did not benchmark it. Expect it to be small for one user; measure before relying on that.
- **The live instance and a real login.** The live server was not running; everything ran on throwaway instances.
- **Several simultaneous sessions or devices**, and clock edges around token expiry.
- **Line endings.** `auth_middleware.py` was written with LF while the checkout uses CRLF; Git reports a harmless normalisation on the next commit.

---

## 8. Running it again

All in `evals/`:

| File | Purpose |
|---|---|
| `auth_eval.py` | The 23 auth checks, three instances. |
| `run_auth_eval.sh` | Starts the three throwaway instances, runs the eval, stops them. `bash run_auth_eval.sh <label>`. Edit the scratch path at the top first. |
| `auth_baseline.json`, `auth_after1.json` | This run's before and after. |
| `probe_results_after.json`, `req_results_after.json` | Regression and requirements re-runs. |

Next area suggested by the requirements report, in order of impact: phone validation (country code), then truthful delivery status and failure isolation. The first is the smallest change and removes the largest cause of silent failure.
