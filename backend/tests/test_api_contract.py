"""One error envelope everywhere, consent on contacts, and the double-send guard."""
import datetime as dt
import re


def _future():
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_every_error_has_error_detail_and_request_id(app_client):
    cases = [
        app_client.get("/api/groups/999999"),
        app_client.get("/api/jobs/999999"),
        app_client.post("/api/groups", json={"name": ""}),
        app_client.get("/api/nothing-here"),
        app_client.put("/api/health"),
    ]
    for r in cases:
        body = r.json()
        assert {"error", "detail", "request_id"} <= set(body), (r.status_code, body)
        assert re.fullmatch(r"[a-z][a-z0-9_]*", body["error"]), body
        assert isinstance(body["detail"], str) and body["detail"]


def test_a_refused_value_lists_the_fields_at_fault(app_client):
    r = app_client.post("/api/groups", json={"name": ""})
    assert r.status_code == 422
    body = r.json()
    assert body["error"] == "validation_error"
    assert body["fields"] and {"field", "message"} <= set(body["fields"][0])


def test_the_openapi_document_declares_the_shared_error_schema(app_client):
    spec = app_client.get("/api/openapi.json").json()
    assert {"error", "detail", "request_id"} <= set(spec["components"]["schemas"]["ApiError"]["properties"])
    assert "404" in spec["paths"]["/api/groups/{group_id}"]["get"]["responses"]


def test_consent_is_stored_read_back_and_counted(app_client, group):
    ok = app_client.post(f"/api/groups/{group}/contacts", json={"name": "A", "phone": "+919822200001", "consent_source": "signup_form", "consent_note": "counter"})
    assert ok.status_code == 201 and ok.json()["consent_source"] == "signup_form" and ok.json()["consent_at"]
    bare = app_client.post(f"/api/groups/{group}/contacts", json={"name": "B", "phone": "+919822200002"})
    assert bare.status_code == 201 and bare.json()["consent_source"] == ""
    row = next(g for g in app_client.get("/api/groups").json() if g["id"] == group)
    assert row["contact_count"] == 2 and row["consent_missing"] == 1
    bad = app_client.post(f"/api/groups/{group}/contacts", json={"name": "C", "phone": "+919822200003", "consent_source": "made-up"})
    assert bad.status_code == 422


def test_pressing_send_twice_gives_one_job(app_client, group):
    app_client.post(f"/api/groups/{group}/contacts", json={"name": "A", "phone": "+919833300001"})
    body = {"group_id": group, "message": "pytest double click", "schedule": _future()}
    first, second = app_client.post("/api/send", json=body), app_client.post("/api/send", json=body)
    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert second.headers["Idempotent-Replay"] == "true"
    other = app_client.post("/api/send", json={**body, "message": "a different message"})
    assert other.status_code == 201 and other.json()["id"] != first.json()["id"]
