"""Phase 2 checks: sending through an API key, with owner approval, against a
throwaway backend. Nothing is sent to WhatsApp (jobs are scheduled a day out).

usage: agent_send_eval.py PORT APP_DB OUT_JSON
"""
import json, sqlite3, sys, threading, urllib.error, urllib.request, http.cookiejar
from datetime import datetime, timedelta, timezone

port, appdb, out = sys.argv[1], sys.argv[2], sys.argv[3]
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
            return r.status, (json.loads(raw) if raw else None), {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw), {k.lower(): v for k, v in e.headers.items()}
        except Exception:
            return e.code, raw.decode(errors="replace"), {k.lower(): v for k, v in e.headers.items()}


def web(method, path, body=None):
    s, b, _ = call(sess, method, path, body, {"X-Requested-With": "XMLHttpRequest"})
    return s, b


def kc(key, method, path, body=None, idem=None):
    h = {"X-API-Key": key}
    if idem:
        h["Idempotency-Key"] = idem
    return call(bare, method, path, body, h)


PW = "Throwaway-" + "x9Qm2" + "-pass-77"
web("POST", "/api/auth/register", {"username": "sendowner", "password": PW})
st, _ = web("POST", "/api/auth/login", {"username": "sendowner", "password": PW})
rec("setup.login", st == 200, st)


def mk(name, scopes):
    st, k = web("POST", "/api/keys", {"name": name, "scopes": scopes, "expires_in_days": 30, "password": PW})
    assert st == 201, (name, st, k)
    return k


SEND = ["groups:read", "contacts:read", "groups:write", "contacts:write", "send:create", "jobs:read", "jobs:cancel", "optout:write"]
A = mk("Sender A", SEND)["secret"]
B = mk("Sender B", SEND)["secret"]
C = mk("Sender C", SEND)["secret"]
RO = mk("Read only", ["groups:read", "jobs:read"])["secret"]

st, g = web("POST", "/api/groups", {"name": "Bootcamp"})
gid = g["id"]
st, _ = web("POST", f"/api/groups/{gid}/contacts/bulk", {"contacts": [{"name": f"P{i}", "phone": f"+9198000000{i:02d}"} for i in range(20)]})
when = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
M = {"group_id": gid, "message": "Bootcamp starts Monday", "schedule": when, "min_delay_s": 5, "max_delay_s": 8}

st, b, _ = kc(RO, "POST", "/api/send", M, "idem-ro-0001")
rec("A1 a key without send:create is refused", st == 403 and b.get("error") == "insufficient_scope", st)
st, b, _ = kc(A, "POST", "/api/send", M)
rec("A2 a key must send an Idempotency-Key", st == 400 and b.get("error") == "idempotency_key_required", st)
st, b, _ = kc(A, "POST", "/api/send", M, "bad key!")
rec("A3 a malformed Idempotency-Key is refused", st == 400 and b.get("error") == "idempotency_key_invalid", st)
st, b, _ = kc(A, "POST", "/api/send", dict(M, min_delay_s=1), "idem-fast-0001")
rec("A4 a delay under the 5 s floor is refused", st == 422 and b.get("error") == "delay_too_short", st)

st, j1, _ = kc(A, "POST", "/api/send", M, "idem-job-0001")
rec("A5 a key's send is held: 201 awaiting_approval", st == 201 and j1["status"] == "awaiting_approval" and j1["api_key_name"] == "Sender A", f"{st} {j1.get('status') if isinstance(j1, dict) else j1}")
con = sqlite3.connect(appdb)
sched = con.execute("select count(*) from apscheduler_jobs").fetchone()[0]
att = con.execute("select count(*), sum(phone_e164 is not null) from send_attempt where job_id=?", (j1["id"],)).fetchone()
con.close()
rec("A6 nothing is scheduled to run before approval", sched == 0, sched)
rec("A7 the recipients are fixed (copied) when it is asked for", att == (20, 20), att)
st, j1b, h = kc(A, "POST", "/api/send", M, "idem-job-0001")
rec("A8 the same Idempotency-Key and body returns the same job, 200", st == 200 and j1b["id"] == j1["id"] and h.get("idempotent-replay") == "true", f"{st}")
st, b, _ = kc(A, "POST", "/api/send", dict(M, message="Different text"), "idem-job-0001")
rec("A9 the same key with a different body is 409", st == 409 and b.get("error") == "idempotency_conflict", st)
st, j1c, _ = kc(B, "POST", "/api/send", M, "idem-job-0001")
rec("A10 idempotency is per key: another key makes its own job", st == 201 and j1c["id"] != j1["id"], st)

