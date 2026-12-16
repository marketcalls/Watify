import http
import json
import logging
import re
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, StatementError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from sqlmodel import Session

from app import preflight

preflight.validate()  # stop here, naming the setting, rather than fail later

from app import __version__
from app import auth_repo
from app.auth_middleware import AuthMiddleware
from app.csrf_middleware import CSRFMiddleware
from app.security_headers import SecurityHeadersMiddleware
from app.request_id import RequestIdMiddleware
from app.db import engine, init_db
from app.recovery import reconcile_jobs
from app.whatsapp import WaSingleton
from app.identity import fingerprint as app_fingerprint
from app.identity import is_configured as identity_configured
from app.limiter import limiter, rate_limit_handler
from app.logging_setup import configure as configure_logging
from app.routers import auth, contacts, groups, jobs, keys, whatsapp, optout, privacy as privacy_routes
from app.scheduler import shutdown as scheduler_shutdown
from app.scheduler import resume as scheduler_resume
from app.scheduler import get_scheduler
from app.scheduler import start as scheduler_start
from app import settings as settings_module
from app.settings import settings

log = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    log.info("watify starting version=%s", __version__)
    # TKT-0031: surface identity status at boot so the operator
    # immediately sees whether auth endpoints will refuse to operate.
    if identity_configured():
        log.info("watify identity: app_secret configured (fingerprint=%s)", app_fingerprint())
    elif settings_module.SECRET_REJECTED_LENGTH is not None:
        log.error(
            "watify identity: WATIFY_APP_SECRET is only %d characters; at least %d are "
            "required, so it was ignored and auth endpoints will return 503 auth_not_configured. "
            "Generate one with `openssl rand -hex 32`.",
            settings_module.SECRET_REJECTED_LENGTH,
            settings_module.MIN_SECRET_LENGTH,
        )
    else:
        log.warning(
            "watify identity: WATIFY_APP_SECRET is empty -- auth endpoints will "
            "return 503 auth_not_configured. Run install/install.sh or generate "
            "manually: `openssl rand -hex 32`."
        )
    from app import bootstrap_env

    if bootstrap_env.CREATED_PATH is not None:
        log.info(
            "first start: created %s with a new app secret and session encryption key. Keep a copy of this "
            "file somewhere safe; backups do not include it.",
            bootstrap_env.CREATED_PATH.name,
        )
    if not settings.session_encryption_key:
        log.warning(
            "WATIFY_SESSION_ENCRYPTION_KEY is not set: the linked WhatsApp session is kept as a plain file "
            "(whatsapp.db) that lets anyone who can read it act as your phone. Set the key to store it encrypted "
            "(see docs/API.md or install.sh); an existing session is migrated on the next connect."
        )
    init_db()
    # Repair job bookkeeping left by a crash or outage before anything fires.
    scheduler_start(paused=True)
    try:
        reconcile_jobs()
    except Exception:  # noqa: BLE001 - never block startup on repair
        log.exception("startup job reconciliation failed")
    scheduler_resume()
    _schedule_retention()
    if settings.api_key:
        log.warning("WATIFY_API_KEY is retired and ignored: create keys on the website's API page")
    # Restore the linked WhatsApp session without a click (in the background,
    # so a slow connect never delays startup).
    threading.Thread(target=WaSingleton.auto_connect, name="wa-auto-connect", daemon=True).start()
    try:
        yield
    finally:
        scheduler_shutdown()
        log.info("watify stopped")


def _schedule_retention() -> None:
    """Run the retention purge now and then once a day (only when the owner set a retention)."""
    if settings.retention_days <= 0:
        return
    from apscheduler.triggers.cron import CronTrigger

    from app import privacy

    try:
        privacy.purge(settings.retention_days)
    except Exception:  # noqa: BLE001
        log.exception("retention purge failed")
    get_scheduler().add_job(
        privacy.purge, trigger=CronTrigger(hour=3, minute=15), args=[settings.retention_days],
        id="retention_purge", replace_existing=True, misfire_grace_time=3600,
    )


_DESCRIPTION = """Manage contact groups and (soon) send WhatsApp messages from code.

**Authentication.** Make a key on the website's API page and send it on every request as
`X-API-Key: <key>` or `Authorization: Bearer <key>`. Each key has scopes; a route needs the scope
named in its description. Keys never reach `/api/auth/*`, `/api/keys/*` or any route marked
browser-only. The full guide is in `docs/API.md`.
"""

