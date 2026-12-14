"""Is Watify working? For cron, systemd timers and uptime monitors.

    python scripts/healthcheck.py [--url http://127.0.0.1:8000] [--webhook URL]

Exit 0: ready and WhatsApp connected.  1: down or not ready.  2: app is up but
WhatsApp is not connected (messages cannot be sent).  Prints one line saying why.
With --webhook (or WATIFY_ALERT_WEBHOOK) a failing check also POSTs
{"text": "..."} to that URL (works with Slack and Discord-style incoming hooks).
Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request


def _get(url: str):
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            return e.code, {}
    except Exception as e:  # noqa: BLE001
        return 0, {"error": e.__class__.__name__}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("WATIFY_HEALTH_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--webhook", default=os.environ.get("WATIFY_ALERT_WEBHOOK", ""))
    a = ap.parse_args()
    base = a.url.rstrip("/")
    code, ready = _get(base + "/api/ready")
    if code != 200 or not ready.get("ready"):
        msg, rc = f"Watify NOT READY (ready={code}, checks={ready.get('checks') or ready.get('error')})", 1
    else:
        _, health = _get(base + "/api/health")
        wa = health.get("whatsapp")
        if wa == "ready":
            print("ok: ready, WhatsApp connected")
            return 0
        msg, rc = f"Watify is up but WhatsApp is '{wa}': messages cannot be sent", 2
    print(msg, file=sys.stderr)
    if a.webhook:
        try:
            req = urllib.request.Request(a.webhook, data=json.dumps({"text": msg}).encode(), headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=10).read()
        except Exception as e:  # noqa: BLE001
            print(f"alert webhook failed: {e.__class__.__name__}", file=sys.stderr)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
