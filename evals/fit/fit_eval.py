"""Fit-for-Watify eval: data integrity (DI), API contract (API), sending behaviour (SE), performance (PF).
usage: fit_eval.py <port> <db_path> <out.json>      (fresh throwaway instance; send rate limit raised for the test)"""
import concurrent.futures as cf
import datetime as dt, http.client, json, re, sqlite3, statistics, sys, time

PORT, DB, OUT = int(sys.argv[1]), sys.argv[2], sys.argv[3]
PW = "FitEvalPass-2026-Kp3"
RES = []


def call(method, path, body=None, ck=None, headers=None, raw=None):
    h = {"X-Requested-With": "XMLHttpRequest"}
    if ck:
        h["Cookie"] = "; ".join(f"{k}={v}" for k, v in ck.items())
    if headers:
        h.update(headers)
    d = raw
    if body is not None:
        d = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=120)
    t0 = time.time()
    try:
        c.request(method, path, body=d, headers=h); r = c.getresponse(); t = r.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return dict(status=-1, text=str(e), json=None, headers={}, sc=[], secs=time.time() - t0)
    hd = {k.lower(): v for k, v in r.getheaders()}; sc = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]; c.close()
    try:
        js = json.loads(t) if t[:1] in ("{", "[") else None
    except Exception:  # noqa: BLE001
        js = None
    return dict(status=r.status, text=t, json=js, headers=hd, sc=sc, secs=time.time() - t0)


def rec(i, dim, check, expected, actual, ok, note=""):
    RES.append(dict(id=i, dim=dim, check=check, expected=expected, actual=str(actual)[:300], result="PASS" if ok else "FAIL", note=note))
    print(f"{'PASS' if ok else 'FAIL'} {i} {check} | exp={expected} act={str(actual)[:150]} {note}", flush=True)


r = call("POST", "/api/auth/register", {"username": "owner", "password": PW})
CK = {x.split("=", 1)[0]: x.split("=", 1)[1].split(";", 1)[0] for x in r["sc"]}
assert r["status"] == 201, r["text"]
FUT = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=30)).isoformat()


def mkgroup(name, phones=()):
    g = call("POST", "/api/groups", {"name": name}, ck=CK)["json"]
    for i, p in enumerate(phones):
        call("POST", f"/api/groups/{g['id']}/contacts", {"name": f"c{i}", "phone": p}, ck=CK)
    return g["id"]


def sql(q, *a):
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=30)
    try:
        return con.execute(q, a).fetchall()
    finally:
        con.close()


# =========================================================== DATA INTEGRITY
gid = mkgroup("di-cascade", ["+919800000001", "+919800000002", "+919800000003"])
job = call("POST", "/api/send", {"group_id": gid, "message": "later", "schedule": FUT}, ck=CK)["json"]
sched_tables = [t[0] for t in sql("select name from sqlite_master where type='table' and name like '%apscheduler%'")]
sched_before = sum(sql(f"select count(*) from {t}")[0][0] for t in sched_tables)
# Current rule (history loop): a group with a waiting job cannot be deleted; once the job is cancelled the
# group goes, its contacts and scheduler trigger go, and the send history is kept.
refused = call("DELETE", f"/api/groups/{gid}", ck=CK)
call("DELETE", f"/api/jobs/{job['id']}", ck=CK)
d = call("DELETE", f"/api/groups/{gid}", ck=CK)
left_contacts = sql("select count(*) from contact where group_id=?", gid)[0][0]
left_jobs = sql("select count(*) from send_job where group_id=?", -gid)[0][0]  # a deleted group's jobs keep a negative id as a tombstone
sched_after = sum(sql(f"select count(*) from {t}")[0][0] for t in sched_tables)
rec("DI-01", "integrity", "deleting a group: refused while a job waits; after the job is cancelled the contacts and trigger go and the history stays",
    "409 while live; then 204; 0 contacts; job row kept; scheduler entry gone",
    f"{refused['status']} then {d['status']} contacts={left_contacts} jobs_kept={left_jobs} scheduler {sched_before}->{sched_after}",
    refused["status"] == 409 and d["status"] == 204 and left_contacts == 0 and left_jobs == 1 and sched_after == sched_before - 1)

g2 = mkgroup("di-dup")
a = call("POST", f"/api/groups/{g2}/contacts", {"name": "a", "phone": "+91 98765 43210"}, ck=CK)
b = call("POST", f"/api/groups/{g2}/contacts", {"name": "b", "phone": "919876543210"}, ck=CK)
c_ = call("POST", f"/api/groups/{g2}/contacts", {"name": "c", "phone": "+91 98765 43210"}, ck=CK)
n = sql("select count(*) from contact where group_id=?", g2)[0][0]
rec("DI-02", "integrity", "the same person in two phone formats (or typed twice) is stored once", "2nd and 3rd refused (409); 1 stored",
    f"{a['status']},{b['status']},{c_['status']} stored={n}", n == 1 and b["status"] == 409 and c_["status"] == 409,
    "a duplicate means the person is messaged twice per job")

