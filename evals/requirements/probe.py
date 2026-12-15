"""Black-box eval probe for Watify (isolated instance only). Read-only w.r.t. the repo."""
import base64, http.client, json, sys, time, datetime as dt
import jwt  # PyJWT from Watify's venv

HOST, PORT = "127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 18765
OUT = sys.argv[2] if len(sys.argv) > 2 else "probe_results.json"
RES = []


def call(method, path, body=None, cookies=None, headers=None, raw=None, xrw=True, origin=None):
    h = {}
    if xrw:
        h["X-Requested-With"] = "XMLHttpRequest"
    if origin:
        h["Origin"] = origin
    if cookies:
        h["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    if headers:
        h.update(headers)
    data = None
    if raw is not None:
        data = raw if isinstance(raw, bytes) else raw.encode()
    elif body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    c = http.client.HTTPConnection(HOST, PORT, timeout=30)
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    txt = r.read().decode("utf-8", "replace")
    try:
        js = json.loads(txt)
    except Exception:
        js = None
    sc = r.getheaders()
    setc = [v for k, v in sc if k.lower() == "set-cookie"]
    hd = {k.lower(): v for k, v in sc}
    c.close()
    return r.status, js, txt, hd, setc


def cookies_from(setc):
    d = {}
    for s in setc:
        k, _, rest = s.partition("=")
        d[k] = rest.split(";", 1)[0]
    return d


def rec(id_, area, desc, expected, actual, ok, note=""):
    RES.append(dict(id=id_, area=area, desc=desc, expected=expected, actual=str(actual)[:300],
                    result=("PASS" if ok else "FAIL"), note=note))
    print(f"{'PASS' if ok else 'FAIL'} {id_} {desc} | exp={expected} act={str(actual)[:160]} {note}")


def wait_send_window():
    time.sleep(62)


# ---------------------------------------------------------------- health / auth
s, js, _, hd, _ = call("GET", "/api/health")
rec("H-01", "health", "health ok & registered false pre-signup", "200 ok:true registered:false",
    f"{s} {js}", s == 200 and js and js.get("ok") and js.get("registered") is False)

s, js, *_ = call("GET", "/api/groups", xrw=False)
rec("A-01", "auth", "unauthenticated GET /api/groups", "401 auth_required", f"{s} {js}", s == 401)

s, js, *_ = call("POST", "/api/auth/register", {"username": "owner", "password": "elevenchars"})
rec("A-02", "auth", "register with 11-char password", "422 (min 12)", f"{s} {js}", s == 422)
s, js, *_ = call("POST", "/api/auth/register", {"username": "owner", "password": "twelve-chars"})
rec("A-03", "auth", "register with exactly 12-char password", "201", f"{s}", s == 201)
PASSW = "twelve-chars"
s, js, _, hd, setc = call("POST", "/api/auth/login", {"username": "owner", "password": PASSW})
ck = cookies_from(setc)
rec("A-04", "auth", "admin account created/established, session cookies issued", "2xx + 2 cookies",
    f"{s} cookies={list(ck)}", s in (200, 201) and len(ck) >= 2)
flags = " || ".join(setc)
rec("A-05", "auth", "cookies are HttpOnly + SameSite=Lax", "HttpOnly; SameSite=lax",
    __import__("re").sub(r"=ey[\w\-\.]+", "=<tok>", flags)[:300],
    all(("httponly" in x.lower() and "samesite=lax" in x.lower()) for x in setc))
rec("A-06", "auth", "cookie Secure flag over plain http (expected absent on http, set only on https)",
    "no Secure on http", "Secure" in flags, "secure" not in flags.lower(),
    "TLS is terminated by nginx in prod; backend infers scheme from request.url.scheme and uvicorn has no --proxy-headers in install.sh")

s, js, *_ = call("POST", "/api/auth/register", {"username": "second", "password": "AnotherLongPass-12"})
rec("A-07", "auth", "second register is refused", "409 registration_closed", f"{s} {js}", s == 409)

s, js, *_ = call("GET", "/api/auth/login")
rec("A-08", "auth", "GET /api/auth/login (the browser form-fallback case)", "405", f"{s}", s == 405)

s, js, *_ = call("GET", "/api/auth/me", cookies=ck)
rec("A-09", "auth", "/api/auth/me with valid cookie", "200 username", f"{s} {js}", s == 200)

# JWT forgery
tok = ck["watify_session"]
payload = jwt.decode(tok, options={"verify_signature": False})
rec("A-10", "auth", "JWT payload carries no secret-like fields", "only sub/exp/typ-style claims",
    list(payload.keys()), not any(k in payload for k in ("password", "hash", "secret")))
none_tok = (base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode() + "." +
            base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=").decode() + ".")
s, *_ = call("GET", "/api/groups", cookies={"watify_session": none_tok})
rec("A-11", "auth", "JWT alg=none forgery rejected", "401", s, s == 401)
bad = jwt.encode(payload, "x" * 64, algorithm="HS256")
s, *_ = call("GET", "/api/groups", cookies={"watify_session": bad})
rec("A-12", "auth", "JWT signed with wrong key rejected", "401", s, s == 401)
exp = dict(payload); exp["exp"] = int(time.time()) - 10
try:
    # can't sign correctly without the secret; use wrong key just to test expiry path shape
    s, *_ = call("GET", "/api/groups", cookies={"watify_session": jwt.encode(exp, "x" * 64, algorithm="HS256")})
    rec("A-13", "auth", "expired + wrong-key token rejected", "401", s, s == 401)
except Exception as e:
    rec("A-13", "auth", "expired token", "401", e, False)
s, *_ = call("GET", "/api/groups", cookies={"watify_session": "garbage"})
rec("A-14", "auth", "garbage cookie rejected", "401", s, s == 401)

# user enumeration
s1, j1, *_ = call("POST", "/api/auth/login", {"username": "owner", "password": "wrong-password-1"})
s2, j2, *_ = call("POST", "/api/auth/login", {"username": "nosuchuser", "password": "wrong-password-1"})
rec("A-15", "auth", "login error identical for bad password vs unknown user", "same status+body",
    f"{s1} {j1} / {s2} {j2}", s1 == s2 and j1 == j2)

# ---------------------------------------------------------------- CSRF
s, js, *_ = call("POST", "/api/groups", {"name": "csrf"}, cookies=ck, xrw=False)
rec("C-01", "csrf", "state-changing POST without X-Requested-With/Origin", "403 csrf_required", f"{s} {js}", s == 403)
s, js, *_ = call("POST", "/api/groups", {"name": "csrf"}, cookies=ck, xrw=False, origin="http://evil.example")
rec("C-02", "csrf", "POST with foreign Origin", "403", s, s == 403)
s, js, *_ = call("POST", "/api/groups", {"name": "csrf"}, cookies=ck, xrw=False, origin="http://localhost:3000")
rec("C-03", "csrf", "POST with allowed Origin", "201", s, s == 201)
cs_id = js and js.get("id")
s, *_ = call("DELETE", f"/api/groups/{cs_id}", cookies=ck)
rec("C-04", "csrf", "cleanup delete group", "204", s, s == 204)
s, js, _, hd, _ = call("POST", "/api/auth/login", {"username": "owner", "password": "wrong-password-1"}, xrw=False)
rec("C-05", "csrf", "login endpoint exempt from CSRF header (by design)", "401 not 403", s, s == 401,
    "login-CSRF possible by design; low impact for single-user")

# CORS
s, _, _, hd, _ = call("OPTIONS", "/api/groups", xrw=False, origin="http://evil.example",
                      headers={"Access-Control-Request-Method": "POST"})
rec("C-06", "cors", "preflight from foreign origin gets no allow-origin", "no ACAO", hd.get("access-control-allow-origin"),
    hd.get("access-control-allow-origin") in (None, ""))
s, _, _, hd, _ = call("OPTIONS", "/api/groups", xrw=False, origin="http://localhost:3000",
                      headers={"Access-Control-Request-Method": "POST"})
rec("C-07", "cors", "preflight from allowed origin", "ACAO localhost:3000 + credentials",
    f"{hd.get('access-control-allow-origin')} cred={hd.get('access-control-allow-credentials')}",
    hd.get("access-control-allow-origin") == "http://localhost:3000")

# ---------------------------------------------------------------- exposure
for p in ("/openapi.json", "/docs", "/redoc"):
    s, *_ = call("GET", p, xrw=False)
    rec("S-" + p.strip("/")[:3].upper(), "exposure", f"unauthenticated GET {p}", "401/404 (not public)", s, s in (401, 404),
        "non-/api paths bypass AuthMiddleware" if s == 200 else "")
s, js, txt, hd, _ = call("GET", "/api/health", xrw=False)
sec = {k: hd.get(k) for k in ("x-content-type-options", "x-frame-options", "strict-transport-security", "content-security-policy")}
rec("S-HDR", "exposure", "security headers on backend response", "present (or delegated to nginx)", sec,
    all(sec.values()), "install.sh sets these in nginx; direct/dev access has none")
s, js, *_ = call("GET", "/api/nope", cookies=ck)
rec("S-404", "exposure", "unknown route returns flat error envelope", "404 {error}", f"{s} {js}", s == 404 and js and "error" in js)
s, js, *_ = call("POST", "/api/groups", cookies=ck, raw="{not json")
rec("S-JSON", "exposure", "malformed JSON body handled", "422 (no 500)", f"{s}", s == 422)
big = json.dumps({"name": "x" * 5_000_000})
s, js, *_ = call("POST", "/api/groups", cookies=ck, raw=big, headers={"Content-Type": "application/json"})
rec("S-BIG", "exposure", "5 MB request body", "rejected 413/422 (no 500)", s, s in (413, 422))

# ---------------------------------------------------------------- groups & contacts
def mk_group(name):
    s, js, *_ = call("POST", "/api/groups", {"name": name}, cookies=ck)
    return s, js

s, g = mk_group("Alpha"); GA = g["id"]
rec("G-01", "groups", "create group", "201", s, s == 201)
s, js = mk_group("Alpha")
rec("G-02", "groups", "duplicate name", "409 group_name_taken", f"{s} {js}", s == 409)
s, js = mk_group("alpha")
rec("G-03", "groups", "case-different duplicate name", "409 (case-insensitive) or 201", f"{s}", s in (201, 409),
    "records current behaviour" + (" (case-sensitive: both exist)" if s == 201 else ""))
s, js = mk_group("   ")
rec("G-04", "groups", "whitespace-only name", "422", f"{s} {js}", s == 422)
s, js = mk_group("n" * 81)
rec("G-05", "groups", "81-char name", "422", s, s == 422)
s, js = mk_group("<script>alert(1)</script>")
rec("G-06", "groups", "HTML in group name stored verbatim as data (React escapes on render)", "201 stored", f"{s} {js and js.get('name')}", s == 201)

def add(gid, name, phone):
    return call("POST", f"/api/groups/{gid}/contacts", {"name": name, "phone": phone}, cookies=ck)

cases = [
    ("P-01", "+91 98765 43210", 201, "919876543210"),
    ("P-02", "98765-43210", 422, None),   # 10 digits, no country code (was accepted before the phone fix)
    ("P-03", "9876543210", None, None),   # 10 digits, no country code
    ("P-04", "12345", 422, None),
    ("P-05", "abc", 422, None),
    ("P-06", "+++", 422, None),
    ("P-07", "1234567890123456", 422, None),
    ("P-08", "09876543210", None, None),   # leading zero trunk prefix
    ("P-09", "９８７６５４３２１０", None, None),  # fullwidth digits
    ("P-10", "٩٨٧٦٥٤٣٢١٠", None, None),  # arabic-indic
    ("P-11", "123456", None, None),        # 6 digits accepted by MIN_DIGITS
]
for cid, ph, exp_status, exp_val in cases:
    s, js, *_ = add(GA, "t", ph)
    stored = js.get("phone_e164") if js and s == 201 else (js or "")
    if cid in ("P-03",):
        rec(cid, "contacts", "10-digit local number with NO country code", "422 (WhatsApp needs CC)",
            f"{s} stored={stored}", s == 422, "ROOT CAUSE of live 400 bad-request" if s == 201 else "")
    elif cid == "P-08":
        rec(cid, "contacts", "leading-zero national number", "422 (E.164 has no leading 0)", f"{s} stored={stored}", s == 422)
    elif cid in ("P-09", "P-10"):
        ascii_ok = isinstance(stored, str) and stored.isascii()
        rec(cid, "contacts", "non-ASCII digits in phone", "422 or stored ASCII-only", f"{s} stored={stored!r}",
            s == 422 or ascii_ok)
    elif cid == "P-11":
        rec(cid, "contacts", "6-digit number (MIN_DIGITS)", "422 (no real E.164 number is 6 digits incl. CC)", f"{s}", s == 422)
    elif exp_val:
        rec(cid, "contacts", f"phone {ph!r}", f"{exp_status} {exp_val}", f"{s} {stored}", s == exp_status and stored == exp_val)
    else:
        rec(cid, "contacts", f"phone {ph!r}", exp_status, s, s == exp_status)

# duplicate phone in same group via single add
GD = mk_group("DupGroup")[1]["id"]
add(GD, "a", "+919000000001"); s, js, *_ = add(GD, "b", "+919000000001")
rec("G-07", "contacts", "same phone twice in one group (single add)", "409/skip (bulk skips dups)", f"{s}", s in (409, 200),
    "single-add allows duplicates -> the contact is messaged twice per job" if s == 201 else "")
GS = mk_group("SamePhoneOtherGroup")[1]["id"]
s, *_ = add(GS, "a", "+919000000001")
rec("G-08", "contacts", "same phone in a different group", "201 allowed", s, s == 201)

# cap
GC = mk_group("CapGroup")[1]["id"]
codes = [add(GC, f"c{i}", f"+9190000{i:05d}")[0] for i in range(20)]
s21, j21, *_ = add(GC, "c21", "+919099999999")
rec("G-09", "caps", "20 contacts accepted, 21st refused", "20x201 then 409 group_full max=20",
    f"{codes.count(201)}x201 then {s21} {j21}", codes.count(201) == 20 and s21 == 409)

# bulk
GB = mk_group("BulkGroup")[1]["id"]
rows21 = [{"name": f"b{i}", "phone": f"+9180000{i:05d}"} for i in range(21)]
s, js, *_ = call("POST", f"/api/groups/{GB}/contacts/bulk", {"contacts": rows21}, cookies=ck)
rec("G-10", "bulk", "bulk 21 rows", "422", s, s == 422)
rows = [{"name": "ok1", "phone": "+918000000001"}, {"name": "bad", "phone": "abc"}, {"name": "ok2", "phone": "+918000000002"}]
s, js, *_ = call("POST", f"/api/groups/{GB}/contacts/bulk", {"contacts": rows}, cookies=ck)
s2, d, *_ = call("GET", f"/api/groups/{GB}", cookies=ck)
rec("G-11", "bulk", "bulk with one invalid row is all-or-nothing", "422 and 0 inserted",
    f"{s} contacts_after={len(d['contacts'])}", s == 422 and len(d["contacts"]) == 0)
rows = [{"name": "ok1", "phone": "+918000000001"}, {"name": "ok2", "phone": "+918000000002"}]
s, js, *_ = call("POST", f"/api/groups/{GB}/contacts/bulk", {"contacts": rows}, cookies=ck)
s2, js2, *_ = call("POST", f"/api/groups/{GB}/contacts/bulk", {"contacts": rows}, cookies=ck)
rec("G-12", "bulk", "bulk valid, then same rows again are skipped", "201 inserted=2; repeat skipped=2",
    f"{s} ins={len(js['inserted'])} / {s2} ins={len(js2['inserted'])} skip={len(js2['skipped'])}",
    s == 201 and len(js["inserted"]) == 2 and len(js2["inserted"]) == 0 and len(js2["skipped"]) == 2)
rows_dup = [{"name": "d1", "phone": "+918111111111"}, {"name": "d2", "phone": "+91 81111 11111"}]
s, js, *_ = call("POST", f"/api/groups/{GB}/contacts/bulk", {"contacts": rows_dup}, cookies=ck)
rec("G-13", "bulk", "duplicate numbers inside one bulk upload (differently formatted)", "1 inserted, 1 skipped",
    f"{s} ins={len(js['inserted']) if js else None}", s == 201 and js and len(js["inserted"]) == 1)

# deletes
s, d, *_ = call("GET", f"/api/groups/{GA}", cookies=ck)
cid = d["contacts"][0]["id"]
s, *_ = call("DELETE", f"/api/groups/{GA}/contacts/{cid}", cookies=ck)
rec("G-14", "groups", "delete contact", "204", s, s == 204)
s, *_ = call("DELETE", f"/api/groups/{GA}/contacts/{cid}", cookies=ck)
rec("G-15", "groups", "delete same contact again", "404", s, s == 404)

# ---------------------------------------------------------------- jobs
JG = mk_group("JobsGroup")[1]["id"]
for i in range(2):
    add(JG, f"j{i}", f"+9170000000{i}1")
def send(body):
    return call("POST", "/api/send", body, cookies=ck)

# validation (these do not consume the send rate limit when rejected by pydantic)
s, *_ = send({"group_id": JG, "message": ""});                       rec("J-01", "jobs", "empty message", "422", s, s == 422)
s, *_ = send({"group_id": JG, "message": "x" * 4097});               rec("J-02", "jobs", "4097-char message", "422", s, s == 422)
s, *_ = send({"group_id": JG, "message": "m", "min_delay_s": 10, "max_delay_s": 5}); rec("J-03", "jobs", "min>max delay", "422", s, s == 422)
s, *_ = send({"group_id": JG, "message": "m", "min_delay_s": 0});    rec("J-04", "jobs", "min delay 0", "422", s, s == 422)
s, *_ = send({"group_id": 0, "message": "m"});                       rec("J-05", "jobs", "group_id 0", "422", s, s == 422)
s, *_ = send({"group_id": JG, "message": "m", "schedule": "garbage"}); rec("J-06", "jobs", "bad schedule string", "422", s, s == 422)
past = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)).isoformat()
s, js, *_ = send({"group_id": JG, "message": "m", "schedule": past}); rec("J-07", "jobs", "schedule in the past", "422 schedule_in_past", f"{s} {js}", s == 422)
s, js, *_ = send({"group_id": 99999, "message": "m"});               rec("J-08", "jobs", "unknown group", "404", f"{s} {js}", s == 404)
GE = mk_group("EmptyGroup")[1]["id"]
s, js, *_ = send({"group_id": GE, "message": "m"});                  rec("J-09", "jobs", "empty group", "422 group_has_no_contacts", f"{s} {js}", s == 422)
wait_send_window()

