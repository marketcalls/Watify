"""Tell the owner outside the app that something needs attention.

Today that is the WhatsApp link: lost, restored, or needing a new QR scan. The message goes to one
address the owner sets (WATIFY_ALERT_WEBHOOK_URL) as JSON, in a shape that Slack and Discord incoming
webhooks, ntfy, Zapier and similar tools accept: {"event", "text", "content", "at"}.

Rules: it never blocks the caller (a thread, 5 second limit), never raises, sends nothing when no
address is set, and keeps phone numbers and secrets out of the text.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone

from app.settings import settings

log = logging.getLogger(__name__)

TIMEOUT_S = 5.0


def _post(url: str, event: str, text: str) -> None:
    body = json.dumps(
        {"event": event, "text": text, "content": text, "at": datetime.now(timezone.utc).isoformat()}
    ).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:  # noqa: S310 (scheme checked in notify)
            log.info("alert sent: %s (answer %s)", event, r.status)
    except urllib.error.HTTPError as e:
        log.warning("alert failed: %s (the address answered %s)", event, e.code)
    except Exception as e:  # noqa: BLE001
        log.warning("alert failed: %s (%s)", event, type(e).__name__)


def notify(event: str, text: str) -> None:
    """Send one alert in the background. Does nothing when no address is configured."""
    url = (settings.alert_webhook_url or "").strip()
    if not url:
        return
    if not url.lower().startswith(("http://", "https://")):
        log.warning("alert failed: %s (WATIFY_ALERT_WEBHOOK_URL must start with http:// or https://)", event)
        return
    threading.Thread(target=_post, args=(url, event, text), name="watify-alert", daemon=True).start()
