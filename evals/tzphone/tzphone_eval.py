"""Time-zone (TZ) and phone-number (PH) eval for Watify.
usage: tzphone_eval.py <portA> <dbA> <portB> <out.json>
  A = default settings (strict phones)      B = WATIFY_DEFAULT_COUNTRY_CODE=91 (opt-in default country)"""
import datetime as dt, http.client, json, re, sqlite3, sys, time

PA, DBA, PB, OUT = int(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4]
PW = "TzPhoneEval-2026-Hx4"
RES = []


def call(port, method, path, body=None, ck=None):
    h = {"X-Requested-With": "XMLHttpRequest"}
    if ck:
        h["Cookie"] = "; ".join(f"{k}={v}" for k, v in ck.items())
    d = None
    if body is not None:
        d = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    c.request(method, path, body=d, headers=h); r = c.getresponse(); t = r.read().decode("utf-8", "replace")
    sc = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]; c.close()
    try:
        js = json.loads(t) if t[:1] in ("{", "[") else None
    except Exception:  # noqa: BLE001
        js = None
    return r.status, js, t, sc


def rec(i, dim, check, expected, actual, ok, note=""):
    RES.append(dict(id=i, dim=dim, check=check, expected=expected, actual=str(actual)[:300], result="PASS" if ok else "FAIL", note=note))
    print(f"{'PASS' if ok else 'FAIL'} {i} {check} | exp={expected} act={str(actual)[:150]} {note}", flush=True)


def setup(port):
    s, js, t, sc = call(port, "POST", "/api/auth/register", {"username": "owner", "password": PW})
    assert s == 201, t
    return {x.split("=", 1)[0]: x.split("=", 1)[1].split(";", 1)[0] for x in sc}


CKA, CKB = setup(PA), setup(PB)
_n = [0]


def newgroup(port, ck):
    _n[0] += 1
    return call(port, "POST", "/api/groups", {"name": f"g{_n[0]}"}, ck)[1]["id"]


def add(port, ck, phone, gid=None):
    gid = gid or newgroup(port, ck)
    s, js, t, _ = call(port, "POST", f"/api/groups/{gid}/contacts", {"name": "x", "phone": phone}, ck)
    return s, js, t


def instant(s):
    d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d.astimezone(dt.timezone.utc) if d.tzinfo else None


# =============================================================== TIME ZONES
ZONE = re.compile(r"(Z|[+-]\d\d:\d\d)$")
gid = newgroup(PA, CKA); add(PA, CKA, "+919800000001", gid)
fut = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).replace(hour=13, minute=30, second=0, microsecond=0)
j_now = call(PA, "POST", "/api/send", {"group_id": gid, "message": "now", "min_delay_s": 1, "max_delay_s": 1}, CKA)[1]
time.sleep(4)
j_sched = call(PA, "POST", "/api/send", {"group_id": gid, "message": "s", "schedule": fut.isoformat()}, CKA)[1]
docs = {
    "group detail": call(PA, "GET", f"/api/groups/{gid}",ck=CKA)[1],
    "group list": call(PA, "GET", "/api/groups",ck=CKA)[1],
    "job list": call(PA, "GET", "/api/jobs",ck=CKA)[1],
    "job detail (finished)": call(PA, "GET", f"/api/jobs/{j_now['id']}",ck=CKA)[1],
    "me": call(PA, "GET", "/api/auth/me",ck=CKA)[1],
}
bad = []; checked = 0
def walk(label, o):
    global checked
    if isinstance(o, dict):
        for k, v in o.items():
            if k.endswith("_at") and isinstance(v, str):
                checked += 1
                if not ZONE.search(v):
                    bad.append(f"{label}.{k}={v}")
            else:
                walk(label, v)
    elif isinstance(o, list):
        for x in o:
            walk(label, x)
for k, v in docs.items():
    walk(k, v)
rec("TZ-01", "timezone", "every `*_at` time the API returns carries an explicit zone (Z or +hh:mm)", "0 zone-less of N",
    f"{len(bad)} zone-less of {checked}: {bad[:3]}", checked > 8 and not bad)

