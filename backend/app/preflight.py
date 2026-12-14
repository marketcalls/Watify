"""Refuse to start on settings that would only fail later, with a message that
names the setting. Runs when app.main is imported, before anything opens a file.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from app.settings import settings

_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


def problems() -> list[str]:
    out: list[str] = []
    if settings.log_level.upper() not in _LEVELS:
        out.append(f"WATIFY_LOG_LEVEL={settings.log_level!r} is not one of {', '.join(sorted(_LEVELS))}")
    if settings.jwt_access_minutes < 1:
        out.append(f"WATIFY_JWT_ACCESS_MINUTES={settings.jwt_access_minutes} must be at least 1")
    if settings.jwt_refresh_days < 1:
        out.append(f"WATIFY_JWT_REFRESH_DAYS={settings.jwt_refresh_days} must be at least 1")
    key = settings.session_encryption_key
    if key:
        from cryptography.fernet import Fernet

        try:
            Fernet(key.encode())
        except Exception:  # noqa: BLE001
            out.append("WATIFY_SESSION_ENCRYPTION_KEY is not a valid key (generate one: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\")")
    if settings.retention_days < 0:
        out.append(f"WATIFY_RETENTION_DAYS={settings.retention_days} must be 0 (keep everything) or a number of days")
    origin = settings.cors_origin
    if not (origin.startswith("http://") or origin.startswith("https://")) or origin.endswith("/"):
        out.append(f"WATIFY_CORS_ORIGIN={origin!r} must look like https://example.com (scheme, no trailing slash)")
    for env_name, path in (("WATIFY_APP_DB", settings.app_db), ("WATIFY_LOG_FILE", settings.log_file)):
        folder = Path(path).resolve().parent
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if not os.access(folder, os.W_OK):
                raise PermissionError("not writable")
        except OSError as e:
            out.append(f"{env_name}={path} cannot be used: {folder} is not a writable folder ({e.__class__.__name__})")
    return out


def database_problem() -> str | None:
    """Why the database file cannot be trusted, or None. A missing or empty file
    is fine (a first start creates it). Read-only, so the file is never touched."""
    path = Path(settings.app_db)
    try:
        if not path.exists() or path.stat().st_size == 0:
            return None
    except OSError:
        return None
    try:
        con = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True, timeout=5)
        try:
            rows = [r[0] for r in con.execute("PRAGMA quick_check(5)").fetchall()]
        finally:
            con.close()
    except sqlite3.OperationalError:
        return None  # locked or not openable read-only: let the app's own open report it
    except sqlite3.DatabaseError as e:
        return str(e)
    return None if rows == ["ok"] else "; ".join(rows)[:200]


def validate() -> None:
    found = problems()
    if not found:
        bad = database_problem()
        if bad:
            raise SystemExit(
                f"Watify cannot start: the database file WATIFY_APP_DB={settings.app_db} is damaged ({bad}).\n"
                "It has NOT been changed or replaced. Restore the newest backup into a fresh folder:\n"
                "  python scripts/backup.py restore <backup folder> --to <new folder>\n"
                "(backups are in /var/lib/watify-backups on a standard install), then point WATIFY_APP_DB at the "
                "restored app.db. Keep the damaged file for inspection."
            )
    if found:
        raise SystemExit("Watify cannot start, fix these settings:\n  - " + "\n  - ".join(found))
