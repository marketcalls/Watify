"""API keys for agents and scripts: create, look up, audit.

A key is `wfy_` plus 256 random bits. Only its SHA-256 is stored, so lookup is
one indexed read and a stolen database holds nothing usable.
"""

from __future__ import annotations

import re
from urllib.parse import unquote
import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from app.db import engine
from app.models import ApiAudit, ApiKey
from app.scopes import parse_scopes

log = logging.getLogger(__name__)

KEY_PREFIX = "wfy_"
MAX_ACTIVE_KEYS = 20
DEFAULT_LIFETIME_DAYS = 90
# last_used_at is written at most this often per key.
_TOUCH_EVERY = timedelta(minutes=1)


@dataclass(frozen=True)
class Principal:
    id: int
    name: str
    scopes: frozenset[str]
    expires_at: datetime | None

    def has(self, scope: str) -> bool:
        return scope in self.scopes


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(d: datetime | None) -> datetime | None:
    if d is not None and d.tzinfo is None:
        return d.replace(tzinfo=timezone.utc)
    return d


def hash_key(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def new_secret() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def create_key(
    db: Session, name: str, scopes: list[str], lifetime_days: int | None
) -> tuple[ApiKey, str]:
    """Create a key. Returns (row, secret); the secret exists only here."""
    secret = new_secret()
    row = ApiKey(
        name=name.strip(),
        prefix=secret[:8],
        key_hash=hash_key(secret),
        scopes=",".join(sorted(set(scopes))),
        lifetime_days=lifetime_days,
        expires_at=_now() + timedelta(days=lifetime_days) if lifetime_days else None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, secret


def active_count(db: Session) -> int:
    rows = db.exec(select(ApiKey).where(ApiKey.revoked_at == None)).all()  # noqa: E711
    return len(rows)


def revoke_key(db: Session, key_id: int) -> bool:
    row = db.get(ApiKey, key_id)
    if row is None:
        return False
    if row.revoked_at is None:
        row.revoked_at = _now()
        db.add(row)
        db.commit()
    return True


def lookup(presented: str) -> tuple[Principal | None, str, ApiKey | None]:
    """Resolve a presented key. Returns (principal, reason, row) where reason is
    "ok", "invalid", "revoked" or "expired". Blocking (SQLite): call from a
    worker thread."""
    if not presented or not presented.startswith(KEY_PREFIX):
        return None, "invalid", None
    with Session(engine) as db:
        row = db.exec(select(ApiKey).where(ApiKey.key_hash == hash_key(presented))).first()
        if row is None:
            return None, "invalid", None
        if row.revoked_at is not None:
            return None, "revoked", row
        exp = _aware(row.expires_at)
        if exp is not None and exp <= _now():
            return None, "expired", row
        last = _aware(row.last_used_at)
        if last is None or _now() - last > _TOUCH_EVERY:
            row.last_used_at = _now()
            db.add(row)
            db.commit()
            db.refresh(row)
        return Principal(row.id, row.name, parse_scopes(row.scopes), exp), "ok", row


_LONG_DIGITS = re.compile(r"\d{8,15}")


def redact_path(path: str) -> str:
    """A request path can carry a phone number (DELETE /api/optout/+91...). The audit
    trail keeps the shape of the request, not the number."""
    decoded = unquote(path)
    return _LONG_DIGITS.sub(lambda m: m.group(0)[:2] + "X" * (len(m.group(0)) - 6) + m.group(0)[-4:] if len(m.group(0)) > 6 else "X", decoded)


def record_audit(
    key_id: int | None,
    key_name: str,
    method: str,
    path: str,
    scope: str | None,
    status: int,
    ip: str,
) -> None:
    """Write one audit row. Never raises: an audit failure must not turn a
    finished request into an error."""
    try:
        with Session(engine) as db:
            db.add(
                ApiAudit(
                    key_id=key_id,
                    key_name=key_name[:80],
                    method=method,
                    path=redact_path(path)[:300],
                    scope=scope,
                    status=status,
                    ip=ip[:64],
                )
            )
            db.commit()
    except Exception:  # noqa: BLE001
        log.exception("could not write the API audit row")
