from datetime import datetime, timezone
from enum import Enum

from sqlmodel import Field, Relationship, SQLModel


def _now() -> datetime:
    return datetime.now(timezone.utc)


class JobStatus(str, Enum):
    pending = "pending"
    scheduled = "scheduled"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"
    # Was due while the backend was down, later than the allowed lateness.
    missed = "missed"
    # Created with an API key; waits for the owner to approve it on the website.
    awaiting_approval = "awaiting_approval"


class AttemptStatus(str, Enum):
    pending = "pending"
    sent = "sent"
    failed = "failed"
    # Deliberately not sent: opted out, rejected or cancelled before it was due.
    skipped = "skipped"
    # WhatsApp gave no answer (timeout) or the backend stopped mid-send: the
    # message may or may not have gone out. Not "failed": do not assume it did not.
    unconfirmed = "unconfirmed"


class FriendGroup(SQLModel, table=True):
    __tablename__ = "friend_group"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True, min_length=1, max_length=80)
    created_at: datetime = Field(default_factory=_now)

    contacts: list["Contact"] = Relationship(
        back_populates="group",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    # Deleting a group never deletes its send history. The jobs are detached
    # (group_id turned negative, see routers/groups.delete_group) and keep a
    # copy of the group's name, so the ORM must leave them alone here.
    jobs: list["SendJob"] = Relationship(
        back_populates="group",
        sa_relationship_kwargs={"cascade": "save-update, merge", "passive_deletes": "all"},
    )


class Contact(SQLModel, table=True):
    __tablename__ = "contact"

    id: int | None = Field(default=None, primary_key=True)
    group_id: int = Field(foreign_key="friend_group.id", index=True)
    name: str = Field(min_length=1, max_length=80)
    phone_e164: str = Field(min_length=6, max_length=20, index=True)
    created_at: datetime = Field(default_factory=_now)
    # Where and when this person agreed to be messaged. Empty = not recorded.
    # server_default so a row written by anything but the ORM (a script, an old release) still gets ''.
    consent_source: str = Field(default="", max_length=40, sa_column_kwargs={"server_default": ""})
    consent_at: datetime | None = Field(default=None)
    consent_note: str = Field(default="", max_length=200, sa_column_kwargs={"server_default": ""})

    group: FriendGroup | None = Relationship(back_populates="contacts")


class SendJob(SQLModel, table=True):
    __tablename__ = "send_job"

    id: int | None = Field(default=None, primary_key=True)
    group_id: int = Field(foreign_key="friend_group.id", index=True)
    message: str = Field(min_length=1, max_length=4096)
    status: JobStatus = Field(default=JobStatus.pending, index=True)
    scheduled_at: datetime | None = Field(default=None, index=True)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    min_delay_s: int = Field(default=3, ge=1, le=300)
    max_delay_s: int = Field(default=30, ge=1, le=300)
    created_at: datetime = Field(default_factory=_now)
    # The API key that created this job (None: created from the website).
    api_key_id: int | None = Field(default=None, index=True)
    # A retry with the same key and body returns this job instead of making another.
    idempotency_key: str | None = Field(default=None, max_length=128)
    body_hash: str | None = Field(default=None, max_length=64)
    approved_at: datetime | None = None
    # The group's name when the job was made (kept up to date while the group
    # exists), so History still names it after the group is deleted.
    group_name: str | None = Field(default=None, max_length=80)
    # For a resend: the job whose failed recipients this one retries.
    resend_of_job_id: int | None = Field(default=None, index=True)

    group: FriendGroup | None = Relationship(back_populates="jobs")
    attempts: list["SendAttempt"] = Relationship(
        back_populates="job",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


class SendAttempt(SQLModel, table=True):
    __tablename__ = "send_attempt"

    id: int | None = Field(default=None, primary_key=True)
    job_id: int = Field(foreign_key="send_job.id", index=True)
    contact_id: int = Field(foreign_key="contact.id", index=True)
    status: AttemptStatus = Field(default=AttemptStatus.pending, index=True)
    sent_at: datetime | None = None
    error: str | None = Field(default=None, max_length=512)
    # Id WhatsApp issued when it accepted the message. Acceptance, not delivery.
    message_id: str | None = Field(default=None, max_length=128)
    # Who this message goes to, copied when the attempt is made so a later
    # change to the group cannot change an approved send.
    phone_e164: str | None = Field(default=None, max_length=20)
    contact_name: str | None = Field(default=None, max_length=80)
    # For a resend: the failed attempt (in the job being resent) this one retries.
    source_attempt_id: int | None = Field(default=None, index=True)

    job: SendJob | None = Relationship(back_populates="attempts")


class WaSession(SQLModel, table=True):
    """Encrypted wars session storage (TKT-0011).

    Singleton table: there is at most one row, with `id = 1`. The
    `ciphertext` column holds a Fernet-encrypted `wars.WhatsApp.export_session()`
    byte string. When this row exists AND `WATIFY_SESSION_KEY` is set,
    the WaSingleton boots from this row via `WhatsApp.from_bytes(...)`
    instead of touching `backend/whatsapp.db` on disk.
    """

    __tablename__ = "wa_session"

    id: int | None = Field(default=1, primary_key=True)
    ciphertext: bytes = Field(sa_column_kwargs={"nullable": False})
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class User(SQLModel, table=True):
    """Singleton admin user (TKT-0023).

    Watify is single-user; this table holds at most one row with
    `id = 1`. The application-level `register-once` lock in
    `app.auth_repo.create_admin` rejects every subsequent attempt.
    `username` is also UNIQUE so an accidental SQL-layer insert
    fails loudly with an IntegrityError instead of silently winning.
    """

    __tablename__ = "user"

    id: int | None = Field(default=1, primary_key=True)
    username: str = Field(unique=True, index=True, min_length=1, max_length=80)
    # argon2id hash: $argon2id$v=19$m=...,t=...,p=...$<salt>$<digest>
    password_hash: str = Field(min_length=1)
    # url-safe base64 of 32 random bytes; rotated on logout so a stolen
    # refresh token is invalidated. NEVER returned in API responses.
    refresh_secret: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=_now)
    last_login_at: datetime | None = None


class AppSetting(SQLModel, table=True):
    """Small key/value store for settings that must survive a restart."""

    __tablename__ = "app_setting"

    key: str = Field(primary_key=True, max_length=64)
    value: str = Field(max_length=512)


class ApiKey(SQLModel, table=True):
    """A programmatic access key for an agent or script.

    Only the SHA-256 of the secret is stored: a leaked database yields no
    working keys, and the secret cannot be shown again after creation.
    """

    __tablename__ = "api_key"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(min_length=1, max_length=80)
    prefix: str = Field(max_length=16)  # first characters, to recognise a key
    key_hash: str = Field(index=True, unique=True, max_length=64)
    scopes: str = Field(default="", max_length=600)  # comma separated
    lifetime_days: int | None = None  # None: never expires (kept for rotation)
    created_at: datetime = Field(default_factory=_now)
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None


class ApiAudit(SQLModel, table=True):
    """One row per write made with a key, and per denied request."""

    __tablename__ = "api_audit"

    id: int | None = Field(default=None, primary_key=True)
    ts: datetime = Field(default_factory=_now, index=True)
    key_id: int | None = Field(default=None, index=True)
    key_name: str = Field(default="", max_length=80)
    method: str = Field(max_length=10)
    path: str = Field(max_length=300)
    scope: str | None = Field(default=None, max_length=40)
    status: int
    ip: str = Field(default="", max_length=64)


class OptOut(SQLModel, table=True):
    """A number that must never be messaged. Checked before every message."""

    __tablename__ = "opt_out"

    phone_e164: str = Field(primary_key=True, max_length=20)
    created_at: datetime = Field(default_factory=_now)
    source: str = Field(default="owner", max_length=40)  # owner, or the key's name
    note: str = Field(default="", max_length=200)