def sched_roundtrip(text, expect_utc):
    s, js, t, _ = call(PA, "POST", "/api/send", {"group_id": gid, "message": "tz", "schedule": text}, CKA)
    if s != 201:
        return s, None, t
    return s, js, t
tests = [("TZ-02", "19:00 at +05:30 (IST) is the same instant as 13:30 UTC", "2026-12-20T19:00:00+05:30", "2026-12-20T13:30:00"),
         ("TZ-03", "an explicit Z (UTC) time round-trips unchanged", "2026-12-20T13:30:00Z", "2026-12-20T13:30:00"),
         ("TZ-06", "a negative offset (-08:00) converts correctly", "2026-12-20T05:30:00-08:00", "2026-12-20T13:30:00")]
sched_ids = {}
for tid, label, text, want in tests:
    s, js, t = sched_roundtrip(text, want)
    got = js and js.get("scheduled_at")
    ok = s == 201 and got is not None and ZONE.search(got) is not None and instant(got) == instant(want + "Z")
    sched_ids[tid] = js and js["id"]
    rec(tid, "timezone", label, f"scheduled_at is the instant {want}Z, with a zone", f"{s} {got}", ok)

time.sleep(1)
con = sqlite3.connect(f"file:{DBA}?mode=ro", uri=True, timeout=30)
rows = {r[0]: r[1] for r in con.execute("select id, next_run_time from apscheduler_jobs")}
con.close()
want_ts = dt.datetime(2026, 12, 20, 13, 30, tzinfo=dt.timezone.utc).timestamp()
got = {k: rows.get(f"send_job_{sched_ids[k]}") for k in ("TZ-02", "TZ-03", "TZ-06")}
rec("TZ-05", "timezone", "the scheduler will actually fire at the right instant for all three (read from the job store)", "13:30 UTC for each",
    {k: (dt.datetime.fromtimestamp(v, dt.timezone.utc).strftime("%H:%M") if v else None) for k, v in got.items()},
    all(v is not None and abs(v - want_ts) < 1 for v in got.values()))

for tid, label, text in [("TZ-04", "a time with no zone is refused with a clear message, not guessed", "2026-12-20T19:00:00"),
                         ("TZ-07", "a date with no time or zone is refused", "2026-12-20"),
                         ("TZ-08", "free text is refused", "tomorrow 7pm")]:
    s, js, t, _ = call(PA, "POST", "/api/send", {"group_id": gid, "message": "tz", "schedule": text}, CKA)
    msg = (js or {}).get("detail", "") if js else t
    rec(tid, "timezone", label, "422 (TZ-04 also names the zone problem)", f"{s} {str(msg)[:90]}",
        s == 422 and (tid != "TZ-04" or "zone" in str(msg).lower() or "offset" in str(msg).lower()))

s, *_ = call(PA, "POST", "/api/send", {"group_id": gid, "message": "tz", "schedule": "2020-01-01T00:00:00+00:00"}, CKA)
rec("TZ-09", "timezone", "a time in the past is still refused (regression guard)", "422", s, s == 422)

# =============================================================== PHONES
def ph(i, label, phone, want_status, want_digits=None, port=PA, ck=CKA, must_mention=None):
    s, js, t = add(port, ck, phone)
    got = js.get("phone_e164") if (js and s == 201) else None
    ok = s == want_status and (want_digits is None or got == want_digits)
    if must_mention and s == 422:
        ok = ok and must_mention in t.lower()
    rec(i, "phone", label, f"{want_status} {want_digits or ''}".strip(), f"{s} {got or t[:90]}", ok)

ph("PH-01", "a bare 10-digit number (no country code) is refused, and the message says to add the country code", "9876543210", 422, must_mention="country")
for k, p in enumerate(["+91 98765 43210", "+919876543210", "00919876543210", "919876543210", "+91-98765-43210", "(+91) 98765 43210"]):
    ph(f"PH-02{'abcdef'[k]}", f"international form accepted and stored as digits only: {p!r}", p, 201, "919876543210")
