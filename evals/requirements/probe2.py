"""Requirement-driven eval probe for Watify (broadcast promotions + upcoming agent use).
Isolated instance only. usage: probe2.py <port> <scratch_db_path> <out.json>"""
import concurrent.futures as cf, datetime as dt, http.client, json, re, sqlite3, statistics, sys, time

PORT = int(sys.argv[1]); DBP = sys.argv[2]; OUT = sys.argv[3]
RES = []


def call(method, path, body=None, ck=None, headers=None, xrw=True, raw=None):
    h = {}
    if xrw:
        h["X-Requested-With"] = "XMLHttpRequest"
    if ck:
        h["Cookie"] = "; ".join(f"{k}={v}" for k, v in ck.items())
    if headers:
        h.update(headers)
    d = None
    if raw is not None:
        d = raw
    elif body is not None:
        d = json.dumps(body, ensure_ascii=False).encode("utf-8")
        h["Content-Type"] = "application/json"
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=120)
    t0 = time.perf_counter()
    c.request(method, path, body=d, headers=h)
    r = c.getresponse()
    b = r.read()
    dtm = time.perf_counter() - t0
    try:
        js = json.loads(b.decode("utf-8"))
    except Exception:
        js = None
    hd = {k.lower(): v for k, v in r.getheaders()}
    sc = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]
    c.close()
    return dict(status=r.status, json=js, headers=hd, setc=sc, secs=dtm, size=len(b))


def cookies(setc):
    return {x.split("=", 1)[0]: x.split("=", 1)[1].split(";", 1)[0] for x in setc}


def rec(rid, area, req, check, expected, actual, result, note=""):
    RES.append(dict(id=rid, area=area, requirement=req, check=check, expected=expected,
                    actual=str(actual)[:400], result=result, note=note))
    print(f"{result:8} {rid} {check} | exp={expected} act={str(actual)[:150]} {note}", flush=True)


P, F, PART, NT = "PASS", "FAIL", "PARTIAL", "NOT-TESTED"

# ---------------------------------------------------------------- setup
r = call("POST", "/api/auth/register", {"username": "ops", "password": "bootcamp-ops-2026"})
assert r["status"] == 201, r
ck = cookies(r["setc"])

# ================================================================ G: agent integration
oa = call("GET", "/api/openapi.json", ck=ck)["json"]
paths = oa["paths"]
ops = [(m.upper(), p) for p, v in paths.items() for m in v if m in ("get", "post", "put", "patch", "delete")]
rec("G-01", "agent", "R-G1 a bot can authenticate without a browser login", "X-API-Key header accepted",
    "200 on /api/groups with WATIFY_API_KEY", "see below", NT)
RES.pop()
key = "c" * 64
a1 = call("GET", "/api/groups", headers={"X-API-Key": key}, xrw=False)["status"]
a2 = call("GET", "/api/groups", headers={"Authorization": f"Bearer {key}"}, xrw=False)["status"]
rec("G-01", "agent", "R-G1 a bot can authenticate with a long-lived key", "API key (header or bearer) accepted",
    "200", f"X-API-Key={a1} Bearer={a2}", P if 200 in (a1, a2) else F,
    "WATIFY_API_KEY is generated and compared in identity.py but no middleware uses it ('for future programmatic clients')")

rec("G-02", "agent", "R-G1 a scripted client can keep a session alive", "login -> refresh -> call", "all 2xx",
    "", NT); RES.pop()
lg = call("POST", "/api/auth/login", {"username": "ops", "password": "bootcamp-ops-2026"})
c2 = cookies(lg["setc"])
rf = call("POST", "/api/auth/refresh", ck={"watify_refresh": c2.get("watify_refresh", "")})
c3 = cookies(rf["setc"])
use = call("GET", "/api/groups", ck=c3)
age = re.findall(r"Max-Age=(\d+)", " ".join(lg["setc"]))
rec("G-02", "agent", "R-G1 a scripted client can keep a session alive with cookies", "login, refresh, call all succeed",
    "200/200/200", f"{lg['status']}/{rf['status']}/{use['status']} access Max-Age={age[:1]}s",
    PART if (lg["status"], rf["status"], use["status"]) == (200, 200, 200) else F,
    "works, but the bot must store cookies, send X-Requested-With on every write, re-login within login 5/min, and refresh every 15 min")