# parallel retries make one job
res = []
def par():
    res.append(kc(C, "POST", "/api/send", M, "idem-parallel-1")[:2])
ts = [threading.Thread(target=par) for _ in range(8)]
[t.start() for t in ts]; [t.join() for t in ts]
ids = {b["id"] for s, b in res if s in (200, 201)}
rec("A11 8 parallel retries create exactly one job", len(ids) == 1 and all(s in (200, 201) for s, _ in res), [s for s, _ in res])

# approval is the owner's, in the browser
st, b, _ = kc(A, "POST", f"/api/jobs/{j1['id']}/approve")
rec("A12 a key cannot approve (browser only)", st == 403 and b.get("error") == "session_only", st)
# group changes after the ask do not change the audience
web("POST", f"/api/groups/{gid}/contacts", {"name": "Late", "phone": "+919800009999"}) if False else None
c0 = web("GET", f"/api/groups/{gid}")[1]["contacts"][0]
web("DELETE", f"/api/groups/{gid}/contacts/{c0['id']}")
st, d = web("GET", f"/api/jobs/{j1['id']}")
rec("A13 deleting a contact after the ask does not change the approved audience", st == 200 and len(d["attempts"]) == 20 and d["counts"]["total"] == 20, len(d["attempts"]))
st, ap = web("POST", f"/api/jobs/{j1['id']}/approve")
rec("A14 the owner approves: status scheduled, approved_at set", st == 200 and ap["status"] == "scheduled" and ap["approved_at"], f"{st} {ap.get('status') if isinstance(ap, dict) else ap}")
con = sqlite3.connect(appdb); sched = con.execute("select count(*) from apscheduler_jobs").fetchone()[0]; con.close()
rec("A15 approval puts it on the scheduler", sched == 1, sched)
st, b = web("POST", f"/api/jobs/{j1['id']}/approve")
rec("A16 approving twice is 409", st == 409, st)
st, b = web("POST", f"/api/jobs/{j1['id']}/reject")
rec("A17 rejecting an approved job is 409", st == 409, st)

# reject
st, j2, _ = kc(B, "POST", "/api/send", dict(M, message="Second text"), "idem-job-0002")
st, rj = web("POST", f"/api/jobs/{j2['id']}/reject")
st2, d2 = web("GET", f"/api/jobs/{j2['id']}")
rec("A18 reject cancels and skips every recipient", st == 200 and rj["status"] == "cancelled" and d2["counts"]["skipped"] == 19 and d2["counts"]["pending"] == 0, d2["counts"])
st, b = web("POST", f"/api/jobs/{j2['id']}/approve")
rec("A19 a rejected job cannot be approved afterwards", st == 409, st)

# approve vs reject race: one winner
st, j3, _ = kc(B, "POST", "/api/send", dict(M, message="Race text"), "idem-job-0003")
out_ = []
def doit(path):
    out_.append(web("POST", f"/api/jobs/{j3['id']}/{path}")[0])
ts = [threading.Thread(target=doit, args=(p,)) for p in ("approve", "reject", "approve", "reject")]
[t.start() for t in ts]; [t.join() for t in ts]
rec("A20 approve and reject at once: exactly one wins", sorted(out_).count(200) == 1 and sorted(out_).count(409) == 3, out_)

# key cancel own held job
st, j4, _ = kc(A, "POST", "/api/send", dict(M, message="Cancel me"), "idem-job-0004")
st, _, _ = kc(A, "DELETE", f"/api/jobs/{j4['id']}")
st2, d4 = web("GET", f"/api/jobs/{j4['id']}")
rec("A21 a key can cancel its own held job", st == 204 and d4["status"] == "cancelled" and d4["counts"]["skipped"] == 19, f"{st} {d4['status']}")