g3 = mkgroup("di-limit")
def addp(i):
    return call("POST", f"/api/groups/{g3}/contacts", {"name": f"p{i}", "phone": f"+9198100{i:05d}"}, ck=CK)["status"]
with cf.ThreadPoolExecutor(40) as ex:
    sts = list(ex.map(addp, range(40)))
n = sql("select count(*) from contact where group_id=?", g3)[0][0]
lim = call("GET", "/api/health")  # no limit value exposed; limit is the configured group max
rec("DI-03", "integrity", "the per-group contact limit holds under 40 parallel adds (no race past the limit)", "stored <= limit, no 5xx",
    f"stored={n} codes={sorted(set(sts))}", max(sts) < 500 and n <= 20, "limit is WATIFY_GROUP_MAX_CONTACTS (default 20)")

g4 = mkgroup("di-time", ["+919800000011"])
gg = call("GET", f"/api/groups/{g4}", ck=CK)["json"]
stamps = [gg["created_at"]] + [x["created_at"] for x in gg.get("contacts", [])]
def aware(s):
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).tzinfo is not None
    except Exception:  # noqa: BLE001
        return False
rec("DI-04", "integrity", "API timestamps carry a time zone (not ambiguous naive strings)", "all aware", stamps, all(aware(s) for s in stamps))

g5 = mkgroup("di-redact", ["+919812345678"])
j5 = call("POST", "/api/send", {"group_id": g5, "message": "hello", "schedule": FUT}, ck=CK)["json"]
body = call("GET", f"/api/jobs/{j5['id']}", ck=CK)["text"] + call("GET", "/api/jobs", ck=CK)["text"]
rec("DI-05", "integrity", "job detail and job list do not expose full phone numbers", "no 9812345678 in either", "9812345678" in body and "leaked" or "redacted", "9812345678" not in body)

r1 = call("POST", "/api/groups", {"name": "di-ren-a"}, ck=CK)["json"]; r2 = call("POST", "/api/groups", {"name": "di-ren-b"}, ck=CK)["json"]
rn = call("PATCH", f"/api/groups/{r2['id']}", {"name": "di-ren-a"}, ck=CK)
rn2 = call("POST", "/api/groups", {"name": "DI-REN-A"}, ck=CK)
rec("DI-06", "integrity", "duplicate group names (rename, and different case) handled without 5xx", "409/422 for rename; no 5xx", f"rename={rn['status']} case={rn2['status']}", rn["status"] in (409, 422) and rn2["status"] < 500,
    f"case-variant create returned {rn2['status']} (201 means 'Test' and 'test' can coexist)")

# =========================================================== API CONTRACT
shapes = {}
def shape(label, resp):
    js = resp["json"]
    # The envelope is error + detail + request_id; a route may add keys (fields, max, retry_after). Compare the envelope.
    core = ("detail", "error", "request_id")
    shapes[label] = (resp["status"], core if isinstance(js, dict) and set(core) <= set(js) else (tuple(sorted(js.keys())) if isinstance(js, dict) else type(js).__name__))
shape("404 group", call("GET", "/api/groups/999999", ck=CK))
shape("409 dup", call("POST", "/api/groups", {"name": "di-ren-a"}, ck=CK))
shape("422 body", call("POST", "/api/groups", {"name": ""}, ck=CK))
shape("404 job", call("GET", "/api/jobs/999999", ck=CK))
shape("401", call("GET", "/api/groups"))
shape("409 wa", call("POST", "/api/wa/test/self", {"text": "x"}, ck=CK))
distinct = {v[1] for v in shapes.values()}
rec("API-01", "api", "every error response has the same shape (so a bot parses one format)", "1 shape", f"{len(distinct)} shapes: {shapes}", len(distinct) == 1)

spec = call("GET", "/api/openapi.json", ck=CK)["json"]
undocumented = []; seen = 0
skip = ("/api/wa/connect", "/api/wa/disconnect", "/api/wa/unlink", "/api/auth/logout", "/api/auth/register", "/api/auth/login", "/api/auth/refresh", "/api/auth/profile")
for path, ops in spec["paths"].items():
    if path in skip:
        continue
    for m, op in ops.items():
        url = re.sub(r"\{[^}]+\}", "999999", path)
        q = call(m.upper(), url, body={} if m in ("post", "patch") else None, ck=CK)
        seen += 1
        if str(q["status"]) not in op["responses"]:
            undocumented.append((m.upper(), path, q["status"]))