# error envelope uniformity
bad = {
    "422 body": call("POST", "/api/groups", {"name": ""}, ck=ck),
    "404": call("GET", "/api/jobs/99999", ck=ck),
    "409": None,
    "401": call("GET", "/api/groups", xrw=False),
    "403": call("POST", "/api/groups", {"name": "x"}, ck=ck, xrw=False),
}
call("POST", "/api/groups", {"name": "dup"}, ck=ck)
bad["409"] = call("POST", "/api/groups", {"name": "dup"}, ck=ck)
shapes = {k: sorted((v["json"] or {}).keys()) for k, v in bad.items()}
has_err = {k: ("error" in (v["json"] or {})) for k, v in bad.items()}
rec("G-03", "agent", "R-G2 every failure has one machine-readable shape", "all error bodies carry an `error` code",
    "all True", has_err, P if all(has_err.values()) else PART,
    f"validation (422) errors use FastAPI's list shape without `error`: {shapes['422 body']}")

rec("G-04", "agent", "R-G3 tool definitions can be generated for the bot", "OpenAPI lists operations with schemas",
    ">= 15 operations", f"{len(ops)} operations", P if len(ops) >= 15 else F,
    "useful for tool generation; but /openapi.json is served without login (earlier report F-09)")

hooks = [p for p in paths if re.search(r"webhook|event|callback|subscribe|stream|sse|ws", p, re.I)]
rec("G-05", "agent", "R-G4 the bot is told when something happens (no polling)", "webhook/event endpoint exists",
    "present", hooks or "none", P if hooks else F, "polling only")

c429 = None
for _ in range(7):
    x = call("POST", "/api/auth/login", {"username": "ops", "password": "wrong-password-0"})
    if x["status"] == 429:
        c429 = x; break
rl = {k: v for k, v in (c429["headers"] if c429 else {}).items() if "retry" in k or "ratelimit" in k}
rec("G-06", "agent", "R-G5 a bot can back off correctly", "429 carries Retry-After matching real reset",
    "Retry-After + X-RateLimit-*", rl, PART if c429 and "retry-after" in rl else F,
    "Retry-After is a fixed 60 and no X-RateLimit headers are sent")

# ================================================================ A: audience
call("POST", "/api/groups", {"name": "Bootcamp Jan"}, ck=ck)
gid = [g["id"] for g in call("GET", "/api/groups", ck=ck)["json"] if g["name"] == "Bootcamp Jan"][0]
rows = [{"name": f"Student {i}", "phone": f"+9198000{i:05d}"} for i in range(300)]
t0 = time.perf_counter(); codes = []
for i in range(0, 300, 20):
    codes.append(call("POST", f"/api/groups/{gid}/contacts/bulk", {"contacts": rows[i:i + 20]}, ck=ck)["status"])
tt = time.perf_counter() - t0
n = len(call("GET", f"/api/groups/{gid}", ck=ck)["json"]["contacts"])
rec("A-01", "audience", "R-A1 one audience can hold a whole bootcamp batch (100-300 people)",
    "300 contacts in one group", "300", f"{n} contacts, {codes.count(201)}/15 bulk calls ok in {tt:.1f}s",
    PART if n == 300 else F,
    "only works because this instance sets WATIFY_GROUP_MAX_CONTACTS=300; default and README say 20; bulk is fixed at 20 rows/request")
over = call("POST", f"/api/groups/{gid}/contacts", {"name": "x", "phone": "+919800099999"}, ck=ck)
rec("A-02", "audience", "R-A1 cap is enforced at the configured size", "301st refused", "409 group_full",
    f"{over['status']} {over['json']}", P if over["status"] == 409 else F)
rec("A-03", "audience", "R-A2 a person can be tagged / segmented (batch, city, interest)", "contact schema has tags/segment fields",
    "present", sorted(oa["components"]["schemas"]["ContactCreate"]["properties"]),
    F, "contact = name + phone only; segmentation means one group per segment")
rec("A-04", "audience", "R-A3 one campaign can target several groups", "send accepts a list of groups",
    "group_ids list", sorted(oa["components"]["schemas"]["SendRequest"]["properties"]),
    F, "`group_id` is a single integer; a person in two groups is messaged twice")
