"""GET /api/contacts?q=: find a person across groups."""
import time


def _group(c):
    return c.post("/api/groups", json={"name": f"cs-{time.time_ns()}"}).json()["id"]


def test_finds_a_person_in_every_group_by_name_and_by_number(app_client):
    tag = f"Zed{time.time_ns() % 100000}"
    g1, g2, g3 = _group(app_client), _group(app_client), _group(app_client)
    for g in (g1, g2):
        assert app_client.post(f"/api/groups/{g}/contacts", json={"name": f"{tag} Rao", "phone": "+91 98123 45678"}).status_code == 201
    assert app_client.post(f"/api/groups/{g3}/contacts", json={"name": "Someone Else", "phone": "+91 90000 11111"}).status_code == 201

    by_name = app_client.get("/api/contacts", params={"q": tag.lower()}).json()
    assert sorted(h["group_id"] for h in by_name) == sorted([g1, g2])
    assert all(h["group_name"] and h["phone_e164"] == "919812345678" for h in by_name)

    by_number = app_client.get("/api/contacts", params={"q": "+91 98123 456"}).json()
    assert {h["group_id"] for h in by_number} >= {g1, g2}
    assert g3 not in {h["group_id"] for h in by_number}


def test_a_hit_can_be_removed_from_its_group(app_client):
    g = _group(app_client)
    cid = app_client.post(f"/api/groups/{g}/contacts", json={"name": "Remove Me Qx", "phone": "+91 97000 12345"}).json()["id"]
    hit = [h for h in app_client.get("/api/contacts", params={"q": "remove me qx"}).json() if h["group_id"] == g][0]
    assert hit["id"] == cid
    assert app_client.delete(f"/api/groups/{hit['group_id']}/contacts/{hit['id']}").status_code == 204
    assert not [h for h in app_client.get("/api/contacts", params={"q": "remove me qx"}).json() if h["group_id"] == g]


def test_no_match_short_query_and_wildcards(app_client):
    assert app_client.get("/api/contacts", params={"q": "zzzz-nobody-here"}).json() == []
    r = app_client.get("/api/contacts", params={"q": "a"})
    assert r.status_code == 422 and r.json()["error"] == "validation_error"
    # % and _ are searched as plain characters, not as wildcards
    assert app_client.get("/api/contacts", params={"q": "%%"}).json() == []


def test_two_digits_do_not_match_numbers(app_client):
    g = _group(app_client)
    app_client.post(f"/api/groups/{g}/contacts", json={"name": "Num Only", "phone": "+91 96000 77777"})
    assert not [h for h in app_client.get("/api/contacts", params={"q": "77"}).json() if h["group_id"] == g]
    assert [h for h in app_client.get("/api/contacts", params={"q": "7777"}).json() if h["group_id"] == g]