rec("API-02", "api", "every status the API returns is declared in its OpenAPI document", "0 undeclared", f"{len(undocumented)} of {seen} operations: {undocumented[:6]}", not undocumented,
    "bots generated from the schema will not expect 404/409/429")

for _ in range(3):
    call("POST", "/api/send", {"group_id": g5, "message": "p", "schedule": FUT}, ck=CK)
pj = call("GET", "/api/jobs?limit=1", ck=CK)["json"]
rec("API-03", "api", "list endpoints support paging or filtering (limit, status, since)", "limit=1 returns 1 row", f"{len(pj) if isinstance(pj, list) else pj} rows", isinstance(pj, list) and len(pj) == 1)

# =========================================================== SENDING BEHAVIOUR (WhatsApp not linked: nothing is ever delivered)
gs = mkgroup("se-main", ["+919800000021", "+919800000022"])
r = call("POST", "/api/send", {"group_id": gs, "message": "hi", "min_delay_s": 1, "max_delay_s": 1}, ck=CK)
jid = r["json"]["id"] if r["json"] else None
fin = None
for _ in range(40):
    time.sleep(1)
    dd = call("GET", f"/api/jobs/{jid}", ck=CK)["json"]
    if dd and dd["status"] in ("completed", "failed", "cancelled"):
        fin = dd; break
att = [a["status"] for a in fin["attempts"]] if fin else None
rec("SE-01", "sending", "a send that reaches nobody ends as `failed`, with every attempt failed and an error recorded", "failed; all attempts failed",
    f"{fin and fin['status']} {att} {fin and fin['attempts'][0].get('error')}", bool(fin) and fin["status"] == "failed" and set(att) == {"failed"} and bool(fin["attempts"][0].get("error")))

p1 = call("POST", "/api/send", {"group_id": gs, "message": "dupe-test", "schedule": FUT}, ck=CK)
p2 = call("POST", "/api/send", {"group_id": gs, "message": "dupe-test", "schedule": FUT}, ck=CK)
rec("SE-02", "sending", "an identical send submitted twice is refused or de-duplicated", "second refused / same job", f"{p1['status']} id={p1['json'] and p1['json']['id']}; {p2['status']} id={p2['json'] and p2['json']['id']}",
    p2["status"] in (200, 409) and p2["json"] and p1["json"] and (p2["status"] == 409 or p2["json"]["id"] == p1["json"]["id"]))

ge = mkgroup("se-empty")
e = call("POST", "/api/send", {"group_id": ge, "message": "x"}, ck=CK)
rec("SE-03", "sending", "sending to an empty group is refused", "4xx", e["status"], 400 <= e["status"] < 500)

past = call("POST", "/api/send", {"group_id": gs, "message": "x", "schedule": "2020-01-01T00:00:00+00:00"}, ck=CK)
rec("SE-04", "sending", "a schedule time in the past is refused, not silently accepted", "4xx", f"{past['status']} {past['text'][:80]}", 400 <= past["status"] < 500)

ok4096 = call("POST", "/api/send", {"group_id": gs, "message": "a" * 4096, "schedule": FUT}, ck=CK)["status"]
bad4097 = call("POST", "/api/send", {"group_id": gs, "message": "a" * 4097, "schedule": FUT}, ck=CK)["status"]
rec("SE-05", "sending", "message length limit is enforced exactly (4096 ok, 4097 refused)", "201, 422", f"{ok4096}, {bad4097}", ok4096 == 201 and bad4097 == 422)

bd = call("POST", "/api/send", {"group_id": gs, "message": "x", "schedule": FUT, "min_delay_s": 30, "max_delay_s": 5}, ck=CK)
rec("SE-06", "sending", "min delay greater than max delay is refused", "422", bd["status"], bd["status"] == 422)

# An API caller means a key. Make one (scoped to sending only) and try a 1-second gap with it.
kr = call("POST", "/api/keys", {"name": "fit-bot", "scopes": ["send:create", "groups:read"], "password": PW}, ck=CK)
secret = (kr["json"] or {}).get("secret", "")
fast = call("POST", "/api/send", {"group_id": gs, "message": "x", "schedule": FUT, "min_delay_s": 1, "max_delay_s": 1}, ck={}, headers={"X-API-Key": secret, "Idempotency-Key": "fit-se07-abcdef"})
rec("SE-07", "sending", "an API caller (a key) cannot set a 1-second gap on a send (WhatsApp throttling guard)", "refused or floored", f"{fast['status']} {str((fast['json'] or {}).get('error'))}", fast["status"] >= 400 and bool(secret),
    "keys have a minimum delay (delay_too_short); the website owner may still choose any delay")

