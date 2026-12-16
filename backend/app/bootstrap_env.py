"""Create `backend/.env` on the very first start.

If `backend/.env` does not exist, it is made from `.env.example` and given a
fresh app secret and a fresh WhatsApp-session encryption key. It runs before
the settings are read (see `settings.py`), so the first start already has them.

What it never does:
  - touch a `.env` that exists, even one with empty values (that is a choice);
  - run when `WATIFY_APP_SECRET` or `WATIFY_SESSION_ENCRYPTION_KEY` is already
    in the process environment (the settings are managed from outside, as in
    tests and evals), or when `WATIFY_AUTO_ENV` is `0`, `false` or `no`;
  - print or log a secret. The file is created readable by its owner only.

Also usable by hand, for example from update.sh:  python -m app.bootstrap_env
"""

import os
import secrets
import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_APP_LINE = "# WATIFY_APP_SECRET=replace-with-64-hex-chars"
_KEY_LINE = "# WATIFY_SESSION_ENCRYPTION_KEY=replace-with-44-char-fernet-key"

# Set to the path when this process created the file, so startup can say so.
CREATED_PATH: Path | None = None


def _new_session_key() -> str:
    from cryptography.fernet import Fernet

    return Fernet.generate_key().decode()


def _template(example: Path) -> str:
    try:
        return example.read_text(encoding="utf-8")
    except OSError:
        return "# Watify backend configuration.\n"


def _fill(text: str, app_secret: str, session_key: str) -> str:
    """Put the two values in place of the commented examples (or append them)."""
    text = text.replace("\r\n", "\n")
    for line, name, value in (
        (_APP_LINE, "WATIFY_APP_SECRET", app_secret),
        (_KEY_LINE, "WATIFY_SESSION_ENCRYPTION_KEY", session_key),
    ):
        if line in text:
            text = text.replace(line, f"{name}={value}")
        else:
            text = text.rstrip("\n") + f"\n{name}={value}\n"
    return text


def ensure_env(backend_dir: Path = _BACKEND_DIR, environ=os.environ) -> Path | None:
    """Create backend/.env if it is missing. Returns the path when it was created."""
    global CREATED_PATH
    if environ.get("WATIFY_AUTO_ENV", "1").strip().lower() in ("0", "false", "no"):
        return None
    if "WATIFY_APP_SECRET" in environ or "WATIFY_SESSION_ENCRYPTION_KEY" in environ:
        return None
    target = backend_dir / ".env"
    if target.exists():
        return None
    body = _fill(_template(backend_dir / ".env.example"), secrets.token_hex(32), _new_session_key())
    header = "# Created automatically on the first start. Secrets below are unique to this install.\n# Do not commit this file.\n\n"
    try:
        # "x" fails if another process created it a moment ago; the file is then theirs.
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return None
    except OSError:
        return None  # read-only folder: start with defaults, as before
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(header + body)
    CREATED_PATH = target
    return target


if __name__ == "__main__":
    made = ensure_env()
    print(f"created {made}" if made else "backend/.env already exists (or auto-create is off); nothing changed")
    sys.exit(0)
