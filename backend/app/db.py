import os
from collections.abc import Generator
from pathlib import Path

import logging

from sqlalchemy import event, text
from sqlmodel import Session, SQLModel, create_engine

from app.settings import settings

DB_PATH = Path(settings.app_db).resolve()
DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"

log = logging.getLogger(__name__)

engine = create_engine(
    DATABASE_URL,
    echo=False,
    connect_args={"check_same_thread": False},
    # An error message must not carry the data of the statement (names, numbers,
    # message text) into the log.
    hide_parameters=True,
    # A burst of parallel requests (several agents, the website polling) must not run out of connections:
    # up to 40 at once, and a wait that gives up after 10 s answers 503, not after 30 s as a crash.
    pool_size=10,
    max_overflow=30,
    pool_timeout=10,
)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_connection, _record) -> None:
    """WAL lets readers and the writer overlap; the busy timeout makes a second
    writer wait (up to 5 s) instead of failing at once with 'database is locked'."""
    cur = dbapi_connection.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA busy_timeout=5000")
    # Deleted rows are overwritten with zeros, so erased or purged text does not
    # linger in free pages of the file.
    cur.execute("PRAGMA secure_delete=ON")
    cur.close()


def private_files() -> None:
    """Owner-only (0600) database files. SQLite gives the -wal and -shm files the
    mode of the main file. A no-op where file modes do not exist (Windows)."""
    if os.name != "posix":
        return
    base = settings.app_db
    for ext in ("", "-wal", "-shm"):
        try:
            os.chmod(base + ext, 0o600)
        except OSError:
            pass


# The database layout this code expects. Raise it by one whenever a migration step is added below.
# Stored in SQLite's own `user_version`, so an upgrade knows where it starts and a release that
# is older than the database refuses to run instead of quietly damaging newer data.
SCHEMA_VERSION = 1


def _schema_version() -> int:
    with engine.begin() as conn:
        return int(conn.execute(text("PRAGMA user_version")).scalar() or 0)


def init_db() -> None:
    from app import models  # noqa: F401 — ensure models are registered

    found = _schema_version()
    if found > SCHEMA_VERSION:
        raise RuntimeError(
            f"this database has layout version {found} but this release only knows up to {SCHEMA_VERSION}. "
            "It was written by a newer Watify. Update the app; do not start an older one on it."
        )
    _retire_old_api_key_table()
    SQLModel.metadata.create_all(engine)
    private_files()
    _add_missing_columns()
    _add_unique_indexes()
    _backfill_history()
    if found != SCHEMA_VERSION:
        with engine.begin() as conn:
            conn.execute(text(f"PRAGMA user_version = {int(SCHEMA_VERSION)}"))
        log.info("database layout version %s -> %s", found, SCHEMA_VERSION)


def _retire_old_api_key_table() -> None:
    """An earlier, unreleased key design left an `api_key` table without the
    `scopes` column. create_all cannot alter it, so set it aside (renamed, not
    deleted; its keys were never valid for the current design) and let the
    current table be created."""
    with engine.begin() as conn:
        cols = {r[1] for r in conn.execute(text("PRAGMA table_info(api_key)"))}
        if cols and "scopes" not in cols:
            conn.execute(text("DROP INDEX IF EXISTS ix_api_key_key_hash"))
            conn.execute(text("ALTER TABLE api_key RENAME TO api_key_retired"))
            log.warning("renamed an old api_key table to api_key_retired")


def _add_missing_columns() -> None:
    """create_all never alters an existing table. Add columns introduced after
    a database was first created (there is no migration tool yet)."""
    wanted = {
        "contact": [
            ("consent_source", "VARCHAR(40) NOT NULL DEFAULT ''"),
            ("consent_at", "DATETIME"),
            ("consent_note", "VARCHAR(200) NOT NULL DEFAULT ''"),
        ],
        "send_attempt": [
            ("message_id", "VARCHAR(128)"),
            ("phone_e164", "VARCHAR(20)"),
            ("contact_name", "VARCHAR(80)"),
            ("source_attempt_id", "INTEGER"),
        ],
        "send_job": [
            ("api_key_id", "INTEGER"),
            ("idempotency_key", "VARCHAR(128)"),
            ("body_hash", "VARCHAR(64)"),
            ("approved_at", "DATETIME"),
            ("group_name", "VARCHAR(80)"),
            ("resend_of_job_id", "INTEGER"),
        ],
    }
    with engine.begin() as conn:
        for table, cols in wanted.items():
            have = {r[1] for r in conn.execute(text(f"PRAGMA table_info({table})"))}
            for name, ddl in cols:
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def _backfill_history() -> None:
    """Give every old job its group's name and every old recipient row its own
    copy of the contact's name and number, so later edits and deletes of groups
    and contacts cannot change what the history shows. Safe to run on every
    start: it only fills what is empty."""
    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE send_job SET group_name = (SELECT name FROM friend_group WHERE friend_group.id = send_job.group_id) "
            "WHERE group_name IS NULL"
        ))
        conn.execute(text(
            "UPDATE send_attempt SET "
            "phone_e164 = COALESCE(phone_e164, (SELECT phone_e164 FROM contact WHERE contact.id = send_attempt.contact_id)), "
            "contact_name = COALESCE(contact_name, (SELECT name FROM contact WHERE contact.id = send_attempt.contact_id)) "
            "WHERE (phone_e164 IS NULL OR contact_name IS NULL) "
            "AND EXISTS (SELECT 1 FROM contact WHERE contact.id = send_attempt.contact_id)"
        ))
        # Before "unconfirmed" existed, a timeout and a backend stop were stored
        # as plain failures. They are not known to have failed.
        conn.execute(text(
            "UPDATE send_attempt SET status = 'unconfirmed' WHERE status = 'failed' "
            "AND (error LIKE 'send_timeout%' OR (error LIKE 'interrupted%' AND error NOT LIKE '%nothing was sent%'))"
        ))


def _add_unique_indexes() -> None:
    """One person once per group. If an older database already holds duplicates
    the index cannot be built; that is logged and no row is deleted."""
    for name, ddl in (
        (
            # History lists newest first: this lets SQLite walk the index instead of sorting every job.
            "ix_send_job_created_id",
            "CREATE INDEX IF NOT EXISTS ix_send_job_created_id ON send_job (created_at DESC, id DESC)",
        ),
        (
            "ix_send_job_status_created",
            "CREATE INDEX IF NOT EXISTS ix_send_job_status_created ON send_job (status, created_at DESC, id DESC)",
        ),
        (
            "ix_send_job_group_created",
            "CREATE INDEX IF NOT EXISTS ix_send_job_group_created ON send_job (group_id, created_at DESC, id DESC)",
        ),
        (
            "ux_contact_group_phone",
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_contact_group_phone ON contact (group_id, phone_e164)",
        ),
        (
            # The same key twice with one agent key can only ever be one job.
            "ux_send_job_idempotency",
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_send_job_idempotency "
            "ON send_job (api_key_id, idempotency_key) WHERE idempotency_key IS NOT NULL",
        ),
    ):
        try:
            with engine.begin() as conn:
                conn.execute(text(ddl))
        except Exception:  # noqa: BLE001
            log.warning("%s not created: existing rows break it", name, exc_info=True)


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
