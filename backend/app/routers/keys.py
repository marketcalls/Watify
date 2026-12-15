"""Manage API keys and read the audit log.

Nothing here declares a scope, so these routes are browser-only: a key can
never create, change, rotate or list keys, or read the audit log. Creating and
no password is asked: the browser sign-in is enough. A `password` field sent by an older
client is accepted and ignored.
"""

from datetime import timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app import api_keys
from app.db import get_session
from app.limiter import limiter
from app.models import ApiAudit, ApiKey
from app.routers.auth import _current_user_or_401
from app.scopes import ANY_KEY, DEFAULT_SCOPES, GRANTABLE, NOT_YET, SCOPES, parse_scopes, scope
from app.timeutil import UtcDatetime

router = APIRouter(prefix="/api/keys", tags=["api keys (browser login only)"])
whoami_router = APIRouter(tags=["api keys"])


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80, description="A label, for example the agent's name")
    scopes: list[str] = Field(default_factory=lambda: list(DEFAULT_SCOPES))
    # null means the key never expires; leaving it out means 90 days.
    expires_in_days: int | None = Field(default=api_keys.DEFAULT_LIFETIME_DAYS, ge=1, le=3650)
    password: str | None = Field(default=None, max_length=256, description="Ignored; no longer needed")


class ApiKeyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    scopes: list[str] | None = None
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)
    password: str | None = Field(default=None, max_length=256, description="Ignored; no longer needed")


class PasswordBody(BaseModel):
    password: str | None = Field(default=None, max_length=256, description="Ignored; no longer needed")


class ApiKeyRead(BaseModel):
    id: int
    name: str
    prefix: str
    scopes: list[str]
    created_at: UtcDatetime
    expires_at: UtcDatetime | None
    last_used_at: UtcDatetime | None
    revoked_at: UtcDatetime | None


class ApiKeyCreated(ApiKeyRead):
    secret: str = Field(description="The full key. Shown once; it cannot be retrieved later.")


class AuditRead(BaseModel):
    id: int
    ts: UtcDatetime
    key_id: int | None
    key_name: str
    method: str
    path: str
    scope: str | None
    status: int
    ip: str


class ScopeInfo(BaseModel):
    name: str
    description: str
    available: bool
    default: bool


def _read(r: ApiKey) -> ApiKeyRead:
    return ApiKeyRead(
        id=r.id, name=r.name, prefix=r.prefix, scopes=sorted(parse_scopes(r.scopes)),
        created_at=r.created_at, expires_at=r.expires_at, last_used_at=r.last_used_at,
        revoked_at=r.revoked_at,
    )


def _check_scopes(scopes: list[str]) -> list[str]:
    clean = sorted(set(scopes))
    if not clean:
        raise HTTPException(status_code=422, detail={"error": "no_scopes", "detail": "choose at least one scope"})
    unknown = [s for s in clean if s not in SCOPES]
    if unknown:
        raise HTTPException(status_code=422, detail={"error": "unknown_scope", "scopes": unknown})
    not_yet = [s for s in clean if s in NOT_YET]
    if not_yet:
        raise HTTPException(
            status_code=422,
            detail={"error": "scope_not_available_yet", "scopes": not_yet,
                    "detail": "sending with a key arrives with approval and duplicate protection"},
        )
    return clean


@router.get("/scopes", response_model=list[ScopeInfo])
def list_scopes() -> list[ScopeInfo]:
    return [
        ScopeInfo(name=n, description=d, available=n in GRANTABLE, default=n in DEFAULT_SCOPES)
        for n, d in SCOPES.items()
    ]


@router.get("", response_model=list[ApiKeyRead])
def list_keys(session: Session = Depends(get_session)) -> list[ApiKeyRead]:
    rows = session.exec(select(ApiKey).order_by(ApiKey.created_at.desc())).all()
    return [_read(r) for r in rows]