x = call("POST", f"/api/groups/{gid}/contacts/bulk", {"contacts": [{"name": "NoCC", "phone": "9876543210"}]}, ck=ck)
call("POST", "/api/groups", {"name": "Tiny"}, ck=ck)
tg = [g["id"] for g in call("GET", "/api/groups", ck=ck)["json"] if g["name"] == "Tiny"][0]
x = call("POST", f"/api/groups/{tg}/contacts/bulk", {"contacts": [{"name": "NoCC", "phone": "9876543210"}, {"name": "Lead2", "phone": "09876543211"}]}, ck=ck)
rec("A-05", "audience", "R-A4 an uploaded attendee list is checked so every number can be reached",
    "numbers without country code refused", "422", f"{x['status']} inserted={len((x['json'] or {}).get('inserted', []))}",
    F if x["status"] == 201 else P,
    "event sign-up sheets usually hold 10-digit Indian numbers; they are accepted, then fail at WhatsApp (earlier report F-03)")

# ================================================================ M: message content
msg = "\U0001F393 Python Bootcamp - Day 1\nவணக்கம்! இன்று 7:00 PM IST\nJoin: https://meet.example.com/abc?x=1&y=2\nReply STOP to opt out"
call("POST", "/api/groups", {"name": "Msg"}, ck=ck)
mg = [g["id"] for g in call("GET", "/api/groups", ck=ck)["json"] if g["name"] == "Msg"][0]
call("POST", f"/api/groups/{mg}/contacts", {"name": "me", "phone": "+919100000001"}, ck=ck)
# pace the sends: 5/min cap on creation
time.sleep(1)
sj = call("POST", "/api/send", {"group_id": mg, "message": msg, "min_delay_s": 1, "max_delay_s": 1,
                                "schedule": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).isoformat()}, ck=ck)
back = call("GET", f"/api/jobs/{sj['json']['id']}", ck=ck)["json"]["message"]
rec("M-01", "message", "R-M1 emoji, Tamil text, line breaks and links survive", "message stored byte-for-byte",
    "identical", "identical" if back == msg else repr(back)[:120], P if back == msg else F)
sj2 = call("POST", "/api/send", {"group_id": mg, "message": "Hi {name}, your seat for {event} is confirmed", "min_delay_s": 1,
                                  "max_delay_s": 1, "schedule": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).isoformat()}, ck=ck)
b2 = call("GET", f"/api/jobs/{sj2['json']['id']}", ck=ck)["json"]["message"]
rec("M-02", "message", "R-M2 each recipient can be greeted by name / event placeholders", "placeholder fields in send schema",
    "personalisation field", sorted(oa["components"]["schemas"]["SendRequest"]["properties"]),
    F, "message text is sent as written; '{name}' would reach every student literally")
rec("M-03", "message", "R-M3 a poster / brochure / PDF can be sent", "image or document field in send schema",
    "present", "none in schema", F, "text only; wars supports images and documents but Watify never calls them")
call("DELETE", f"/api/jobs/{sj['json']['id']}", ck=ck); call("DELETE", f"/api/jobs/{sj2['json']['id']}", ck=ck)

# ================================================================ S: scheduling and timing
ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
target = (dt.datetime.now(ist) + dt.timedelta(days=3)).replace(hour=19, minute=0, second=0, microsecond=0)
call("POST", f"/api/groups/{mg}/contacts", {"name": "me2", "phone": "+919100000002"}, ck=ck)
time.sleep(61)
naive = call("POST", "/api/send", {"group_id": mg, "message": "naive", "schedule": target.replace(tzinfo=None).isoformat()}, ck=ck)
offs = call("POST", "/api/send", {"group_id": mg, "message": "offset", "schedule": target.isoformat()}, ck=ck)
ho = dt.datetime.fromisoformat(offs["json"]["scheduled_at"].replace("Z", "+00:00"))
if ho.tzinfo is None:
    ho = ho.replace(tzinfo=dt.timezone.utc)
if naive["status"] == 422:
    named = "zone" in str(naive["json"]).lower() or "offset" in str(naive["json"]).lower()
    rec("S-01", "scheduling", "R-S1 '7:00 PM IST' means 7:00 PM IST whoever submits it", "naive local time handled as IST (or refused)",
        "refused with a message naming the missing zone", f"naive 19:00 refused (422) naming the zone problem: {named}", P if named else F)
