"""Lock an IP out of key requests after repeated wrong API keys.

10 wrong keys within 10 minutes lock that IP for 15 minutes. While locked,
every request carrying a key is answered 429 without the key being checked, so
a lucky guess cannot get through. Requests with a browser session are not
affected. State is in memory (single process); a restart clears it.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

from starlette.responses import JSONResponse

FAIL_WINDOW = timedelta(minutes=10)
LOCK_DURATION = timedelta(minutes=15)
FAIL_THRESHOLD = 10

_lock = threading.Lock()
_fails: dict[str, list[datetime]] = {}
_locked: dict[str, datetime] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def locked_until(ip: str) -> datetime | None:
    with _lock:
        until = _locked.get(ip)
        if until is None:
            return None
        if _now() >= until:
            del _locked[ip]
            _fails.pop(ip, None)
            return None
        return until


def record_fail(ip: str) -> datetime | None:
    """Count a wrong key. Returns the lock end if this failure caused a lock."""
    now = _now()
    with _lock:
        until = _locked.get(ip)
        if until is not None and now < until:
            return until
        fails = [t for t in _fails.get(ip, []) if t > now - FAIL_WINDOW]
        fails.append(now)
        _fails[ip] = fails
        if len(fails) >= FAIL_THRESHOLD:
            _locked[ip] = now + LOCK_DURATION
            return _locked[ip]
        return None


def reset_all() -> None:
    """Test hook."""
    with _lock:
        _fails.clear()
        _locked.clear()


def too_many_failures(until: datetime) -> JSONResponse:
    wait = max(1, int((until - _now()).total_seconds()))
    return JSONResponse(
        status_code=429,
        headers={"Retry-After": str(wait)},
        content={
            "error": "too_many_failed_keys",
            "detail": f"Too many wrong API keys from this address. Try again in {wait} seconds.",
        },
    )
