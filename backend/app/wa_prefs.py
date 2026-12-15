"""Small saved settings the WhatsApp link keeps across restarts (split out of whatsapp.py)."""

from __future__ import annotations

import logging
from typing import Optional

from sqlmodel import Session

from app.wa_types import DB_PATH

log = logging.getLogger(__name__)


def pref_get(key: str) -> Optional[str]:
    from app.db import engine
    from app.models import AppSetting

    try:
        with Session(engine) as db:
            row = db.get(AppSetting, key)
            return row.value if row else None
    except Exception:  # noqa: BLE001
        return None


def pref_set(key: str, value: str) -> None:
    from app.db import engine
    from app.models import AppSetting

    try:
        with Session(engine) as db:
            row = db.get(AppSetting, key)
            if row is None:
                db.add(AppSetting(key=key, value=value))
            else:
                row.value = value
                db.add(row)
            db.commit()
    except Exception:  # noqa: BLE001
        log.exception("could not save setting %s", key)


def delete_legacy_wa_db_files() -> int:
    """Remove `whatsapp.db` + sidecars from disk. Returns count of
    files actually removed. Safe to call when wars doesn't hold the
    files open -- on Windows in particular, this works at boot
    before `_build_wa` opens anything."""
    n = 0
    for path in (
        DB_PATH,
        DB_PATH.with_suffix(".db-wal"),
        DB_PATH.with_suffix(".db-shm"),
        DB_PATH.with_suffix(".db-journal"),
    ):
        try:
            if path.exists():
                path.unlink()
                n += 1
        except OSError as e:
            log.warning("could not remove %s: %s", path, e)
    return n