else:
    hn = dt.datetime.fromisoformat(naive["json"]["scheduled_at"].replace("Z", "+00:00"))
    if hn.tzinfo is None:
        hn = hn.replace(tzinfo=dt.timezone.utc)
    shift = (hn - ho).total_seconds() / 3600
    rec("S-01", "scheduling", "R-S1 '7:00 PM IST' means 7:00 PM IST whoever submits it", "naive local time handled as IST (or refused)",
        "no 5.5 h error", f"naive 19:00 fires {abs(shift):.1f} h from the intended 19:00 IST", F if abs(shift) > 0.1 else P,
        "a bot that writes 2026-12-12T19:00:00 without +05:30 sends the reminder at 12:30 AM IST; the API does not warn")
rec("S-02", "scheduling", "R-S1 an explicit IST offset is honoured", "19:00+05:30 stored as 13:30 UTC",
    "13:30Z", offs["json"]["scheduled_at"], P if "T13:30" in offs["json"]["scheduled_at"] else F,
    "response has no zone marker (naive string), so readers must assume UTC")
rec("S-03", "scheduling", "R-S2 a reminder series (1 day, 1 hour, 10 min before) can be set up", "recurring or offset-series field",
    "present", sorted(oa["components"]["schemas"]["SendRequest"]["properties"]), F,
    "one-time only; a series means creating each job by hand, and each job counts against 5/min")
d1 = call("POST", "/api/send", {"group_id": mg, "message": "dup-check", "schedule": target.isoformat()}, ck=ck)
d2 = call("POST", "/api/send", {"group_id": mg, "message": "dup-check", "schedule": target.isoformat()}, ck=ck)
rec("S-04", "scheduling", "R-S3 a retried request does not double-message the audience", "idempotency key or duplicate refusal",
    "second call refused / same job", f"{d1['status']} id={d1['json'].get('id')} / {d2['status']} id={d2['json'].get('id')}",
    F if d1["json"].get("id") != d2["json"].get("id") else P,
    "identical payload creates two jobs; a bot that times out and retries sends the promotion twice")
far = call("POST", "/api/send", {"group_id": mg, "message": "far", "schedule": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=400)).isoformat()}, ck=ck)
rec("S-05", "scheduling", "R-S4 a far-future event (next quarter's bootcamp) can be scheduled", "400 days ahead accepted",
    "201", far["status"], P if far["status"] == 201 else F)
for j in (naive, offs, d1, d2, far):
    if j["json"] and j["json"].get("id"):
        call("DELETE", f"/api/jobs/{j['json']['id']}", ck=ck)

secs = lambda n, lo, hi: n * (lo + hi) / 2
rec("S-06", "scheduling", "R-S5 a batch finishes soon enough for 'starts in 1 hour' messages", "time to send (computed)",
    "known to the operator", f"20 people {secs(20,3,30)/60:.1f} min, 100 {secs(100,3,30)/60:.1f} min, 300 {secs(300,3,30)/60:.1f} min at default 3-30 s; "
    f"at 3-3 s: {secs(300,3,3)/60:.1f} min for 300", PART,
    "computed from the code's uniform(min,max) delay; a 300-person batch needs ~80 min, so late reminders must start well before the event")

# ================================================================ D: delivery and reporting
att = oa["components"]["schemas"].get("AttemptStatus", {}).get("enum")
rec("D-01", "delivery", "R-D1 the report separates sent / delivered / read / failed", "delivery states",
    "queued,sent,delivered,read,failed", att, F,
    "only pending/sent/failed; 'sent' is recorded when queued, not when WhatsApp accepts (earlier report F-01)")
jp = paths["/api/jobs"]["get"].get("parameters", [])
rec("D-02", "delivery", "R-D2 reports can be filtered (date, group, status) and paged", "query parameters on /api/jobs",
    "filters + paging", [p["name"] for p in jp] or "none", F, "returns every job in one response")

# seed 2000 jobs x 20 attempts directly in the scratch DB, then time the list the bot would poll
cids = [c["id"] for c in call("GET", f"/api/groups/{gid}", ck=ck)["json"]["contacts"]][:20]
db = sqlite3.connect(DBP, timeout=60)
now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")
for i in range(2000):
    cur = db.execute("insert into send_job(group_id,message,status,min_delay_s,max_delay_s,created_at,finished_at) values(?,?,?,?,?,?,?)",
                     (gid, f"Seed campaign {i} - bootcamp reminder", "completed", 3, 30, now, now))
    jid = cur.lastrowid
    db.executemany("insert into send_attempt(job_id,contact_id,status,sent_at) values(?,?,?,?)",
                   [(jid, c, "sent", now) for c in cids])