app = FastAPI(
    title="Watify",
    version=__version__,
    description=_DESCRIPTION,
    lifespan=lifespan,
    # Under /api so the auth gate protects them too.
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


def _custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    from fastapi.openapi.utils import get_openapi

    schema = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
    schema.setdefault("components", {})["securitySchemes"] = {
        "ApiKey": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
        "Bearer": {"type": "http", "scheme": "bearer"},
    }
    schema["security"] = [{"ApiKey": []}, {"Bearer": []}]
    for path_item in schema.get("paths", {}).values():
        for op in path_item.values():
            if not isinstance(op, dict):
                continue
            needed = _scope_by_op.get(op.get("operationId"))
            if needed:
                op["description"] = (op.get("description") or "") + f"\n\n**Key scope:** `{needed}`"
            elif op.get("operationId") in _session_only_ops:
                op["description"] = (op.get("description") or "") + "\n\n**Browser login only** (not available to keys)."
    _declare_errors(schema)
    app.openapi_schema = schema
    return schema


# The statuses an operation can answer besides its success, all in the shared ApiError envelope.
# Declared for every operation that can produce them, so a client generated from the schema is
# not surprised by a 404 or a 429.
_ERROR_TEXT = {
    "401": "Not signed in, or the key is missing, wrong, expired or revoked.",
    "403": "Refused: the key lacks the scope, the call is browser-only, or the request header that proves a browser is missing.",
    "404": "The group, contact, job or key does not exist.",
    "409": "The request conflicts with the current state (duplicate, full, not allowed in this state).",
    "422": "The request is not valid. `fields` lists what is wrong.",
    "429": "Too many requests, or a lock-out after failed sign-ins. Wait `retry_after` seconds if given.",
    "503": "The database is busy or cannot save right now. Nothing was changed; retry after a few seconds.",
}
_NO_AUTH_PATHS = {"/api/health", "/api/ready"}


def _declare_errors(schema: dict) -> None:
    schema["components"].setdefault("schemas", {})["ApiError"] = {
        "type": "object",
        "required": ["error", "detail"],
        "properties": {
            "error": {"type": "string", "description": "A short machine code such as `group_not_found`."},
            "detail": {"type": "string", "description": "A sentence a person can read."},
            "request_id": {"type": "string", "description": "Same as the X-Request-ID header; quote it when reporting a problem."},
            "fields": {
                "type": "array",
                "description": "Only on 422: each field at fault.",
                "items": {"type": "object", "properties": {"field": {"type": "string"}, "message": {"type": "string"}}},
            },
            "retry_after": {"type": "number", "description": "Seconds to wait, on 429 and 503."},
        },
        "additionalProperties": True,
    }
    ref = {"application/json": {"schema": {"$ref": "#/components/schemas/ApiError"}}}
    for path, item in schema.get("paths", {}).items():
        for method, op in item.items():
            if method not in ("get", "post", "put", "patch", "delete") or not isinstance(op, dict):
                continue
            want = {"503"} if path in _NO_AUTH_PATHS else {"401", "403", "429", "503"}
            if path not in _NO_AUTH_PATHS:
                if "{" in path:
                    want.add("404")
                if method != "get":
                    want.add("409")
                if op.get("requestBody") or op.get("parameters"):
                    want.add("422")
            responses = op.setdefault("responses", {})
            for code in want:
                responses[code] = {"description": _ERROR_TEXT.get(code, "Error."), "content": ref}
            for code, r in list(responses.items()):
                if code.startswith(("4", "5")) and "ApiError" not in json.dumps(r.get("content", {})):
                    r["content"] = ref


_scope_by_op: dict[str, str] = {}
_session_only_ops: set[str] = set()
app.openapi = _custom_openapi

# TKT-0015: slowapi rate-limit on send endpoints. Wired here so the
# limiter sees the FastAPI app early; route decorators in
# routers/whatsapp.py and routers/jobs.py reference `app.limiter`.
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_handler)

# TKT-0025: AuthMiddleware sits outside the route handlers in Starlette's
# middleware stack (FastAPI applies middleware in reverse order of
# add_middleware). The auth gate runs before every route; slowapi decorators wrap the handler itself, so rate limits
# stay INSIDE the gate -- a 429 can never disclose token validity.
app.add_middleware(AuthMiddleware)

# TKT-0032: CSRFMiddleware registered AFTER AuthMiddleware so it sits
# OUTERMOST. On a state-changing /api/* request the order is:
# CSRF -> Auth -> handler. A forged unauthenticated POST is
# rejected 403 csrf_required before it ever reaches the auth check,
# which is fine -- both gates would reject the request anyway, and
# this layering keeps the CSRF concern self-contained.
app.add_middleware(CSRFMiddleware)