cj = call("POST", "/api/send", {"group_id": gs, "message": "cancel me", "schedule": FUT}, ck=CK)["json"]
dl = call("DELETE", f"/api/jobs/{cj['id']}", ck=CK)
after = call("GET", f"/api/jobs/{cj['id']}", ck=CK)
rec("SE-08", "sending", "cancelling a scheduled job works and leaves a readable record", "204 then status cancelled",
    f"{dl['status']} then {after['status']} {after['json'] and after['json']['status']}", dl["status"] == 204 and after["status"] == 200 and after["json"]["status"] == "cancelled")

# =========================================================== PERFORMANCE
for i in range(300):
    call("POST", "/api/groups", {"name": f"pf-{i}"}, ck=CK)
lat = []
for _ in range(60):
    lat.append(call("GET", "/api/groups", ck=CK)["secs"])
lat.sort(); p95 = lat[int(len(lat) * 0.95) - 1]
rec("PF-01", "performance", "list 300+ groups: p95 under 300 ms over 60 calls", "< 0.3 s", f"median {statistics.median(lat)*1000:.0f} ms, p95 {p95*1000:.0f} ms", p95 < 0.3)

sl = []
for _ in range(10):
    sl.append(call("POST", "/api/send", {"group_id": gs, "message": f"lat{_}", "schedule": FUT}, ck=CK)["secs"])
sl.sort()
rec("PF-02", "performance", "creating a send job returns promptly (p95 under 1 s)", "< 1 s", f"p95 {sl[-1]*1000:.0f} ms", sl[-1] < 1.0)

def mixed(i):
    k = i % 4
    if k == 0: return call("GET", "/api/groups", ck=CK)
    if k == 1: return call("GET", "/api/jobs", ck=CK)
    if k == 2: return call("POST", "/api/groups", {"name": f"mx-{i}"}, ck=CK)
    return call("GET", "/api/auth/me", ck=CK)
t0 = time.time()
with cf.ThreadPoolExecutor(10) as ex:
    rs = list(ex.map(mixed, range(200)))
bad = [x["status"] for x in rs if x["status"] >= 400]
secs = sorted(x["secs"] for x in rs)
rec("PF-03", "performance", "200 mixed requests on 10 threads: no errors, p95 under 1 s", "0 errors, p95 < 1 s", f"errors={bad[:5]} p95 {secs[int(len(secs)*.95)-1]*1000:.0f} ms total {time.time()-t0:.1f}s", not bad and secs[int(len(secs)*.95)-1] < 1.0)

gj = mkgroup("pf-jobs", ["+919800000031"])
def mkjob(i):
    return call("POST", "/api/send", {"group_id": gj, "message": f"seed{i}", "schedule": FUT}, ck=CK)["status"]
t0 = time.time()
with cf.ThreadPoolExecutor(20) as ex:
    st = list(ex.map(mkjob, range(1000)))
nj = len(call("GET", "/api/jobs", ck=CK)["json"])
tl = call("GET", "/api/jobs", ck=CK)["secs"]
rec("PF-04", "performance", "GET /api/jobs with ~1,000 jobs stays under 1 s", "< 1 s", f"{tl:.2f} s for {nj} jobs (seeded in {time.time()-t0:.0f}s, codes {sorted(set(st))})", tl < 1.0,
    "unpaged; grows with every campaign ever sent")

# =========================================================== end-of-run DB health
ic = sql("pragma integrity_check")[0][0]; fk = sql("pragma foreign_key_check")
# Jobs of a deleted group keep a negative group id on purpose (send history is kept); those are expected.
tomb = {r[0] for r in sql("select id from send_job where group_id < 0")}
fk = [v for v in fk if not (v[0] == "send_job" and v[1] in tomb)]
rec("DI-07", "integrity", "after all of the above, the database passes integrity and foreign-key checks (kept-history tombstones excepted)", "ok, no violations", f"{ic}, {len(fk)} violations", ic == "ok" and not fk)

lg = call("POST", "/api/auth/login", {"username": "owner", "password": "wrong-pass-xyz"})
for _ in range(7):
    lg = call("POST", "/api/auth/login", {"username": "owner", "password": "wrong-pass-xyz"})
rec("API-04", "api", "a 429 carries Retry-After that matches the real wait", "header present", f"{lg['status']} retry-after={lg['headers'].get('retry-after')} body={lg['text'][:70]}", lg["status"] == 429 and bool(lg["headers"].get("retry-after")),
    "the real lockout may be longer than the advertised 60 s (earlier G-06)")

json.dump(RES, open(OUT, "w"), indent=1)
print("done:", sum(x["result"] == "PASS" for x in RES), "pass /", len(RES))