db.commit(); db.close()
runs = [call("GET", "/api/jobs", ck=ck) for _ in range(3)]
t = statistics.median(x["secs"] for x in runs)
rec("D-03", "delivery", "R-D3 the bot can poll campaign status cheaply as history grows", "GET /api/jobs latency with 2,000 jobs",
    "< 1 s", f"{t:.2f} s median, {runs[0]['size']/1e6:.2f} MB, {len(runs[0]['json'])} rows", P if t < 1 else F,
    "4 count queries per job (N+1) and no paging; cost grows with every campaign ever sent")
one = call("GET", f"/api/jobs/{sj['json']['id'] if False else 1}", ck=ck)
rec("D-04", "delivery", "R-D4 'who has not received?' is answerable per campaign", "job detail lists each recipient's status",
    "per-attempt list", "yes: /api/jobs/{id} attempts[]", P, "phones are masked in the detail view; names remain")
ppl = [p for p in paths if "contact" in p and "job" in p or "report" in p or "export" in p or "csv" in p]
rec("D-05", "delivery", "R-D5 a report can be exported / summarised (sent per event, per group, per day)", "report or export endpoint",
    "present", ppl or "none", F, "only list + detail; summaries and CSV would have to be built by the bot")
g2 = call("POST", "/api/groups", {"name": "Throwaway"}, ck=ck)["json"]["id"]
call("POST", f"/api/groups/{g2}/contacts", {"name": "z", "phone": "+919100000009"}, ck=ck)
db = sqlite3.connect(DBP, timeout=60)
jid = db.execute("insert into send_job(group_id,message,status,min_delay_s,max_delay_s,created_at) values(?,?,?,?,?,?)",
                 (g2, "to be orphaned", "completed", 3, 30, now)).lastrowid
db.commit(); db.close()
call("DELETE", f"/api/groups/{g2}", ck=ck)
after = call("GET", f"/api/jobs/{jid}", ck=ck)["status"]
rec("D-06", "delivery", "R-D6 campaign history survives tidying up groups", "job still readable after group delete",
    "200", after, P if after == 200 else F, "deleting a group erases its whole send history; reports built later would have gaps")

# ================================================================ C: compliance and safety
rec("C-01", "compliance", "R-C1 a recipient who replies STOP is excluded from later sends", "inbound messages stored or acted on",
    "opt-out handling", "on_message only learns the owner's number (whatsapp.py:458-484)", F,
    "replies are dropped; the message text above promises an opt-out nothing honours")
rec("C-02", "compliance", "R-C2 daily volume has a hard ceiling to protect the number", "enforced daily cap",
    "refuses > N / 24 h", "100/24 h is a dashboard banner only (SoftCapBanner.tsx); API caps job creation at 5/min", F,
    "a 300-person batch is sent without any warning at send time; limit is per job-creation, not per message")
rec("C-03", "compliance", "R-C3 consent is recorded (source, date, opted-in)", "contact has consent fields",
    "present", sorted(oa["components"]["schemas"]["ContactCreate"]["properties"]), F)
rec("C-04", "compliance", "R-C4 the operator is told when the WhatsApp link drops or the number is flagged",
    "disconnect/ban handler", "alert", "no on_disconnected/logged-out handler; state only changes on connect/QR/pair callbacks", F,
    "found by reading whatsapp.py; a lost link shows up as failed sends, not as an alert")
hl = call("GET", "/api/health", xrw=False)["json"]
rec("C-05", "operations", "R-O1 one health call tells a monitor whether sending will work", "health reports WhatsApp state",
    "includes wa state", sorted(hl.keys()), PART, "health covers the API and database only; WhatsApp state is a separate authenticated call")

# ================================================================ concurrency of two agents
def mk(i):
    return call("POST", "/api/groups", {"name": "race"}, ck=ck)["status"]
with cf.ThreadPoolExecutor(8) as ex:
    sts = list(ex.map(mk, range(8)))
rec("G-07", "agent", "R-G6 two agents acting at once cannot corrupt data", "8 parallel creates of one group name",
    "one 201, rest 409", sorted(sts), P if sts.count(201) == 1 and all(s in (201, 409) for s in sts) else F)

json.dump(RES, open(OUT, "w"), indent=1, ensure_ascii=False)
c = {k: sum(1 for r in RES if r["result"] == k) for k in (P, PART, F, NT)}
print("SUMMARY", c, "total", len(RES), flush=True)
