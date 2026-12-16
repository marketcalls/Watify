"""Phase 1 checks for API keys, scopes and the group/contact API, against a
throwaway backend. Nothing is sent to WhatsApp.

usage: agent_api_eval.py PORT APP_DB OUT_JSON ENV_KEY
ENV_KEY is the retired WATIFY_API_KEY value the backend was started with; it
must be refused.
"""
import json, sqlite3, sys, threading, urllib.error, urllib.request, http.cookiejar
from datetime import datetime, timedelta, timezone

port, appdb, out, env_key = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
base = f"http://127.0.0.1:{port}"
results = []


def rec(cid, ok, note=""):
    results.append({"id": cid, "pass": bool(ok), "note": str(note)[:160]})
    print(("PASS " if ok else "FAIL ") + cid + (" - " + str(note)[:100] if note else ""))


jar = http.cookiejar.CookieJar()
sess = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
bare = urllib.request.build_opener()


def call(opener, method, path, body=None, headers=None):
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers=h)
    try:
        with opener.open(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw.decode(errors="replace")


def web(method, path, body=None):  # the website: cookie + browser header
    return call(sess, method, path, body, {"X-Requested-With": "XMLHttpRequest"})


def kc(key, method, path, body=None, bearer=False):  # an agent: a key, no browser header
    h = {"Authorization": "Bearer " + key} if bearer else {"X-API-Key": key}
    return call(bare, method, path, body, h)


PW = "Throwaway-" + "x9Qm2" + "-pass-77"
st, _ = web("POST", "/api/auth/register", {"username": "agentowner", "password": PW})
rec("setup.register", st in (200, 201), st)
st, _ = web("POST", "/api/auth/login", {"username": "agentowner", "password": PW})
rec("setup.login", st == 200, st)


def mk(name, scopes, days=90):
    st, k = web("POST", "/api/keys", {"name": name, "scopes": scopes, "expires_in_days": days, "password": PW})
    assert st == 201, (name, st, k)
    return k


# ---------- keys
st, k = web("POST", "/api/keys", {"name": "NoPw", "scopes": ["groups:read"]})
rec("K1 creating a key from the browser needs no password", st == 201, st)
if st == 201:
    web("DELETE", f"/api/keys/{k['id']}")
full = mk("Everything", ["groups:read", "contacts:read", "groups:write", "groups:delete", "contacts:write", "jobs:read", "jobs:cancel", "wa:read", "wa:control"])
rec("K2 secret is wfy_ and shown on creation", full["secret"].startswith("wfy_") and len(full["secret"]) >= 40, full["prefix"])
st, lst = web("GET", "/api/keys")
rec("K3 list never shows a secret", st == 200 and full["secret"] not in json.dumps(lst) and "secret" not in json.dumps(lst))
con = sqlite3.connect(appdb)
rows = con.execute("select key_hash, prefix from api_key").fetchall(); con.close()
rec("K4 only a hash is stored", len(rows) >= 1 and all(len(r[0]) == 64 and full["secret"] not in json.dumps(r) for r in rows))
F = full["secret"]
st, _ = kc(F, "GET", "/api/groups"); st2, _ = kc(F, "GET", "/api/groups", bearer=True)
rec("K5 key works via X-API-Key and Bearer", st == 200 and st2 == 200, f"{st}/{st2}")
st, _ = kc(F + "x", "GET", "/api/groups")
rec("K6 a wrong key is refused", st == 401, st)
st, _ = kc(env_key, "GET", "/api/groups")
rec("K7 the retired WATIFY_API_KEY no longer works", st == 401, st)
st, b = kc(F, "GET", "/api/keys")
rec("K8 a key cannot list keys (browser only)", st == 403 and b.get("error") == "session_only", st)
st, _ = kc(F, "POST", "/api/keys", {"name": "x", "scopes": ["groups:read"], "password": PW})
rec("K9 a key cannot create keys", st == 403, st)
st, _ = kc(F, "GET", "/api/auth/me")
rec("K10 a key cannot reach the account routes", st == 401, st)
d = mk("Defaults", ["groups:read", "jobs:read", "wa:read"])
st, r = web("POST", "/api/keys", {"name": "NoSend", "scopes": ["send:create"], "password": PW})

st, r = web("POST", "/api/keys", {"name": "Bogus", "scopes": ["nope:nope"], "password": PW})
rec("K11 an unknown scope is refused", st == 422, st)
st, r = web("POST", "/api/keys", {"name": "Odd", "scopes": ["nope:all"], "password": PW})
rec("K12 unknown scope refused", st == 422, st)
st, who = kc(d["secret"], "GET", "/api/whoami")
rec("K13 whoami shows the key's scopes", st == 200 and who["name"] == "Defaults" and sorted(who["scopes"]) == ["groups:read", "jobs:read", "wa:read"], str(who)[:80])
st, r = web("POST", f"/api/keys/{d['id']}/rotate", {"password": PW})
st1, _ = kc(d["secret"], "GET", "/api/groups"); st2, _ = kc(r["secret"], "GET", "/api/groups")
rec("K14 rotate: new key works, old key dead, scopes kept", st == 201 and st1 == 401 and st2 == 200 and sorted(r["scopes"]) == ["groups:read", "jobs:read", "wa:read"], f"{st}/{st1}/{st2}")
ro = r["secret"]
x = mk("Short", ["groups:read"], days=1)
con = sqlite3.connect(appdb); con.execute("update api_key set expires_at=? where id=?", ((datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S.%f"), x["id"])); con.commit(); con.close()
st, _ = kc(x["secret"], "GET", "/api/groups")
rec("K15 an expired key is refused", st == 401, st)
rv = mk("Revoke me", ["groups:read"])
st, _ = kc(rv["secret"], "GET", "/api/groups")
st2, _ = web("DELETE", f"/api/keys/{rv['id']}")
st3, _ = kc(rv["secret"], "GET", "/api/groups")
rec("K16 revoked key stops at once", st == 200 and st2 == 204 and st3 == 401, f"{st}/{st2}/{st3}")
st, _ = call(bare, "GET", "/api/docs")
rec("K17 API docs page is behind the gate", st == 401, st)
st, sc = web("GET", "/api/keys/scopes")
rec("K18 scope catalogue served to the page", st == 200 and any(s["name"] == "send:create" and s["available"] for s in sc))

# ---------- scopes
st, _ = kc(ro, "POST", "/api/groups", {"name": "nope"})
rec("S1 read-only key cannot create a group", st == 403, st)
st, b = kc(ro, "GET", "/api/jobs")
rec("S2 jobs:read key can list jobs", st == 200, st)
st, b = kc(ro, "DELETE", "/api/jobs/1")
rec("S3 no jobs:cancel scope -> 403", st == 403 and b.get("error") == "insufficient_scope", st)
st, _ = kc(F, "POST", "/api/send", {"group_id": 1, "message": "hi"})
rec("S4 /api/send is refused to a key without send:create", st == 403, st)
st, _ = kc(F, "POST", "/api/wa/test/to", {"phone": "+14155552671", "text": "x"})
st2, _ = kc(F, "POST", "/api/wa/unlink")
rec("S5 test/to and unlink are browser-only", st == 403 and st2 == 403, f"{st}/{st2}")
wr = mk("Writer", ["groups:read", "groups:write", "contacts:write"])["secret"]
st, g = kc(wr, "POST", "/api/groups", {"name": "Scoped"})
gid0 = g["id"]
st2, _ = kc(wr, "DELETE", f"/api/groups/{gid0}")
rec("S6 groups:write cannot delete (needs groups:delete)", st == 201 and st2 == 403, f"{st}/{st2}")
kc(wr, "POST", f"/api/groups/{gid0}/contacts", {"name": "Asha", "phone": "+91 98765 43210"})
st, det = kc(wr, "GET", f"/api/groups/{gid0}")
rec("S7 without contacts:read phone numbers are hidden", st == 200 and "X" in det["contacts"][0]["phone_e164"] and "919876543210" != det["contacts"][0]["phone_e164"], det["contacts"][0]["phone_e164"])
st, det = kc(F, "GET", f"/api/groups/{gid0}")
rec("S8 with contacts:read the full number shows", det["contacts"][0]["phone_e164"] == "919876543210", "")
st, _ = kc(F, "DELETE", f"/api/groups/{gid0}")
rec("S9 groups:delete key deletes a group", st == 204, st)

# ---------- provisioning
st, g = kc(F, "POST", "/api/groups", {"name": "Bootcamp Jan"})
gid = g["id"]
st, r = kc(F, "GET", "/api/groups?name=bootcamp%20JAN")
rec("P1 find by name ignores capitals", st == 200 and len(r) == 1 and r[0]["id"] == gid, "")
st, r = kc(F, "GET", "/api/groups?name=Nope")
rec("P2 unknown name -> empty list", r == [], "")
people = [{"name": "Asha", "phone": "+91 98765 43210"}, {"name": "Ravi", "phone": "+14155552671"}]
st, r = kc(F, "PUT", f"/api/groups/{gid}/contacts", {"contacts": people})
rec("P3 sync creates", st == 200 and r["created"] == 2, st)
st, r = kc(F, "PUT", f"/api/groups/{gid}/contacts", {"contacts": people})
rec("P4 sync is idempotent", r["created"] == 0 and r["unchanged"] == 2 and r["updated"] == 0, "")
st, r = kc(F, "PUT", f"/api/groups/{gid}/contacts", {"contacts": [{"name": "Asha K", "phone": "919876543210"}, {"name": "Meena", "phone": "+447911123456"}], "dry_run": True})
st2, det = kc(F, "GET", f"/api/groups/{gid}")
rec("P5 dry_run reports changes but writes nothing", r["dry_run"] and r["updated"] == 1 and r["created"] == 1 and len(det["contacts"]) == 2 and det["contacts"][0]["name"] == "Asha", str(r)[:80])
st, r = kc(F, "PUT", f"/api/groups/{gid}/contacts", {"contacts": [{"name": "Asha K", "phone": "919876543210"}, {"name": "Meena", "phone": "+447911123456"}]})
rec("P6 sync matches by cleaned phone, renames, adds", r["updated"] == 1 and r["created"] == 1 and r["removed"] == 0 and len(r["contacts"]) == 3, "")
st, r = kc(F, "PUT", f"/api/groups/{gid}/contacts", {"contacts": [{"name": "Asha K", "phone": "919876543210"}], "remove_missing": True})
rec("P7 remove_missing makes the group equal the list", r["removed"] == 2 and len(r["contacts"]) == 1, "")
st, r = kc(F, "PUT", f"/api/groups/{gid}/contacts", {"contacts": [{"name": "Ok", "phone": "+14155552671"}, {"name": "Bad", "phone": "12345"}]})
st2, det = kc(F, "GET", f"/api/groups/{gid}")
rec("P8 one bad row rejects the whole sync", st == 422 and len(det["contacts"]) == 1, st)
many = [{"name": f"P{i}", "phone": f"+1415555{2000+i}"} for i in range(30)]
st, r = kc(F, "PUT", f"/api/groups/{gid}/contacts", {"contacts": many})
rec("P9 group size limit still enforced by sync", st == 409, st)
cid = det["contacts"][0]["id"]
st, r = kc(F, "PATCH", f"/api/groups/{gid}/contacts/{cid}", {"name": "Asha Kumar", "phone": "+91 99999 11111"})
rec("P10 update a contact", st == 200 and r["name"] == "Asha Kumar" and r["phone_e164"] == "919999911111", st)
st, _ = kc(F, "POST", f"/api/groups/{gid}/contacts", {"name": "Dup", "phone": "+919999911111"})
rec("P11 duplicate number refused", st == 409, st)
st, _ = kc(F, "PATCH", f"/api/groups/{gid}/contacts/{cid}", {})
rec("P12 empty update refused", st == 422, st)
st, _ = kc(F, "DELETE", f"/api/groups/{gid}/contacts/{cid}")
rec("P13 delete contact", st == 204, st)
st, _ = kc(F, "PATCH", f"/api/groups/{gid}", {"name": "Bootcamp Feb"})
rec("P14 rename group", st == 200, st)

# ---------- concurrency: the 20-contact limit under parallel adds
st, g2 = kc(F, "POST", "/api/groups", {"name": "Race"})
rid = g2["id"]
kc(F, "PUT", f"/api/groups/{rid}/contacts", {"contacts": [{"name": f"R{i}", "phone": f"+1415555{3000+i}"} for i in range(19)]})
codes = []
def add(i):
    codes.append(kc(F, "POST", f"/api/groups/{rid}/contacts", {"name": f"X{i}", "phone": f"+1415555{4000+i}"})[0])
ts = [threading.Thread(target=add, args=(i,)) for i in range(20)]
[t.start() for t in ts]; [t.join() for t in ts]
st, det = kc(F, "GET", f"/api/groups/{rid}")
rec("C1 20 parallel adds to a 19-contact group: exactly one wins, no 500", codes.count(201) == 1 and codes.count(409) == 19 and len(det["contacts"]) == 20, f"{codes.count(201)} ok, {codes.count(409)} full, others {[c for c in codes if c not in (201,409)]}")

# ---------- jobs: a key cancels only its own
st, grp = kc(F, "POST", "/api/groups", {"name": "Jobs"})
kc(F, "POST", f"/api/groups/{grp['id']}/contacts", {"name": "J", "phone": "+14155552671"})
st, job = web("POST", "/api/send", {"group_id": grp["id"], "message": "later", "schedule": "2030-01-01T00:00:00Z"})
st2, b = kc(F, "DELETE", f"/api/jobs/{job['id']}")
rec("J1 a key cannot cancel a job it did not create", st == 201 and st2 == 403 and b.get("error") == "not_your_job", f"{st}/{st2}")
st, _ = web("DELETE", f"/api/jobs/{job['id']}")
rec("J2 the website can still cancel it", st == 204, st)
st, _ = kc(F, "DELETE", f"/api/groups/{grp['id']}")
rec("J3 a key can delete a group once no messages are waiting", st == 204, st)
st, job = web("POST", "/api/send", {"group_id": rid, "message": "later", "schedule": "2030-01-01T00:00:00Z"})
st2, b = kc(F, "DELETE", f"/api/groups/{rid}")
rec("J4 a key cannot delete a group with waiting messages", st2 == 409 and b.get("error") == "group_has_active_jobs", st2)
web("DELETE", f"/api/jobs/{job['id']}")

# ---------- WhatsApp routes for keys
st, s = kc(F, "GET", "/api/wa/state")
rec("W1 state hides QR and pair code from keys", st == 200 and s["qr_data_url"] is None and s["pair_code"] is None and "session_saved" in s, "")
st, b = kc(F, "POST", "/api/wa/connect", {"phone": "+14155552671"})
rec("W2 a key cannot start pairing", st == 422, st)
st, b = kc(F, "POST", "/api/wa/connect", {})
rec("W3 without a saved session a key cannot connect", st == 409 and b.get("error") == "no_saved_session", st)

# ---------- audit
st, a = web("GET", "/api/audit")
paths = {(r["method"], r["status"]) for r in a} if st == 200 else set()
rec("A1 audit records writes and denials", st == 200 and ("POST", 201) in paths and any(r["status"] == 403 for r in a), len(a) if st == 200 else st)
rec("A2 audit rows name the key", any(r["key_name"] == "Everything" for r in a), "")
st, _ = kc(F, "GET", "/api/audit")
rec("A3 a key cannot read the audit log", st == 403, st)

# ---------- database
con = sqlite3.connect(appdb)
jm = con.execute("pragma journal_mode").fetchone()[0]
ix = con.execute("select count(*) from sqlite_master where name='ux_contact_group_phone'").fetchone()[0]
con.close()
rec("D1 database runs in WAL mode", jm == "wal", jm)
rec("D2 one person once per group is a database rule", ix == 1, ix)

# ---------- lockout (last: it blocks this address for key requests)
st, _ = kc("wfy_" + "0" * 43, "POST", "/api/groups", {"name": "x"})
rec("L1 a wrong key on a write answers 401, not 403 (no oracle)", st == 401, st)
codes = [kc("wfy_" + "0" * 43, "GET", "/api/groups")[0] for _ in range(10)]
first = codes.index(429) if 429 in codes else -1
rec("L2 wrong keys answer 401 until the limit (10 in all, earlier ones counted), then 429", first > 0 and codes[:first] == [401] * first and set(codes[first:]) == {429}, codes)
st, b = kc(F, "GET", "/api/groups")
rec("L3 after the limit even a correct key gets 429", st == 429 and b.get("error") == "too_many_failed_keys", st)
st, _ = kc(F, "POST", "/api/groups", {"name": "y"})
rec("L4 the lock also covers writes", st == 429, st)
st, _ = web("GET", "/api/keys")
rec("L5 the website login is not affected", st == 200, st)

json.dump(results, open(out, "w"), indent=1)
p = sum(r["pass"] for r in results)
print(f"SUMMARY {p}/{len(results)} pass; failing: {[r['id'] for r in results if not r['pass']]}")
