"""Types and constants of the WhatsApp link (split out of whatsapp.py)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional

from app.settings import settings

# TKT-0016: `paired` is an interim state distinct from `ready`. In a
# protocol where the linked-devices handshake completes BEFORE the
# initial chat-history sync, `paired` would be the post-handshake,
# pre-sync moment and `ready` would be the post-sync, send-eligible
# state. wars 0.1.3 does not expose a separate sync-complete signal,
# so the runtime currently collapses to `ready` once on_connected
# fires AND wa.is_connected() returns True (see _check_connected).
# The `paired` literal is reserved so callers can pattern-match on it
# in a forward-compatible way; nothing in this module produces it
# today.
State = Literal["disconnected", "pairing", "paired", "ready", "error"]

DB_PATH = Path(settings.whatsapp_db).resolve()

# Auto-cycle settings. wars's pairing window is ~5 minutes; if `on_qr`
# stops firing for more than QR_STALE_THRESHOLD_S the watchdog cycles
# the worker so the user is not left staring at a permanently expired
# QR. See TKT-0019.
QR_STALE_THRESHOLD_S = 45
WATCHDOG_INTERVAL_S = 5

# How long a caller waits for wars to accept one message. The worker owns
# the only wars handle, so a slow send also delays the ones queued behind it.
SEND_TIMEOUT_S = 30.0

_PREF_MANUAL_DISCONNECT = "wa_manual_disconnect"


class SendFailed(RuntimeError):
    """wars refused or could not complete one send. The client itself is fine."""


class SendTimeout(SendFailed):
    """No answer from wars in SEND_TIMEOUT_S. The message may still go out."""


@dataclass
class ClientState:
    state: State = "disconnected"
    qr_data_url: Optional[str] = None
    # TKT-0014: pair-code mode -- when the operator opts in by passing
    # a phone number to /api/wa/connect, wars asks Meta for an 8-char
    # code via @wa.on_pair_code. The code surfaces here so the UI can
    # render "Type this on your phone".
    pair_code: Optional[str] = None
    owner_phone: Optional[str] = None
    last_error: Optional[str] = None
    last_event_at: Optional[str] = None
    db_path: str = field(default_factory=lambda: str(DB_PATH))
    # Connection health. problem_code is None when all is well, "link_lost"
    # while the link dropped unexpectedly and Watify is (or was) retrying, and
    # "relink_needed" when WhatsApp wants a fresh QR (the phone unlinked it).
    problem_code: Optional[str] = None
    lost_at: Optional[str] = None