# a schedule without a zone is refused; an explicit offset is honoured
fut = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=30))
naive = fut.replace(tzinfo=None).isoformat()
s, js, *_ = send({"group_id": JG, "message": "later", "schedule": naive})
rec("J-10", "jobs", "naive ISO schedule is refused with a message about the zone", "422 schedule_needs_timezone",
    f"{s} {js}", s == 422 and isinstance(js, dict) and js.get("error") == "schedule_needs_timezone",
    "was: interpreted as UTC (a user typing IST without an offset fired 5.5h late)")
s, js, *_ = send({"group_id": JG, "message": "later", "schedule": fut.isoformat()})
sched_id = js and js.get("id")
s, *_ = call("DELETE", f"/api/jobs/{sched_id}", cookies=ck)
rec("J-11", "jobs", "cancel scheduled job", "204", s, s == 204)
s, js, *_ = call("DELETE", f"/api/jobs/{sched_id}", cookies=ck)
rec("J-12", "jobs", "cancel same job again", "409 job_already_terminal", f"{s} {js}", s == 409)
s, js, *_ = call("DELETE", "/api/jobs/99999", cookies=ck)
rec("J-13", "jobs", "cancel unknown job", "404", s, s == 404)

# send with WhatsApp NOT connected: failure must be reported, not "sent"
s, js, *_ = send({"group_id": JG, "message": "no-wa", "min_delay_s": 1, "max_delay_s": 1})
jid_nowa = js["id"]
# A job now waits up to 30 s for WhatsApp to come back before failing it.
for _ in range(45):
    time.sleep(2)
    s, d, *_ = call("GET", f"/api/jobs/{jid_nowa}", cookies=ck)
    if d.get("status") not in ("running", "pending", "scheduled"):
        break
