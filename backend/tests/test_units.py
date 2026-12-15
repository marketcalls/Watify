"""Pure helpers: phone numbers, schedule times, alerts, and the schema-version refusal."""
import http.server
import json
import threading

import pytest

from app import alerts
from app.jid import InvalidPhoneError, normalize_phone, redact_phone
from app.settings import settings
from app.timeutil import ScheduleError, parse_schedule


def test_a_number_without_a_country_code_is_refused():
    with pytest.raises(InvalidPhoneError):
        normalize_phone("9876543210")


def test_a_full_number_is_normalised_to_digits():
    assert normalize_phone("+91 98765 43210") == "919876543210"


def test_redaction_hides_the_middle():
    assert redact_phone("919876543210").startswith("91") and "XX" in redact_phone("919876543210")


def test_a_schedule_without_a_time_zone_is_refused():
    with pytest.raises(ScheduleError):
        parse_schedule("2030-01-01T10:00:00")
    assert parse_schedule("2030-01-01T10:00:00+05:30").utcoffset().total_seconds() == 0


def test_an_alert_with_no_address_does_nothing(monkeypatch):
    started = []
    monkeypatch.setattr(settings, "alert_webhook_url", "")
    monkeypatch.setattr(alerts.threading, "Thread", lambda *a, **k: started.append(1))
    alerts.notify("x", "y")
    assert started == []


def test_an_alert_posts_json_in_the_background():
    got = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    old = settings.alert_webhook_url
    settings.alert_webhook_url = f"http://127.0.0.1:{srv.server_port}/hook"
    try:
        alerts.notify("link_lost", "Watify: test")
        for _ in range(50):
            if got:
                break
            threading.Event().wait(0.1)
    finally:
        settings.alert_webhook_url = old
        srv.shutdown()
    assert got and got[0]["event"] == "link_lost" and got[0]["text"] == got[0]["content"] == "Watify: test"


def test_a_database_from_a_newer_release_is_refused(tmp_path, monkeypatch):
    import sqlite3

    from app import db

    path = tmp_path / "newer.db"
    c = sqlite3.connect(path)
    c.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 5}")
    c.commit()
    c.close()
    from sqlalchemy import create_engine

    monkeypatch.setattr(db, "engine", create_engine(f"sqlite:///{path}"))
    with pytest.raises(RuntimeError, match="newer Watify"):
        db.init_db()