# Registered last so it is outermost: its headers land on every reply,
# including the 401/403 the layers above send before the app is reached.
app.add_middleware(SecurityHeadersMiddleware)

# Outermost of all: gives every request an id before any layer can answer, and
# stamps it on whatever reply comes back (see request_id.py).
app.add_middleware(RequestIdMiddleware)

# CORS is registered after everything else, so it is the outermost layer: the 401 and 403 that the
# auth and CSRF gates send also carry the CORS headers. Without them the browser hides those
# answers from the website (it sees a network failure) and a signed-out visit looks like a dead server.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.cors_origin],
    allow_credentials=True,
    # Only what the website itself sends. API keys are for scripts, which
    # are not subject to CORS, so no key header is listed here.
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Requested-With"],
)


_SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")


def _humanise(code: str) -> str:
    text = code.replace("_", " ").strip()
    return (text[:1].upper() + text[1:] + ".") if text else "Request failed."


def _status_code_name(status_code: int) -> str:
    if status_code == 422:
        return "validation_error"
    try:
        return http.HTTPStatus(status_code).phrase.lower().replace(" ", "_").replace("-", "_")
    except ValueError:
        return "http_error"


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    """Every error reply has the same envelope: `error` (a short machine code), `detail` (a sentence) and,
    added by the request-id layer, `request_id`. Extra keys a route sets (`max`, `retry_after`, ...) are kept.

      detail=dict   -> that dict; `error` and `detail` filled in when missing
      detail=str    -> a code stays the code (`group_not_found`); a phrase such as "Not Found" becomes
                       error `not_found` with the phrase as detail
      detail=other  -> error from the status, detail as text
    """
    detail = exc.detail
    if isinstance(detail, dict):
        body: dict = dict(detail)
        body.setdefault("error", _status_code_name(exc.status_code))
        if not isinstance(body.get("detail"), str) or not body["detail"]:
            extra = body.get("detail")
            body["detail"] = _humanise(str(body["error"]))
            if extra is not None and not isinstance(extra, str):
                body["info"] = extra
    elif isinstance(detail, str):
        if _SNAKE.match(detail):
            body = {"error": detail, "detail": _humanise(detail)}
        else:
            body = {"error": _status_code_name(exc.status_code), "detail": detail}
    else:
        body = {"error": _status_code_name(exc.status_code), "detail": str(detail)}
    if exc.status_code == 422:
        # A route refused a value (for example a phone number): same shape as a schema refusal.
        if body.get("error") not in ("validation_error",) and not _SNAKE.match(str(body.get("error", ""))):
            body["error"] = "validation_error"
        body.setdefault("fields", [{"field": str(body.get("field", "request")), "message": body["detail"]}])
    return JSONResponse(
        status_code=exc.status_code,
        content=body,
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """A request the schema refuses: the same envelope, plus which fields are wrong."""
    fields = []
    for e in exc.errors():
        loc = [str(x) for x in e.get("loc", ()) if x not in ("body", "query", "path")]
        fields.append({"field": ".".join(loc) or "request", "message": str(e.get("msg", "invalid value"))})
    summary = "; ".join(f"{f['field']}: {f['message']}" for f in fields[:5]) or "The request is not valid."
    return JSONResponse(
        status_code=422,
        content={"error": "validation_error", "detail": summary, "fields": fields[:20]},
    )


def _too_big(request: Request) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"error": "number_out_of_range", "detail": "a number in the request is too large"},
    )


@app.exception_handler(OverflowError)
async def overflow_handler(request: Request, exc: OverflowError) -> JSONResponse:
    # SQLite integers are 64-bit: an id like 99999999999999999999 is not a server error.
    return _too_big(request)


@app.exception_handler(StatementError)
async def statement_error_handler(request: Request, exc: StatementError) -> JSONResponse:
    if isinstance(exc.orig, OverflowError):
        return _too_big(request)
    return await unhandled_exception_handler(request, exc)


_STORAGE_WORDS = ("disk is full", "disk i/o error", "readonly database", "unable to open", "no space")


