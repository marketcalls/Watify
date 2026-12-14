"""Refuse to start on settings that would only fail later, with a message that
names the setting. Runs when app.main is imported, before anything opens a file.
"""

from __future__ import annotations

import os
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


def validate() -> None:
    found = problems()
    if found:
        raise SystemExit("Watify cannot start, fix these settings:\n  - " + "\n  - ".join(found))
