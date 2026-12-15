import json, sys, time, datetime as dt, http.client
PORT = 18765
STATE = sys.argv[2]
def call(method, path, body=None, ck=None):
    h = {"X-Requested-With": "XMLHttpRequest"}
    if ck: h["Cookie"] = "; ".join(f"{k}={v}" for k, v in ck.items())
    d = None
    if body is not None:
        d = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
    c.request(method, path, body=d, headers=h); r = c.getresponse(); t = r.read().decode()
    sc = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]; c.close()
    return r.status, (json.loads(t) if t[:1] in "{[" else t), sc
def login():
    s, j, sc = call("POST", "/api/auth/login", {"username": "owner", "password": "twelve-chars"})
    assert s == 200, (s, j)
    return {x.split("=", 1)[0]: x.split("=", 1)[1].split(";", 1)[0] for x in sc}
cmd = sys.argv[1]
ck = login()
st = json.load(open(STATE)) if cmd == "check" else {}
if cmd in ("setup", "setup2"):
    groups = call("GET", "/api/groups", ck=ck)[1]
    gid = [g["id"] for g in groups if g["name"] == "JobsGroup"][0]
    now = dt.datetime.now(dt.timezone.utc)
    if cmd == "setup":
        st["JC_running_when_killed"] = call("POST", "/api/send", {"group_id": gid, "message": "jc", "min_delay_s": 25, "max_delay_s": 25}, ck)[1]["id"]
        st["JA_due_during_short_downtime"] = call("POST", "/api/send", {"group_id": gid, "message": "ja", "schedule": (now + dt.timedelta(seconds=40)).isoformat()}, ck)[1]["id"]
    else:
        st = json.load(open(STATE))
        st["JB_due_during_long_downtime"] = call("POST", "/api/send", {"group_id": gid, "message": "jb", "schedule": (now + dt.timedelta(seconds=30)).isoformat()}, ck)[1]["id"]
    json.dump(st, open(STATE, "w"))
    print("scheduled", st)
else:
    for name, jid in st.items():
        d = call("GET", f"/api/jobs/{jid}", ck=ck)[1]
        print(f"{name}: job {jid} status={d['status']} started={d['started_at']} finished={d['finished_at']} attempts={[ (a['status'], a['error']) for a in d['attempts']]}")