ph("PH-03", "national format with a leading 0 is refused", "09876543210", 422)
ph("PH-04a", "Arabic-Indic digits are refused", "٩٨٧٦٥٤٣٢١٠١٢", 422)
ph("PH-04b", "Devanagari digits with +91 are refused", "+91९८७६५४३२१०", 422)
for k, p in enumerate(["98765abcde12", "+91 98765 4321O", "++919876543210", "+91+9876543210", "919876543210x"]):
    ph(f"PH-05{'abcde'[k]}", f"letters or misplaced symbols are refused: {p!r}", p, 422)
ph("PH-06a", "6 digits is too short", "+123456", 422)
ph("PH-06b", "7 digits (shortest real numbers) is accepted with a +", "+1234567", 201, "1234567")
ph("PH-07a", "15 digits (E.164 maximum) is accepted", "+123456789012345", 201, "123456789012345")
ph("PH-07b", "16 digits is refused", "+1234567890123456", 422)
ph("PH-08", "a country code can not start with 0", "+0919876543210", 422)
g9 = newgroup(PA, CKA)
a = add(PA, CKA, "+91 98765 43210", g9)[0]; b = add(PA, CKA, "919876543210", g9)[0]; c = add(PA, CKA, "+91 98765 43210", g9)[0]
con = sqlite3.connect(f"file:{DBA}?mode=ro", uri=True, timeout=30); n = con.execute("select count(*) from contact where group_id=?", (g9,)).fetchone()[0]; con.close()
rec("PH-09", "phone", "the same person added twice (any format) is stored once; later attempts get 409", "201, 409, 409; 1 stored", f"{a},{b},{c} stored={n}", (a, b, c) == (201, 409, 409) and n == 1)

g10 = newgroup(PA, CKA)
s, js, t, _ = call(PA, "POST", f"/api/groups/{g10}/contacts/bulk", {"contacts": [{"name": "ok", "phone": "+919876543210"}, {"name": "bad", "phone": "9876543211"}]}, CKA)
reasons = (js or {}).get("reasons", [])
rec("PH-10", "phone", "bulk add names the bad row and why (country code), and adds nothing from that batch", "422, index 1, mentions country",
    f"{s} {reasons}", s == 422 and any(r.get("index") == 1 and "country" in r.get("reason", "").lower() for r in reasons))
g11 = newgroup(PA, CKA)
s, js, t, _ = call(PA, "POST", f"/api/groups/{g11}/contacts/bulk", {"contacts": [{"name": "a", "phone": "+91 98765 43210"}, {"name": "b", "phone": "919876543210"}]}, CKA)
rec("PH-11", "phone", "bulk add treats two formats of one number as one (regression guard)", "1 inserted, 1 skipped", f"{s} ins={len((js or {}).get('inserted', []))} skip={len((js or {}).get('skipped', []))}",
    s == 201 and len(js["inserted"]) == 1 and len(js["skipped"]) == 1)

# --- opt-in default country code (instance B)
ph("PH-13a", "with a default country code (91): a bare 10-digit number gets 91", "9876543210", 201, "919876543210", PB, CKB)
ph("PH-13b", "with a default country code: a leading-0 national number gets 91", "09876543210", 201, "919876543210", PB, CKB)
ph("PH-13c", "with a default country code: a number already holding 91 is not double-prefixed", "919876543210", 201, "919876543210", PB, CKB)
ph("PH-13d", "with a default country code: an explicit other country (+1) is left alone", "+14155552671", 201, "14155552671", PB, CKB)
ph("PH-13e", "with a default country code: 9 digits is still refused (not guessed)", "987654321", 422, None, PB, CKB)

import json as _j
_j.dump(RES, open(OUT, "w"), indent=1)
print("done:", sum(r["result"] == "PASS" for r in RES), "pass /", len(RES))
