import datetime as dt, http.client, json, sqlite3, sys
DB = sys.argv[1]
def call(m, p, b=None, ck=None):
    h = {"X-Requested-With": "XMLHttpRequest"}
    if ck: h["Cookie"] = "; ".join(f"{k}={v}" for k, v in ck.items())
    d = json.dumps(b).encode() if b is not None else None
    if d: h["Content-Type"] = "application/json"
    c = http.client.HTTPConnection("127.0.0.1", 18767, timeout=30); c.request(m, p, body=d, headers=h)
    r = c.getresponse(); t = r.read().decode(); sc = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]; c.close()
    return r.status, (json.loads(t) if t[:1] and t[:1] in "{[" else t), sc
s, j, sc = call("POST", "/api/auth/login", {"username": "ops", "password": "bootcamp-ops-2026"})
ck = {x.split("=", 1)[0]: x.split("=", 1)[1].split(";", 1)[0] for x in sc}
gid = [g["id"] for g in call("GET", "/api/groups", ck=ck)[1] if g["name"] == "Msg"][0]
ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
tgt = (dt.datetime.now(ist) + dt.timedelta(days=3)).replace(hour=19, minute=0, second=0, microsecond=0)
intended_utc = tgt.astimezone(dt.timezone.utc)
print("intended: 19:00 IST =", intended_utc.strftime("%Y-%m-%d %H:%M"), "UTC")
out = {}
for name, sched in (("naive 19:00 (no offset)", tgt.replace(tzinfo=None).isoformat()), ("19:00+05:30", tgt.isoformat())):
    st, jb, _ = call("POST", "/api/send", {"group_id": gid, "message": "tz-" + name, "schedule": sched}, ck=ck)
    jid = jb["id"]
    api_resp = jb["scheduled_at"]
    api_list = [x for x in call("GET", "/api/jobs", ck=ck)[1] if x["id"] == jid][0]["scheduled_at"]
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    nrt = con.execute("select next_run_time from apscheduler_jobs where id=?", (f"send_job_{jid}",)).fetchone()
    con.close()
    fire = dt.datetime.fromtimestamp(nrt[0], dt.timezone.utc) if nrt else None
    ist_fire = fire.astimezone(ist) if fire else None
    print(f"{name:24} -> API scheduled_at={api_resp} (list: {api_list}); scheduler fires {fire:%Y-%m-%d %H:%M} UTC = {ist_fire:%Y-%m-%d %H:%M} IST; "
          f"off from intended by {(fire - intended_utc).total_seconds()/3600:+.1f} h")
    call("DELETE", f"/api/jobs/{jid}", ck=ck)
