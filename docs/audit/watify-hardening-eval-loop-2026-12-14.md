# Watify eval loop: hardening (dependencies, headers, cookies, errors)

Date: 2026-12-14. Script `docs/audit/watify-eval/hardening_eval.py`, runner `run_hardening_eval.sh old|new`.

Method: the code under test (baseline = `git archive HEAD`, after = working tree) is copied to a scratch dir with its own
packages installed from its own lock files (`uv sync --frozen`, `npm ci`), the frontend is built for production, and
throwaway servers on 127.0.0.1 (backend 18895, a second backend with the retired `WATIFY_API_KEY` set 18896, Next 3100)
are probed. Advisories come from `npm audit` and `pip-audit` (run from an isolated scratch venv). Nothing touched the
live app on 3000/8000 and nothing was sent to WhatsApp. Weights M=3 S=2 C=1.

## Result
Baseline **43%** (21/47) -> after **100%** (47/47). No check got worse.

| Check | Tier | What | Before | After |
|---|---|---|---|---|
| B-01 | M | API responses carry X-Content-Type-Options: nosniff | FAIL | PASS |
| B-02 | M | API responses cannot be framed (X-Frame-Options or CSP frame-ancestors) | FAIL | PASS |
| B-03 | S | API responses set a safe Referrer-Policy | FAIL | PASS |
| B-04 | S | API responses set a Permissions-Policy | FAIL | PASS |
| B-05 | S | the same headers are on error responses (401, 404, 422) | FAIL | PASS |
| B-06 | S | logged-in JSON is not cacheable (Cache-Control: no-store) | FAIL | PASS |
| B-07 | C | the backend does not send HSTS itself over plain http (nginx owns it) | PASS | PASS |
| B-08 | C | API docs and schema need a login | PASS | PASS |
| C-01 | M | session cookie is HttpOnly and SameSite=Lax | PASS | PASS |
| C-02 | M | refresh cookie is HttpOnly and SameSite | PASS | PASS |
| C-06 | S | cookies are host-only (no Domain attribute) | PASS | PASS |
| C-03 | M | cookies get Secure when the proxy says the visitor used https | PASS | PASS |
| C-04 | M | behind nginx on a unix socket, uvicorn honours X-Forwarded-Proto/For (so cookies are Secure and clients are told apart) | FAIL | PASS |
| O-01 | M | a foreign website gets no CORS permission (simple and preflight) | PASS | PASS |
| O-02 | M | the app's own origin is allowed, exactly, with credentials | PASS | PASS |
| O-03 | S | Origin: null is refused | PASS | PASS |
| O-04 | S | preflight does not accept arbitrary request headers | FAIL | PASS |
| O-05 | C | preflight does not accept unusual methods (TRACE) | PASS | PASS |
| E-01 | M | 404 body is a short JSON error with no paths | PASS | PASS |
| E-02 | M | 405 body has no paths | PASS | PASS |
| E-03 | M | malformed JSON gives a 4xx with no paths or code | PASS | PASS |
| E-04 | M | an unexpected crash returns no message, path or class name | FAIL | PASS |
| E-05 | S | login fails the same way for an unknown user and a wrong password | PASS | PASS |
| E-06 | S | the uvicorn launch hides the Server banner (--no-server-header) | FAIL | PASS |
| E-07 | S | an API key in the URL is refused, in the header it works | PASS | PASS |
| C-05 | S | logout expires both cookies | PASS | PASS |
| K-01 | M | the retired WATIFY_API_KEY env value is not accepted as a key | PASS | PASS |
| F-01 | M | pages carry X-Content-Type-Options: nosniff | FAIL | PASS |
| F-02 | M | pages cannot be framed | FAIL | PASS |
| F-03 | S | pages set a safe Referrer-Policy | FAIL | PASS |
| F-04 | S | pages set a Permissions-Policy | FAIL | PASS |
| F-05 | M | a Content-Security-Policy limits scripts, objects, base and framing | FAIL | PASS |
| F-06 | S | no X-Powered-By banner | FAIL | PASS |
| F-07 | S | the image optimiser endpoint is not active (the app does not use it) | PASS | PASS |
| F-08 | C | no source maps are served | PASS | PASS |
| F-09 | S | CSP lets the page reach its own API (connect-src covers the API base) | FAIL | PASS |
| D-01 | M | no critical advisories in the production frontend packages | FAIL | PASS |
| D-02 | M | no high advisories in the production frontend packages | FAIL | PASS |
| D-03 | S | no moderate advisories in the production frontend packages | FAIL | PASS |
| D-04 | S | no high or critical advisories in the dev tooling either | FAIL | PASS |
| D-05 | M | no known advisories in the packages the backend runs on (web stack, auth, crypto) | FAIL | PASS |
| D-06 | S | no known advisories in any backend package | FAIL | PASS |
| D-07 | C | uv.lock is in step with pyproject.toml | PASS | PASS |
| N-01 | S | nginx hides the headers the backend/Next also set, so each appears once | FAIL | PASS |
| N-02 | C | nginx does not send the retired X-XSS-Protection: 1; mode=block | FAIL | PASS |
| N-03 | M | nginx overwrites X-Forwarded-For with the visitor address instead of appending a client-supplied list | FAIL | PASS |
| N-04 | S | the Next.js service listens on 127.0.0.1 only | PASS | PASS |

