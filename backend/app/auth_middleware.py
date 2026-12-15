"""Auth gate for every /api/* request (TKT-0025, REQUIREMENTS A4).

Order in main.py: registered AFTER CORS so this middleware is the
OUTERMOST layer -- it runs first on the request path. slowapi rate
limits are route decorators (not middleware), so they run INSIDE this
gate, which means 429 responses can never leak whether a token was
valid.

Decision order:
1. Non-`/api/*` paths (Next.js static, the public hero) -- not our
   concern.
2. `OPTIONS` method -- CORS preflight; CORSMiddleware handles it.
3. Allowlist: `/api/health`, `/api/auth/register`, `/api/auth/login`,
   `/api/auth/refresh` -- needed before a session exists.
4. `settings.app_secret` empty -- fail closed: 503 `auth_not_configured`.
   The data API never runs unauthenticated.
5. A presented API key (`X-API-Key` or `Authorization: Bearer`), for
   programmatic clients such as a bot. A wrong, revoked or expired key is
   refused with 401 and the cookie is NOT consulted; repeated wrong keys
   lock the caller's address out (429). A valid key is then checked against
   the scope the route declares (app/scopes.py): a route with no declared
   scope is browser-only, so a key gets 403 there. Keys do not apply under
   `/api/auth/*`. Writes and denials made with a key are audited.
6. Otherwise a valid `watify_session` cookie whose `rv` still matches
   the user's current refresh secret. Logout and credential changes
   rotate that secret, so earlier access tokens stop working at once.

Failures return 401 with the TKT-0001 flat envelope.
"""

from __future__ import annotations

import logging

from sqlmodel import Session
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app import auth_repo
from app.db import engine
from app import api_keys, key_lockout
from app.identity import presented_api_key
from app.scopes import ANY_KEY, route_scope
from app.jwt_tokens import AuthConfigError, TokenInvalid, decode_access, is_bound_to
from app.settings import settings

log = logging.getLogger(__name__)

_ALLOWLIST = frozenset({
    "/api/health",
    "/api/ready",
    "/api/auth/register",
    "/api/auth/login",
    "/api/auth/refresh",
})

# API keys never reach the admin-account endpoints.
_KEY_FORBIDDEN_PREFIX = "/api/auth/"


def _unauthorized(detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=401,
        content={"error": "auth_required", "detail": detail},
    )


def _not_configured() -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "error": "auth_not_configured",
            "detail": "WATIFY_APP_SECRET is empty; the API is disabled until it is set",
        },
    )


def _session_still_valid(payload: dict) -> bool:
    """True iff the token's user exists and its `rv` matches the user's
    current refresh secret. Runs in a worker thread (SQLite read)."""
    with Session(engine) as db:
        user = auth_repo.get_singleton(db)
        if user is None or str(user.id) != str(payload.get("sub")):
            return False
        return is_bound_to(payload, user.refresh_secret)


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path

        # 1. Bypass non-API paths entirely. Frontend static and the
        # public hero are not our concern.
        if not path.startswith("/api"):
            return await call_next(request)

        # 2. CORS preflight.
        if request.method == "OPTIONS":
            return await call_next(request)

        # 3. Allowlist paths that can be hit pre-auth.
        if path in _ALLOWLIST:
            return await call_next(request)

        # 4. Fail closed: no secret means no way to tell who is calling.
        if not settings.app_secret:
            return _not_configured()

        # 5. Programmatic clients. A key that is presented must be right;
        # it is never silently ignored in favour of a cookie.
        key = presented_api_key(request.headers)
        if key is not None and not path.startswith(_KEY_FORBIDDEN_PREFIX):
            return await self._with_key(request, call_next, key)

        # 6. Browser session.
        token = request.cookies.get("watify_session")
        if not token:
            return _unauthorized("missing watify_session cookie")
        try:
            payload = decode_access(token)
        except AuthConfigError:
            # app_secret was set at step 4 but is gone now. Fail closed.
            log.warning("AuthMiddleware: AuthConfigError despite settings.app_secret check")
            return _not_configured()
        except TokenInvalid as e:
            log.info("AuthMiddleware: rejected token at %s (%s)", path, e)
            return _unauthorized("session token invalid or expired")

        if not await run_in_threadpool(_session_still_valid, payload):
            log.info("AuthMiddleware: rejected revoked or unknown session at %s", path)
            return _unauthorized("session token invalid or expired")

        return await call_next(request)

    async def _with_key(self, request: Request, call_next, key: str):
        path = request.url.path
        ip = request.client.host if request.client else "unknown"
        until = key_lockout.locked_until(ip)
        if until is not None:
            return key_lockout.too_many_failures(until)

        principal, reason, row = await run_in_threadpool(api_keys.lookup, key)
        if principal is None:
            if reason == "invalid":
                if key_lockout.record_fail(ip) is not None:
                    log.warning("AuthMiddleware: %s locked out after repeated wrong api keys", ip)
            else:
                await run_in_threadpool(
                    api_keys.record_audit,
                    row.id if row else None, row.name if row else "",
                    request.method, path, None, 401, ip,
                )
            log.info("AuthMiddleware: rejected api key (%s) at %s", reason, path)
            return _unauthorized(f"api key {reason}")

        if path == "/api/openapi.json":
            # A bot reads the API description with its own key; the description holds no data.
            return await call_next(request)

        found, needed = route_scope(request)
        if found and (needed is None or (needed != ANY_KEY and not principal.has(needed))):
            await run_in_threadpool(
                api_keys.record_audit, principal.id, principal.name,
                request.method, path, needed, 403, ip,
            )
            if needed is None:
                return JSONResponse(
                    status_code=403,
                    content={"error": "session_only",
                             "detail": "this action needs you to be signed in on the website"},
                )
            return JSONResponse(
                status_code=403,
                content={"error": "insufficient_scope", "scope": needed,
                         "detail": f"this key does not have the '{needed}' scope"},
            )

        request.state.principal = principal
        response = await call_next(request)
        if request.method not in ("GET", "HEAD"):
            await run_in_threadpool(
                api_keys.record_audit, principal.id, principal.name,
                request.method, path, needed, response.status_code, ip,
            )
        return response
