"""Lazy import of the native wars package (split out of whatsapp.py).

The wars wheel is large; if it is missing the rest of the app must still boot.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any
log = logging.getLogger(__name__)

# TKT-0012 + TKT-0013: lazy wars import. The wars wheel is large
# (~30 MB native code with bundled Rust). If it is missing or fails
# to build, the rest of the FastAPI app still has to boot so the
# operator can hit /api/health, /api/groups, /api/jobs and read the
# /connect page's error state. The two pieces stay paired here:
#   - RUST_LOG defaults via setdefault BEFORE the actual import.
#   - WarsNotInstalled sentinel raised on ImportError / build error.
#     Worker thread catches it and sets state="error" + last_error so
#     the frontend ErrorPanel surfaces the install hint.

_WARS_INSTALL_HINT = (
    "wars package is not installed or failed to build. Run "
    "`uv sync` (or `uv pip install wars`) inside the backend/ "
    "directory to enable the WhatsApp integration."
)


class WarsNotInstalled(RuntimeError):
    """Sentinel raised when `import wars` fails. Carries the friendly
    install hint as its message and preserves the original cause for
    debugging."""

    def __init__(self, cause: BaseException | None = None) -> None:
        super().__init__(_WARS_INSTALL_HINT)
        if cause is not None:
            self.__cause__ = cause


# Module-level cache. Two-level: once we've tried and failed we don't
# retry on every connect call -- the operator needs to fix their env
# and restart.
_wars_module: Any | None = None
_wars_attempt_failed: bool = False
_wars_import_error: BaseException | None = None
_wars_import_lock = threading.Lock()


def _import_wars() -> Any:
    """Lazily import wars. Caches the module on success and the error
    on failure. Sets `RUST_LOG` defaults exactly once, immediately
    before the first import attempt (TKT-0012).
    """
    global _wars_module, _wars_attempt_failed, _wars_import_error
    with _wars_import_lock:
        if _wars_module is not None:
            return _wars_module
        if _wars_attempt_failed:
            raise WarsNotInstalled(_wars_import_error)

        os.environ.setdefault(
            "RUST_LOG",
            "error"
            ",wacore::send=off"
            ",whatsapp_rust::message=off"
            ",wacore_libsignal::protocol::session_cipher=off",
        )
        try:
            import wars as _mod
        except Exception as e:  # noqa: BLE001 -- catch ImportError + Rust build errors
            _wars_attempt_failed = True
            _wars_import_error = e
            log.exception("wars import failed; backend will report wars_not_installed state")
            raise WarsNotInstalled(e) from e
        _wars_module = _mod
        log.info("wars module loaded lazily (version=%s)", getattr(_mod, "__version__", "?"))
        return _wars_module