@router.post("", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def create_key(
    request: Request,
    body: ApiKeyCreate,
    watify_session: str | None = Cookie(default=None),
    session: Session = Depends(get_session),
) -> ApiKeyCreated:
    _current_user_or_401(watify_session, session)
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name_blank")
    scopes = _check_scopes(body.scopes)
    if api_keys.active_count(session) >= api_keys.MAX_ACTIVE_KEYS:
        raise HTTPException(
            status_code=409,
            detail={"error": "too_many_keys", "max": api_keys.MAX_ACTIVE_KEYS,
                    "detail": "Revoke a key you no longer use first."},
        )
    row, secret = api_keys.create_key(session, name, scopes, body.expires_in_days)
    return ApiKeyCreated(**_read(row).model_dump(), secret=secret)


@router.patch("/{key_id}", response_model=ApiKeyRead)
@limiter.limit("10/minute")
def update_key(
    request: Request,
    key_id: int,
    body: ApiKeyUpdate,
    watify_session: str | None = Cookie(default=None),
    session: Session = Depends(get_session),
) -> ApiKeyRead:
    _current_user_or_401(watify_session, session)
    row = session.get(ApiKey, key_id)
    if row is None:
        raise HTTPException(status_code=404, detail="key_not_found")
    if row.revoked_at is not None:
        raise HTTPException(status_code=409, detail="key_already_revoked")
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="name_blank")
        row.name = name
    if body.scopes is not None:
        row.scopes = ",".join(_check_scopes(body.scopes))
    if body.expires_in_days is not None:
        row.lifetime_days = body.expires_in_days
        row.expires_at = api_keys._now() + timedelta(days=body.expires_in_days)
    session.add(row)
    session.commit()
    session.refresh(row)
    return _read(row)


@router.post("/{key_id}/rotate", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def rotate_key(
    request: Request,
    key_id: int,
    body: PasswordBody | None = None,
    watify_session: str | None = Cookie(default=None),
    session: Session = Depends(get_session),
) -> ApiKeyCreated:
    """Issue a new key with the same name, scopes and lifetime, and revoke the old one."""
    _current_user_or_401(watify_session, session)
    old = session.get(ApiKey, key_id)
    if old is None:
        raise HTTPException(status_code=404, detail="key_not_found")
    if old.revoked_at is not None:
        raise HTTPException(status_code=409, detail="key_already_revoked")
    row, secret = api_keys.create_key(session, old.name, sorted(parse_scopes(old.scopes)), old.lifetime_days)
    api_keys.revoke_key(session, key_id)
    return ApiKeyCreated(**_read(row).model_dump(), secret=secret)


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_key(key_id: int, session: Session = Depends(get_session)) -> Response:
    if not api_keys.revoke_key(session, key_id):
        raise HTTPException(status_code=404, detail="key_not_found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@whoami_router.get("/api/audit", response_model=list[AuditRead])
def audit_log(
    limit: int = Query(default=100, ge=1, le=500),
    before: int | None = Query(default=None, description="Only rows with an id below this"),
    session: Session = Depends(get_session),
) -> list[AuditRead]:
    stmt = select(ApiAudit).order_by(ApiAudit.id.desc()).limit(limit)
    if before is not None:
        stmt = stmt.where(ApiAudit.id < before)
    return [AuditRead(**r.model_dump()) for r in session.exec(stmt).all()]


class WhoAmI(BaseModel):
    auth: str
    name: str | None = None
    scopes: list[str] = []
    expires_at: UtcDatetime | None = None


@whoami_router.get("/api/whoami", response_model=WhoAmI, dependencies=[Depends(scope(ANY_KEY))])
def whoami(request: Request) -> WhoAmI:
    """Which key is calling and what it may do."""
    p = getattr(request.state, "principal", None)
    if p is None:
        return WhoAmI(auth="session")
    return WhoAmI(auth="key", name=p.name, scopes=sorted(p.scopes), expires_at=p.expires_at)