errs = [a["error"] for a in d["attempts"]]
rec("J-14", "jobs", "send while WhatsApp disconnected is reported failed", "job failed; attempts error wa_not_ready:disconnected",
    f"{d['status']} {errs}", d["status"] == "failed" and all(e and e.startswith("wa_not_ready") for e in errs))
rec("J-15", "jobs", "job detail redacts phone numbers", "contact_phone_redacted masked",
    d["attempts"][0]["contact_phone_redacted"], "X" in d["attempts"][0]["contact_phone_redacted"])

# concurrency on one group: README says one message at a time per group
s1, j1, *_ = send({"group_id": JG, "message": "A", "min_delay_s": 6, "max_delay_s": 6})
s2, j2, *_ = send({"group_id": JG, "message": "B", "min_delay_s": 6, "max_delay_s": 6})
seen_both = False
for _ in range(12):
    time.sleep(1)
    a = call("GET", f"/api/jobs/{j1['id']}", cookies=ck)[1]["status"]
    b = call("GET", f"/api/jobs/{j2['id']}", cookies=ck)[1]["status"]
    if a == "running" and b == "running":
        seen_both = True
        break
rec("J-16", "jobs", "two jobs for the same group are serialized", "never both running",
    f"both running simultaneously={seen_both}", not seen_both,
    "README: 'Only one message is sent at a time per group' - no per-group lock exists in sender.py" if seen_both else "")
