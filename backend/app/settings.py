"""Single source of truth for runtime configuration.

Reads from `backend/.env` (gitignored) plus the process environment.
Defaults match the values that were previously hardcoded so the app
keeps working with no env file present.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.bootstrap_env import ensure_env

_BACKEND_DIR = Path(__file__).resolve().parent.parent


# First start: make backend/.env (with fresh secrets) if it is missing. Must run before Settings() reads it.
ensure_env()

MIN_SECRET_LENGTH = 32
# Set when WATIFY_APP_SECRET was given but is too short, so startup can say so.
SECRET_REJECTED_LENGTH: int | None = None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        env_prefix="WATIFY_",
        case_sensitive=False,
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8000
    cors_origin: str = "http://localhost:3000"

    app_db: str = Field(default=str(_BACKEND_DIR / "app.db"))
    whatsapp_db: str = Field(default=str(_BACKEND_DIR / "whatsapp.db"))

    min_delay_s: int = 3
    max_delay_s: int = 30
    group_max_contacts: int = 20

    # Delete finished jobs (with their recipients) and audit rows older than this many
    # days, at start-up and then daily. 0 keeps everything (the default): history is
    # the owner's record, so nothing is deleted unless they choose to.
    retention_days: int = 0

    log_level: str = "INFO"
    log_file: str = str(_BACKEND_DIR.parent / "docs" / ".support" / "logs" / "backend.log")

    # TKT-0011: when set, the WaSingleton stores the wars session as a
    # Fernet-encrypted blob in `app.db` instead of plaintext on disk.
    # Generate a key with:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    # Leave unset for legacy file-backed mode (TKT-0011b will eventually
    # auto-migrate any existing whatsapp.db once a key is provided).
    session_encryption_key: str | None = None

    # TKT-0015: slowapi rate-limit strings for the three send endpoints.
    # Format is slowapi's "N/period" (e.g. "5/minute", "100/hour"). The
    # dashboard SoftCapBanner is a soft UX signal; these are the hard
    # backend caps that stop a buggy loop from triggering a WhatsApp ban.
    rate_limit_test_self: str = "15/minute"
    rate_limit_test_to: str = "10/minute"
    rate_limit_send: str = "5/minute"

    # TKT-0005: optional explicit override for the linked-device owner
    # phone. wars 0.1.3 does not expose an `owner` accessor and we
    # avoid sending a sentinel-to-self just to discover it. Passive
    # learning via @wa.on_message covers most cases; this env is the
    # fallback when the operator wants the Ready panel populated
    # before any echo arrives.
    owner_phone: str | None = None

    # Optional country code (digits, no +) used to complete a bare 10-digit
    # number such as `9876543210` or `09876543210`. Empty (default) = strict:
    # such numbers are refused with a message asking for the country code,
    # because guessing the country silently misdirects messages. Set to `91`
    # when every sign-up sheet is Indian. Numbers that already carry a
    # country code (+..., 00..., or 11-15 digits) are never changed.
    default_country_code: str = ""

    # How late a scheduled job may start. If the backend was down when a job
    # was due, it still runs when it comes back within this many seconds;
    # later than that the job is marked `missed` and is NOT sent (a webinar
    # reminder arriving after the webinar is worse than none).
    missed_job_grace_s: int = Field(default=300, ge=1, le=86400)

    # Sending limits, counted over a rolling 24 hours. The global cap covers every
    # message Watify sends; the per-key cap covers one API key. Waiting messages
    # count as used, so a cap cannot be dodged by queueing.
    daily_cap_global: int = Field(default=100, ge=1, le=100000)
    daily_cap_per_key: int = Field(default=50, ge=1, le=100000)
    # Shortest pause between messages a key may ask for (the website is unchanged).
    key_min_delay_s: int = Field(default=5, ge=1, le=300)

    # Reconnect to the saved WhatsApp session when the backend starts, with no
    # QR or pair code. An explicit Disconnect is respected. Set false to
    # require a click on Connect after every restart.
    wa_auto_connect: bool = True
    # After an unexpected WhatsApp disconnect Watify tries to reconnect, waiting
    # these many seconds before each attempt. Empty turns retrying off.
    wa_reconnect_delays: str = "5,15,45,120,300"
    # How often (seconds) a connection that claims to be ready is double-checked,
    # to catch a drop that sent no event.
    wa_probe_s: int = Field(default=15, ge=1, le=600)

    # Outside-the-app alert: when the WhatsApp link drops (and when it is back),
    # Watify POSTs {"event", "text", "content", "at"} as JSON to this address. That
    # shape works with Slack and Discord incoming webhooks, ntfy, Zapier and the
    # like. Empty = no alert (the banner and /api/health still show the state).
    alert_webhook_url: str = ""

    # A person who replies STOP (or similar) is added to the do-not-message list.
    # When true, Watify also sends them one short confirmation.
    optout_reply: bool = True

    # Pressing Send twice (double click, a retry, two tabs) must not message everyone twice: an identical
    # send from the website (same group, message and time) within this many seconds is answered with the
    # first job. 0 turns the guard off. Sends by a key use their Idempotency-Key instead.
    duplicate_send_window_s: int = Field(default=20, ge=0, le=600)

    # When true, a contact with no consent record is skipped at send time
    # (shown as "no_consent"). Off by default: existing contacts have none.
    require_consent: bool = False

    @field_validator("default_country_code")
    @classmethod
    def _check_default_country_code(cls, v: str) -> str:
        v = (v or "").strip().lstrip("+")
        if v and not (v.isascii() and v.isdigit() and 1 <= len(v) <= 3 and v[0] != "0"):
            raise ValueError(
                "WATIFY_DEFAULT_COUNTRY_CODE must be 1-3 digits without a leading 0 or +, e.g. 91"
            )
        return v

    # TKT-0031: per-install identity. install/install.sh generates both
    # values via `openssl rand -hex 32` on fresh setup and preserves
    # them across re-installs. Auth endpoints (TKT-0024) require
    # `app_secret` to operate; the boot guard logs a WARN when empty.
    #   - app_secret: signing key for JWT / cookie HMAC / CSRF tokens.
    #   - api_key:    RETIRED. Programmatic access now uses named, scoped keys
    #                 made on the website's API page. A value here is ignored
    #                 (a warning is logged at startup).
    app_secret: str = ""
    api_key: str = ""

    @field_validator("app_secret")
    @classmethod
    def _secret_long_enough(cls, v: str) -> str:
        # A short secret can be guessed offline from one stolen session cookie.
        # Treat it exactly like a missing one: auth stays closed (503) and the
        # boot log says why. install.sh generates 64 hex characters.
        global SECRET_REJECTED_LENGTH
        v = (v or "").strip()
        if v and len(v) < MIN_SECRET_LENGTH:
            SECRET_REJECTED_LENGTH = len(v)
            return ""
        return v

    # TKT-0024: JWT lifetimes. Access is short so a stolen token expires
    # quickly; refresh is long but its signing key mixes in
    # user.refresh_secret which rotates on logout, killing all extant
    # refresh tokens in one move.
    jwt_access_minutes: int = 15
    jwt_refresh_days: int = 7


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
