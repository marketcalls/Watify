"""Pytest setup: a throwaway database and secret, set before the app is imported. Nothing touches the real
app.db, the real WhatsApp session or the network. Run from backend/:  uv run pytest"""
import os
import sys
import tempfile
from pathlib import Path

import pytest

_TMP = tempfile.mkdtemp(prefix="watify_pytest_")
os.environ.update(
    WATIFY_APP_DB=os.path.join(_TMP, "app.db"),
    WATIFY_WHATSAPP_DB=os.path.join(_TMP, "wa.db"),
    WATIFY_LOG_FILE=os.path.join(_TMP, "log.txt"),
    WATIFY_APP_SECRET="pytest-" + "a" * 64,
    WATIFY_SESSION_ENCRYPTION_KEY="",
    WATIFY_WA_AUTO_CONNECT="false",
    WATIFY_ALERT_WEBHOOK_URL="",
    WATIFY_RATE_LIMIT_SEND="100000/minute",
    WATIFY_DAILY_CAP_GLOBAL="100000",
)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PASSWORD = "Pytest-" + "Zk8Qw" + "-pass-42"


@pytest.fixture(scope="session")
def app_client():
    """The real app on the throwaway database, signed in as the owner."""
    from fastapi.testclient import TestClient

    from app import db
    from app.main import app

    db.init_db()
    c = TestClient(app, headers={"X-Requested-With": "XMLHttpRequest"})
    assert c.post("/api/auth/register", json={"username": "pytest", "password": PASSWORD}).status_code in (200, 201)
    assert c.post("/api/auth/login", json={"username": "pytest", "password": PASSWORD}).status_code == 200
    return c


@pytest.fixture()
def group(app_client):
    import time

    g = app_client.post("/api/groups", json={"name": f"pt-{time.time_ns()}"}).json()
    return g["id"]