wait_send_window()
# let A/B finish
time.sleep(10)

# cancel mid-flight
s, js, *_ = send({"group_id": JG, "message": "cancel-me", "min_delay_s": 5, "max_delay_s": 5})
jc = js["id"]; time.sleep(2)
s, *_ = call("DELETE", f"/api/jobs/{jc}", cookies=ck)
time.sleep(14)
d = call("GET", f"/api/jobs/{jc}", cookies=ck)[1]
st = [a["status"] for a in d["attempts"]]
rec("J-17", "jobs", "cancel a running job stops it and keeps status cancelled", "cancelled; remaining attempts not sent",
    f"{d['status']} {st}", d["status"] == "cancelled" and "sent" not in st)
rec("J-18", "jobs", "attempts left 'pending' forever after mid-flight cancel", "no dangling pending", st,
    "pending" not in st, "cosmetic: dangling pending attempts" if "pending" in st else "")

# delete group that has a scheduled job
GX = mk_group("DeleteMe")[1]["id"]; add(GX, "x", "+919123456789")
wait_send_window()
fut2 = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=40)).isoformat()
s, js, *_ = send({"group_id": GX, "message": "orphan", "schedule": fut2})
jx = js and js.get("id")
s, *_ = call("DELETE", f"/api/groups/{GX}", cookies=ck)
d = call("GET", f"/api/jobs/{jx}", cookies=ck)
rec("J-19", "jobs", "deleting a group that has a scheduled job", "blocked 409 or job cancelled", f"delete={s} job_after={d[0]} {d[1] and d[1].get('status')}",
    s == 409 or (d[1] and d[1].get("status") == "cancelled"), "orphan job stays 'scheduled' with no group" if s == 204 and d[1] and d[1].get("status") == "scheduled" else "")