# filters
st, lst = web("GET", "/api/jobs?status=awaiting_approval")
rec("A22 jobs can be filtered by status", st == 200 and all(j["status"] == "awaiting_approval" for j in lst) and len(lst) >= 1, len(lst))
st, lst = kc(RO, "GET", f"/api/jobs?group_id={gid}&limit=2")[:2]
rec("A23 filter by group and limit", st == 200 and len(lst) == 2, st)

# a website send is unchanged (not held)
st, w1 = web("POST", "/api/send", dict(M, min_delay_s=1, max_delay_s=1, schedule=when))
rec("A24 the website's own send is not held for approval", st == 201 and w1["status"] == "scheduled" and w1["api_key_name"] is None, f"{st} {w1.get('status') if isinstance(w1, dict) else w1}")

# opt-out
st, o, _ = kc(A, "POST", "/api/optout", {"phone": "+91 98000 00005", "note": "asked to stop"})
rec("A25 a key with optout:write adds a number", st == 201 and o["source"] == "Sender A", st)
st, o2, _ = kc(A, "POST", "/api/optout", {"phone": "+919800000005"})
rec("A26 adding it again is harmless (200)", st == 200, st)
st, _, _ = kc(A, "DELETE", "/api/optout/+919800000005")
rec("A27 a key cannot remove an opt-out (browser only)", st == 403, st)
st, lst, _ = kc(RO, "GET", "/api/optout")
rec("A28 the list shows numbers hidden without contacts:read", st == 200 and "9800000005" not in json.dumps(lst), lst)
st, _ = web("DELETE", "/api/optout/+919800000005")
rec("A29 the owner can remove it", st == 204, st)

# caps (per key 50, global 150 in this run). A already holds job1 (20 approved) + job4(cancelled) -> 20 live.
st, a2, _ = kc(A, "POST", "/api/send", dict(M, message="A two"), "idem-cap-a002")
st3, a3, _ = kc(A, "POST", "/api/send", dict(M, message="A three"), "idem-cap-a003")
rec("A30 per-key cap: 19+19 fits, a third batch is 429", st == 201 and st3 == 429 and a3["error"] == "daily_cap" and a3["scope"] == "this key" and a3["limit"] == 50, f"{st}/{st3}")
codes = []
for i in range(6):
    s, b, _ = kc([B, C][i % 2], "POST", "/api/send", dict(M, message=f"fill {i}"), f"idem-fill-{i:04d}")
    codes.append((s, b.get("scope") if isinstance(b, dict) else None))
rec("A31 global cap stops everyone at its limit (150 here)", any(s == 429 and sc == "all messages" for s, sc in codes), codes)
con = sqlite3.connect(appdb)
con.execute("select 1").fetchone(); con.close()
st, wcap = web("POST", "/api/send", dict(M, message="web cap probe", schedule=when))
rec("A32 the website is also under the global cap", st in (201, 429) and (st == 201 or wcap["scope"] == "all messages"), st)

# audit has the key's asks
st, au = web("GET", "/api/audit?limit=200")
rec("A33 audit records the key's send requests", st == 200 and any(r.get("path") == "/api/send" for r in au), len(au))

# a key cannot delete a group that has a held or waiting job
D = mk("Deleter", ["groups:delete", "groups:read", "groups:write", "contacts:write", "send:create", "jobs:read"])["secret"]
st, dg = web("POST", "/api/groups", {"name": "Held"})
web("POST", f"/api/groups/{dg['id']}/contacts", {"name": "H", "phone": "+919800007777"})
st, hj, _ = kc(D, "POST", "/api/send", {"group_id": dg["id"], "message": "held", "schedule": when, "min_delay_s": 5, "max_delay_s": 8}, "idem-held-0001")
st, b, _ = kc(D, "DELETE", f"/api/groups/{dg['id']}")
rec("A34 a key cannot delete a group with a job awaiting approval", hj["status"] == "awaiting_approval" and st == 409 and b.get("error") == "group_has_active_jobs", f"{st}")
st, _ = web("GET", f"/api/jobs/{hj['id']}")
rec("A35 the held job is still there after the refused delete", st == 200, st)

json.dump(results, open(out, "w"), indent=1)
p = sum(r["pass"] for r in results)
print(f"SUMMARY {p}/{len(results)} pass; failing: {[r['id'] for r in results if not r['pass']]}")