## Findings and what changed
**Dependencies**
- Frontend: `next` 16.2.6 carried a critical and several high advisories (RCE and SSRF in the image optimiser, server actions, `use cache`, cache poisoning). Upgraded to **16.5.1**; `npm audit fix` cleared nanoid, postcss, source-map-js, undici, vite and sharp; vitest/coverage moved to 4.1.12. `npm audit`: 11 -> **0**. Reachability: Watify uses no server actions, middleware, `next/image` or `next/og`, so most were not directly reachable, but `/_next/image` exists on any Next server, so the upgrade was warranted. `images.unoptimized` now removes that endpoint anyway.
- Backend: 6 packages had advisories (anyio, cryptography, pillow, pydantic-settings, pyjwt, starlette). Locked to anyio 4.16, cryptography 51.0.1, fastapi 0.168 (starlette 1.10), pillow 13, pydantic-settings 2.16.4, pyjwt 2.15.1; floors raised in `pyproject.toml`. pip-audit: 6 packages -> **0**. Pillow is only an optional extra of the QR library and never opens untrusted images here.
- **Regression found and fixed by the new eval (E-07):** FastAPI 0.168 no longer copies included routers into `app.routes`; it stores one wrapper per `include_router`. The key-scope lookup saw the wrapper, found no scope, and answered `403 session_only` for every key request. It failed closed, so nothing was exposed, but all API keys would have stopped working. `scopes.route_scope` now looks inside the wrappers (and still treats an unresolvable match as session-only); `scripts/check_api_docs.py` got the same change.

**Backend headers and errors**
- New `SecurityHeadersMiddleware` (outermost, so it also covers 401/403 from the auth and CSRF layers): nosniff, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a deny-all Permissions-Policy, COOP, and `Cache-Control: no-store` on every `/api/` reply.
- CORS no longer allows `*` methods and headers: only the verbs and the two headers the website sends. A foreign origin and `Origin: null` were already refused.
- A crash returned the exception class name; it now returns a fixed sentence (the detail stays in the log).

**Frontend headers (`next.config.ts`)**: CSP (`default-src 'self'`, `object-src 'none'`, `base-uri`, `form-action`, `frame-ancestors 'none'`, `connect-src` = self + the API base), nosniff, DENY, Referrer-Policy, Permissions-Policy; `X-Powered-By` removed.

**Behind nginx (`install/install.sh`)** - these were real problems, found by reading uvicorn's source:
- uvicorn listens on a unix socket, where the peer has no address, so it ignored `X-Forwarded-Proto`/`For`. Consequences: login cookies never got `Secure` over https, and every visitor shared one rate-limit and key-lockout bucket (ten wrong keys from anyone would have locked out the owner's scripts). Now launched with `--forwarded-allow-ips='*'` (only nginx can reach the socket) and `--no-server-header`.
- nginx appended to a visitor-supplied `X-Forwarded-For`, which uvicorn would now have trusted; it now overwrites it.
- nginx hides the backend's and Next's copies of the headers it sets, so each appears once (a second, different `X-Frame-Options` would be invalid). `X-XSS-Protection` changed from `1; mode=block` to `0`.

## Regression (all pass on the upgraded packages)
smoke_sending 22/22, smoke_phone_time, wa_health_eval 21/21, restart eval 15/15, agent_api_eval 61/61, agent_send_eval 36/36, history_retention 23/23, check_api_docs, vitest 20/20, tsc clean. Runners honour `WATIFY_PY` to use another interpreter.

## Before restarting the live app
The live venv and `frontend/node_modules` are still the old versions (not touched, the app is running on them). Run `uv sync` in `backend/` and `npm ci` in `frontend/` first, then restart. For a server install, `install/install.sh` changes only take effect when it is re-run or the nginx file and systemd unit are edited by hand.

## Limits and open items
- The CSP keeps `'unsafe-inline'` for scripts (theme script and Next hydration); nonces would need per-request rendering. I could not open the pages in Chrome (extension not connected), so CSP breakage was only checked by scanning the production build for external URLs and inline handlers (none) - **please look at the browser console once after the restart**.
- nginx, systemd and UDS behaviour were not run (no Linux here and no AF_UNIX in this Python); they are checked by reading the config and by driving uvicorn's own proxy middleware with a client-less peer.
- nginx's rate-limit key trusts a client-supplied `CF-Connecting-IP` when Cloudflare is not in front, so a visitor can dodge the nginx login limit (the app's own limiter still applies). The same value now feeds `X-Forwarded-For`. Fix needs Cloudflare's IP ranges or removing the map; left for a decision.
- PYSEC-2026-4146 (pyjwt) has no fixed version yet; pip-audit no longer reports it for the locked version.