# rate limits
codes = []
for i in range(7):
    codes.append(send({"group_id": JG, "message": f"rl{i}", "min_delay_s": 1, "max_delay_s": 1})[0])
rec("J-20", "ratelimit", "send endpoint hard cap 5/min", "201 x<=5 then 429", codes, 429 in codes and codes.count(201) <= 5)

# whatsapp endpoints (no connect call: avoids contacting WhatsApp)
s, js, *_ = call("GET", "/api/whatsapp/state", cookies=ck)
rec("W-01", "whatsapp", "state endpoint without a worker", "200 disconnected", f"{s} {js and js.get('state')}", s == 200)
s, js, *_ = call("POST", "/api/whatsapp/test/to", {"phone": "abc", "message": "x"}, cookies=ck)
rec("W-02", "whatsapp", "test/to invalid phone", "422", f"{s} {js}", s == 422)
s, js, *_ = call("POST", "/api/whatsapp/test/to", {"phone": "9876543210", "message": "x"}, cookies=ck)
rec("W-03", "whatsapp", "test/to 10-digit no country code while disconnected", "422 (CC missing) or 409 (not ready)", f"{s} {js}", s in (409, 422, 503))

# ---------------------------------------------------------------- logout / session reuse
s, _, _, _, setc = call("POST", "/api/auth/logout", cookies=ck)
rec("A-16", "auth", "logout clears cookies", "204/200 + delete cookies", f"{s} {len(setc)} set-cookie", s in (200, 204))
s, *_ = call("GET", "/api/groups", cookies=ck)
rec("A-17", "auth", "old access token after logout", "401 (revoked)", s, s == 401,
    "stateless JWT: a copied cookie stays valid until jwt_access_minutes expiry" if s == 200 else "")

# lockout (last: it locks this IP for 15 minutes on the isolated instance)
codes = []
for i in range(8):
    s, js, _, hd, _ = call("POST", "/api/auth/login", {"username": "owner", "password": f"wrong-pass-{i}-xx"})
    codes.append(s)
rec("A-18", "auth", "repeated failed logins throttled/locked", "401s then 429", codes, 429 in codes)
s, *_ = call("POST", "/api/auth/login", {"username": "owner", "password": PASSW})
rec("A-19", "auth", "correct password while locked out", "429 (lock holds)", s, s == 429,
    "lock is per source IP; behind nginx+UDS every visitor shares one IP -> an attacker can lock the owner out" if s == 429 else "")

json.dump(RES, open(OUT, "w"), indent=1)
print("\nSUMMARY", {k: sum(1 for r in RES if r["result"] == k) for k in ("PASS", "FAIL")}, "total", len(RES))