@app.exception_handler(OperationalError)
async def database_busy_handler(request: Request, exc: OperationalError) -> JSONResponse:
    """A locked or full database is a temporary condition, not a bug: say so
    with a 503 and Retry-After so clients (and the website) can try again,
    instead of a 500 that looks like a crash. Anything else stays a 500."""
    text = str(getattr(exc, "orig", exc)).lower()
    if "locked" in text or "busy" in text:
        code, detail = "database_busy", "The database is busy. Try again in a few seconds."
    elif any(w in text for w in _STORAGE_WORDS):
        log.error("storage problem on %s %s: %s", request.method, request.url.path, text)
        code, detail = "storage_unavailable", "The server cannot write to its storage right now. Nothing was saved; try again shortly."
    else:
        return await unhandled_exception_handler(request, exc)
    return JSONResponse(
        status_code=503,
        content={"error": code, "detail": detail, "retry_after": 5},
        headers={"Retry-After": "5"},
    )


@app.exception_handler(PoolTimeoutError)
async def pool_busy_handler(request: Request, exc: PoolTimeoutError) -> JSONResponse:
    """Every database connection was in use for the whole wait (a burst of parallel requests).
    That is load, not a bug: answer 503 with Retry-After like any other busy database."""
    log.warning("database connection pool exhausted on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=503,
        content={"error": "database_busy", "detail": "The database is busy. Try again in a few seconds.", "retry_after": 5},
        headers={"Retry-After": "5"},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error path=%s method=%s", request.url.path, request.method)
    return JSONResponse(
        status_code=500,
        content={"error": "internal_error", "detail": "Something went wrong on the server. It has been logged."},
    )


app.include_router(auth.router)
app.include_router(keys.router)
app.include_router(optout.router)
app.include_router(keys.whoami_router)
app.include_router(groups.router)
app.include_router(contacts.router)
app.include_router(whatsapp.router)
app.include_router(jobs.router)
app.include_router(privacy_routes.router)


def _wa_health() -> str:
    from app.whatsapp import WaSingleton

    snap = WaSingleton.snapshot()
    if snap.problem_code == "relink_needed":
        return "relink_needed"
    if snap.problem_code == "link_lost":
        return "lost"
    return snap.state


@app.get("/api/health")
def health() -> dict[str, object]:
    # TKT-0046: tell the frontend whether registration is closed so the
    # hero + TopNav can hide the "Get started" CTA once the single user
    # is set up. Null when auth is unconfigured (app_secret empty).
    registered: bool | None
    if not settings.app_secret:
        registered = None
    else:
        try:
            with Session(engine) as s:
                registered = auth_repo.count_users(s) > 0
        except Exception:  # noqa: BLE001
            registered = None
    return {
        "ok": True,
        "service": "watify",
        "version": __version__,
        "registered": registered,
        # TKT-0031: stable 8-char identifier for the installed app_secret.
        # Null when unconfigured so the operator can spot the missing
        # secret with one curl. The full secret never leaves the box.
        "app_fingerprint": app_fingerprint(),
        # ready, pairing, disconnected, error; "lost" while a dropped link is
        # being recovered. For uptime monitors.
        "whatsapp": _wa_health(),
    }


_READY_TABLES = ("user", "friend_group", "send_job", "app_setting")


@app.get("/api/ready")
def ready() -> JSONResponse:
    """For load balancers and monitors: 200 only when the app can really work.
    `/api/health` says the process is up; this says the database answers with its
    tables in place and the scheduler is running. No detail beyond ok/error."""
    from sqlalchemy import text

    from app.scheduler import get_scheduler

    checks: dict[str, str] = {}
    try:
        with Session(engine) as s:
            for table in _READY_TABLES:
                s.exec(text(f'SELECT 1 FROM "{table}" LIMIT 1')).first()
        checks["database"] = "ok"
    except Exception:  # noqa: BLE001
        log.exception("readiness: database check failed")
        checks["database"] = "error"
    try:
        checks["scheduler"] = "ok" if get_scheduler().running else "error"
    except Exception:  # noqa: BLE001
        checks["scheduler"] = "error"
    ok = all(v == "ok" for v in checks.values())
    return JSONResponse(status_code=200 if ok else 503, content={"ready": ok, "checks": checks})


def _index_route_scopes() -> None:
    from app.scopes import ANY_KEY  # noqa: F401

    for route in app.routes:
        op_id = getattr(route, "unique_id", None)
        if not op_id or not str(getattr(route, "path", "")).startswith("/api/"):
            continue
        name = None
        for dep in getattr(route, "dependencies", []):
            name = getattr(dep.dependency, "required_scope", name)
        if name and name != "*":
            _scope_by_op[op_id] = name
        elif not name and route.path not in ("/api/health", "/api/ready") and not route.path.startswith("/api/auth/"):
            _session_only_ops.add(op_id)


_index_route_scopes()
