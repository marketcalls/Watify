"""Security leftovers eval: injection and oversized input, secrets in logs/errors, sessions and tokens.

usage: security_eval.py PORT EMPTY_PORT WEAK_PORT APP_DB APP_LOG UV_OUT APP_SECRET OUT_JSON
Throwaway backends with a fake WhatsApp layer; nothing real is sent. Weights M=3 S=2 C=1.
"""
import base64, hashlib, hmac, json, os, re, sys, time, urllib.error, urllib.request, http.cookiejar as cj

port, eport, wport, appdb, applog, uvout, APP_SECRET, out = sys.argv[1:9]
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
PW = "Throwaway-" + "x9Qm2" + "-pass-77"
PW2 = "Another-" + "Zk4Lp" + "-pass-88"
XHR = {"X-Requested-With": "XMLHttpRequest"}
results, BODIES = [], []
EXEMPT = set()  # indexes of BODIES that legitimately carry a secret (key creation)


def rec(cid, tier, desc, ok, actual=""):
    r = "PASS" if ok is True else ("PARTIAL" if ok == "partial" else "FAIL")
    results.append(dict(id=cid, tier=tier, desc=desc, result=r, actual=str(actual)[:200]))
    print(f"{cid:5s} {tier} {r:7s} {desc}  | {str(actual)[:110]}", flush=True)


class Client:
    def __init__(self, ip):
        self.jar = cj.CookieJar(); self.ip = ip

    def call(self, p, method, path, body=None, headers=None, raw=None, jar=True, timeout=40, exempt=False):
        base = f"http://127.0.0.1:{p}"
        op = urllib.request.build_opener(*([urllib.request.HTTPCookieProcessor(self.jar)] if jar else []))
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        h = {"Content-Type": "application/json", "X-Forwarded-For": self.ip, **XHR, **(headers or {})}
        t0 = time.time()
        try:
            with op.open(urllib.request.Request(base + path, data=data, method=method, headers=h), timeout=timeout) as x:
                txt = x.read().decode("utf-8", "replace"); code = x.status; hd = {k.lower(): v for k, v in x.headers.items()}
        except urllib.error.HTTPError as e:
            txt = e.read().decode("utf-8", "replace"); code = e.code; hd = {k.lower(): v for k, v in e.headers.items()}
        except Exception as e:  # noqa: BLE001
            return 0, str(e), {}, time.time() - t0
        BODIES.append(txt)
        if exempt:
            EXEMPT.add(len(BODIES) - 1)
        try:
            return code, json.loads(txt), hd, time.time() - t0
        except Exception:
            return code, txt, hd, time.time() - t0

    def cookie(self, name):
        return next((c.value for c in self.jar if c.name == name), None)


def clean(st):  # a clean client error, never a crash
    return 400 <= st < 500


c1 = Client("10.0.0.1")
A = lambda *a, **k: c1.call(port, *a, **k)  # noqa: E731
A("POST", "/api/auth/register", {"username": "secowner", "password": PW})
st, _, _, _ = A("POST", "/api/auth/login", {"username": "secowner", "password": PW})
assert st == 200, st
sess0, ref0 = c1.cookie("watify_session"), c1.cookie("watify_refresh")


def mkgroup(name):
    st, g, _, _ = A("POST", "/api/groups", {"name": name})
    return (g["id"] if st == 201 else None), st, g


# ============================== input attacks
SQLI = ["x'); DROP TABLE friend_group;--", "\" OR \"1\"=\"1", "Robert'); DROP TABLE contact;--"]
ids = []
for n in SQLI:
    gid, st, g = mkgroup(n)
    ids.append((gid, n, st))
st, lst, _, _ = A("GET", "/api/groups")
names = [g["name"] for g in lst] if st == 200 and isinstance(lst, list) else []
rec("I-01", "M", "SQL injection text in group names is stored as plain text and the tables survive", all(s == 201 for _, _, s in ids) and all(n in names for n in SQLI), [s for _, _, s in ids])
g0 = ids[0][0]
bad = []
for nm, ph in [("Eve'); DELETE FROM contact;--", "+919800000001"), ("Bob", "+91'; DELETE FROM contact;--"), ("Bob2", "9800000002 OR 1=1"), ("N\x00ull", "+919800000003")]:
    st, b, _, _ = A("POST", f"/api/groups/{g0}/contacts", {"name": nm, "phone": ph})
    if st >= 500 or st == 0:
        bad.append((nm[:12], st))
st, det, _, _ = A("GET", f"/api/groups/{g0}")
rec("I-02", "M", "injection and NUL bytes in contact names and phone numbers never crash the server and leave other rows intact", not bad and st == 200 and len(det.get("contacts", [])) >= 1, (bad, st))
MSG = "'); DELETE FROM send_job;-- \U0001F680 ‮ <b>x</b>"
gm, _, _ = mkgroup("MsgGroup")
A("POST", f"/api/groups/{gm}/contacts", {"name": "Mia", "phone": "+919876543210"})
st, j, _, _ = A("POST", "/api/send", {"group_id": gm, "message": MSG + " MARKER-MSG-7731", "schedule": "now", "min_delay_s": 1, "max_delay_s": 1})
time.sleep(3)
st2, jd, _, _ = A("GET", f"/api/jobs/{j['id']}") if st == 201 else (0, {}, {}, 0)
rec("I-03", "M", "a message full of SQL, emoji and bidi characters is accepted and returned exactly as typed", st == 201 and st2 == 200 and jd.get("message") == MSG + " MARKER-MSG-7731", (st, st2))
probes = ["status=%27%20OR%201%3D1--", "status=completed%27%3B%20DROP%20TABLE%20send_job%3B--", "group_id=1%20OR%201%3D1", "group_id=abc", "limit=-1", "limit=0", "limit=99999999999999999999", "limit=1e9", "before=abc", "before=99999999999999999999", "before=-5", "limit=%00"]
bad = []
for q in probes:
    st, b, _, _ = A("GET", "/api/jobs?" + q)
    if st >= 500 or st == 0:
        bad.append((q, st))
rec("I-04", "M", "hostile query parameters (SQL, huge, negative, non-numeric) get a 200 or a clean 4xx, never a crash", not bad, bad)
bad = []
for path in ["/api/groups/99999999999999999999", "/api/groups/-1", "/api/groups/1e3", "/api/jobs/99999999999999999999", "/api/jobs/99999999999999999999/resend", "/api/groups/99999999999999999999/contacts/99999999999999999999", "/api/keys/99999999999999999999"]:
    for m in ("GET", "DELETE") if "resend" not in path else ("POST",):
        st, b, _, _ = A(m, path)
        if st >= 500 or st == 0:
            bad.append((m, path[-30:], st))
rec("I-05", "M", "ids bigger than the database can hold, negative or non-numeric give 404/422, never a crash", not bad, bad[:4])
st1, k, _, _ = A("POST", "/api/keys", {"name": "k'); DROP TABLE api_key;--", "scopes": ["groups:read", "send:create"], "expires_in_days": 1, "password": PW}, None) if False else A("POST", "/api/keys", {"name": "k'); DROP TABLE api_key;--", "scopes": ["groups:read", "send:create"], "expires_in_days": 1, "password": PW}, exempt=True)
KEY = k.get("secret", "") if isinstance(k, dict) else ""
inj = []
for idem in ["x'); DROP TABLE send_job;--", "a" * 5000, "\x00" * 10, "caf\u00e9-key-12345"]:
    try:
        st, _, _, _ = c1.call(port, "POST", "/api/send", {"group_id": gm, "message": "hi", "schedule": "now"}, {"X-API-Key": KEY, "Idempotency-Key": idem}, jar=False)
    except Exception:
        st = -1
    if st >= 500 or st == 0:
        inj.append((idem[:10], st))
rec("I-06", "M", "hostile key names and Idempotency-Key values (SQL, 5k long, NUL, header injection) are refused cleanly", st1 == 201 and not inj, (st1, inj))
xg, xst, _ = mkgroup("<script>alert(1)</script><img src=x onerror=alert(2)>")
st, lst, hd, _ = A("GET", "/api/groups")
raw = json.dumps(lst)
rec("I-07", "M", "script and HTML in names comes back as inert JSON text (application/json, nosniff), unchanged", xst == 201 and "application/json" in hd.get("content-type", "") and hd.get("x-content-type-options") == "nosniff" and "<script>alert(1)</script>" in raw, hd.get("content-type"))
src_hits = []
for dp, _, fs in os.walk(os.path.join(ROOT, "frontend", "src")):
    for f in fs:
        if f.endswith((".ts", ".tsx")) and ".test." not in f:
            t = open(os.path.join(dp, f), encoding="utf-8", errors="replace").read()
            for pat in ("dangerouslySetInnerHTML", "innerHTML", "eval(", "new Function", "document.write"):
                if pat in t:
                    src_hits.append((f, pat))
only_theme = all(f == "layout.tsx" and p == "dangerouslySetInnerHTML" for f, p in src_hits)
lay = open(os.path.join(ROOT, "frontend", "src", "app", "layout.tsx"), encoding="utf-8").read()
const_script = re.search(r"THEME_INIT_SCRIPT\s*=", lay) is not None
rec("I-08", "S", "the frontend renders data as text: the only raw HTML is the fixed theme script", only_theme and const_script, src_hits)
t0 = time.time()
st, b, _, el = A("POST", "/api/send", {"group_id": gm, "message": "m" * 1_000_000, "schedule": "now"})
st5, b5, _, el5 = A("POST", "/api/groups", raw=b'{"name":"' + b"A" * 6_000_000 + b'"}')
rec("I-09", "M", "a 1 MB message and a 6 MB body are refused with a 4xx quickly (no crash, no hang)", clean(st) and clean(st5) and el < 10 and el5 < 10, (st, st5, round(el, 1), round(el5, 1)))
deep = b"[" * 20000 + b"]" * 20000
st1, _, _, e1 = A("POST", "/api/groups", raw=deep)
st2, _, _, e2 = A("POST", "/api/groups", raw=b'{"a":' * 20000 + b"1" + b"}" * 20000)
rec("I-10", "M", "deeply nested JSON is refused cleanly (4xx), not a crash", clean(st1) and clean(st2) and e1 < 10 and e2 < 10, (st1, st2))
big = {"contacts": [{"name": f"P{i}", "phone": f"+9198{i:08d}"} for i in range(10000)]}
st, b, _, el = A("POST", f"/api/groups/{gm}/contacts/bulk", big)
rec("I-11", "M", "10,000 contacts in one bulk request are refused (4xx), not processed or crashed", clean(st) and el < 15, (st, round(el, 1)))
st1, _, _, t1 = A("GET", "/api/jobs?x=" + "a" * 100000)
st2, _, _, t2 = A("GET", "/api/jobs", headers={"X-Big": "b" * 100000})
st3, _, _, t3 = A("GET", "/" + "p" * 100000)
rec("I-12", "S", "a 100 KB query string, header and path are handled without a crash or a slow reply (size limits belong to nginx)", all(s < 500 for s in (st1, st2, st3)) and all(e < 5 for e in (t1, t2, t3)), (st1, st2, st3))
bad = []
for body in [{"group_id": [1], "message": "x"}, {"group_id": None, "message": "x"}, {"group_id": {"a": 1}, "message": 5}, {"group_id": gm, "message": "x", "min_delay_s": -1}, {"group_id": gm, "message": "x", "min_delay_s": 1.5}, {"group_id": gm, "message": "x", "min_delay_s": 10**30}, {"group_id": gm, "message": "x", "max_delay_s": "NaN"}, {"group_id": 10**30, "message": "x"}, {"group_id": gm, "message": "x", "schedule": "9999999999999-01-01T00:00:00Z"}, {"group_id": gm, "message": "x", "schedule": "\x00"}]:
    st, _, _, _ = A("POST", "/api/send", body)
    if st >= 500 or st == 0 or st in (200, 201):
        bad.append((str(body)[:50], st))
rec("I-13", "M", "wrong types, negative, fractional and astronomically large numbers are refused with 4xx", not bad, bad[:3])
bad = []
for path in ["/api/..%2f..%2f..%2fetc%2fpasswd", "/%2e%2e/%2e%2e/etc/passwd", "/api/groups/..%2f..%2fapp.db", "/_next/../../app.db", "/api/%00", "/api/docs/..%2f..%2fapp.db"]:
    st, b, _, _ = A("GET", path)
    if st == 200 or st >= 500 or (isinstance(b, str) and ("root:" in b or "SQLite format" in b)):
        bad.append((path[:30], st))
rec("I-14", "S", "path traversal attempts reach no file (4xx, nothing from disk)", not bad, bad)
longname, _, _ = mkgroup("L" * 80)
st81, _, _, _ = A("POST", "/api/groups", {"name": "L" * 81})
emoji = "Grüße \U0001F468‍\U0001F469‍\U0001F467 مرحبا 你好"
ge, est, _ = mkgroup(emoji)
st, lst, _, _ = A("GET", "/api/groups")
rec("I-15", "S", "unicode (emoji sequences, Arabic, CJK) round-trips exactly and the 80-character limit holds", est == 201 and emoji in [g["name"] for g in lst] and longname is not None and st81 == 422, (est, st81))

# ============================== sessions and tokens
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
unb = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731


def sign(payload, secret=APP_SECRET, alg="HS256"):
    h = b64(json.dumps({"alg": alg, "typ": "JWT"}).encode()); p = b64(json.dumps(payload).encode())
    if alg == "none":
        return f"{h}.{p}."
    return f"{h}.{p}." + b64(hmac.new(secret.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest())


def with_cookie(val, name="watify_session", ep="/api/groups"):
    return Client("10.0.0.50").call(port, "GET", ep, headers={"Cookie": f"{name}={val}"}, jar=False)[0]


pl = json.loads(unb(sess0.split(".")[1]))
good = with_cookie(sess0)
past = {**pl, "exp": int(time.time()) - 3600}
no_rv = {k: v for k, v in pl.items() if k != "rv"}
rec("A-01", "M", "an expired token, one signed with another secret, and one with no session binding are all refused", good == 200 and with_cookie(sign(past)) == 401 and with_cookie(sign(pl, secret="x" * 40)) == 401 and with_cookie(sign(no_rv)) == 401, (good, with_cookie(sign(past)), with_cookie(sign(pl, secret='x'*40)), with_cookie(sign(no_rv))))
tam = sess0.split(".")
tampered = tam[0] + "." + b64(json.dumps({**pl, "sub": "2"}).encode()) + "." + tam[2]
rec("A-02", "M", "a token whose payload was edited, and an alg=none token, are refused", with_cookie(tampered) == 401 and with_cookie(sign(pl, alg="none")) == 401, (with_cookie(tampered), with_cookie(sign(pl, alg="none"))))
rec("A-03", "M", "a refresh token presented as the session cookie is refused, and an access token as a refresh token", with_cookie(ref0) == 401 and Client("10.0.0.51").call(port, "POST", "/api/auth/refresh", headers={"Cookie": f"watify_refresh={sess0}"}, jar=False)[0] == 401, (with_cookie(ref0), ))
st, b, _, _ = Client("10.0.0.52").call(port, "POST", "/api/auth/logout", jar=False)
rec("A-04", "M", "logout without a session is refused (nobody can sign the owner out)", st == 401, st)
c2 = Client("10.0.0.2")
c2.call(port, "POST", "/api/auth/login", {"username": "secowner", "password": PW})
s2, r2 = c2.cookie("watify_session"), c2.cookie("watify_refresh")
c2.call(port, "POST", "/api/auth/logout")
rec("A-05", "M", "after logout the old session cookie and the old refresh cookie are rejected at once", with_cookie(s2) == 401 and Client("10.0.0.53").call(port, "POST", "/api/auth/refresh", headers={"Cookie": f"watify_refresh={r2}"}, jar=False)[0] == 401, (with_cookie(s2),))
c3, c4 = Client("10.0.0.3"), Client("10.0.0.4")
c3.call(port, "POST", "/api/auth/login", {"username": "secowner", "password": PW})
c4.call(port, "POST", "/api/auth/login", {"username": "secowner", "password": PW})
s4, r4 = c4.cookie("watify_session"), c4.cookie("watify_refresh")
stw, _, _, _ = c3.call(port, "PATCH", "/api/auth/profile", {"current_password": "wrong-" + PW, "new_password": PW2})
still = with_cookie(s4)
rec("A-06", "S", "a wrong current password cannot change the password and does not log anyone out", stw == 401 and still == 200, (stw, still))
stp, _, _, _ = c3.call(port, "PATCH", "/api/auth/profile", {"current_password": PW, "new_password": PW2})
rec("A-07", "M", "after a password change every other session and refresh token stops working, the current one stays signed in", stp == 200 and with_cookie(s4) == 401 and Client("10.0.0.54").call(port, "POST", "/api/auth/refresh", headers={"Cookie": f"watify_refresh={r4}"}, jar=False)[0] == 401 and c3.call(port, "GET", "/api/groups")[0] == 200, (stp, with_cookie(s4)))
old, new = Client("10.0.0.5"), Client("10.0.0.6")
so = old.call(port, "POST", "/api/auth/login", {"username": "secowner", "password": PW})[0]
sn = new.call(port, "POST", "/api/auth/login", {"username": "secowner", "password": PW2})[0]
rec("A-08", "M", "the old password no longer logs in, the new one does", so == 401 and sn == 200, (so, sn))
kc = new.call(port, "POST", "/api/keys", {"name": "tmp", "scopes": ["groups:read"], "expires_in_days": 1, "password": PW2}, exempt=True)
ksec, kid = kc[1].get("secret", ""), kc[1].get("id")
pre = Client("10.0.0.55").call(port, "GET", "/api/groups", headers={"X-API-Key": ksec}, jar=False)[0]
rot = new.call(port, "POST", f"/api/keys/{kid}/rotate", {"password": PW2}, exempt=True)
oldk = Client("10.0.0.55").call(port, "GET", "/api/groups", headers={"X-API-Key": ksec}, jar=False)[0]
nsec = rot[1].get("secret", "") if isinstance(rot[1], dict) else ""
newk = Client("10.0.0.55").call(port, "GET", "/api/groups", headers={"X-API-Key": nsec}, jar=False)[0]
new.call(port, "DELETE", f"/api/keys/{rot[1].get('id')}")
gone = Client("10.0.0.55").call(port, "GET", "/api/groups", headers={"X-API-Key": nsec}, jar=False)[0]
rec("A-09", "M", "rotating a key kills the old secret at once and deleting it kills the new one at once", pre == 200 and oldk == 401 and newk == 200 and gone == 401, (pre, oldk, newk, gone))
kon, _, _, _ = Client("10.0.0.56").call(port, "PATCH", "/api/auth/profile", {"current_password": PW2, "new_password": "Zzzzzzzzzz-1234567"}, headers={"X-API-Key": KEY}, jar=False)[:4] if False else Client("10.0.0.56").call(port, "PATCH", "/api/auth/profile", {"current_password": PW2, "new_password": "Zzzzzzzzzz-1234567"}, headers={"X-API-Key": KEY}, jar=False)[:1] + (0, 0, 0)
rec("A-10", "S", "an API key cannot change the password or reach /api/auth", kon in (401, 403), kon)
st, b, _, _ = Client("10.0.0.57").call(port, "POST", "/api/auth/register", {"username": "intruder", "password": "Intruder-pass-123456"}, jar=False)
rec("A-11", "M", "registration stays closed once the owner exists (409)", st == 409, st)
lk = Client("10.0.0.99")
codes = [lk.call(port, "POST", "/api/auth/login", {"username": "secowner", "password": "wrong-" + str(i) + PW})[0] for i in range(5)]
st_ok, bd, hd, _ = lk.call(port, "POST", "/api/auth/login", {"username": "secowner", "password": PW2})
rec("A-12", "S", "five wrong passwords lock the address out; even the right password is then refused (429 with Retry-After)", 429 in codes and st_ok == 429 and "retry-after" in hd, (codes, st_ok))
ce = Client("10.0.0.7")
e1 = ce.call(eport, "POST", "/api/auth/login", {"username": "x", "password": "y" * 12})[0]
e2 = ce.call(eport, "GET", "/api/groups", jar=False)[0]
cw = Client("10.0.0.8")
w1 = cw.call(wport, "POST", "/api/auth/register", {"username": "weak", "password": "Throwaway-pass-1234"})[0]
w2 = cw.call(wport, "GET", "/api/groups")[0]
rec("A-13", "M", "with no WATIFY_APP_SECRET the app refuses to sign anyone in and serves no data", e1 in (503, 401) and e2 in (503, 401), (e1, e2))
rec("A-14", "M", "a weak secret (6 characters) is refused like a missing one, not used to sign sessions", w1 in (503, 401) and w2 in (503, 401), (w1, w2))

# ============================== secrets
ks = new.call(port, "GET", "/api/keys")[1]
rec("A-15", "M", "key listings never contain a secret or hash; the secret is only in the creation reply", isinstance(ks, list) and all("secret" not in k and "hash" not in json.dumps(k).lower() for k in ks) and not re.search(r"wfy_[A-Za-z0-9_-]{20,}", json.dumps(ks)), "")
raw_db = b""
for suffix in ("", "-wal"):
    try:
        raw_db += open(appdb + suffix, "rb").read()
    except Exception:
        pass
rec("S-01", "M", "the database holds only hashes: no plaintext password and no key secret anywhere in the file", PW.encode() not in raw_db and PW2.encode() not in raw_db and KEY.encode() not in raw_db and ksec.encode() not in raw_db and nsec.encode() not in raw_db, "")
logtxt = ""
for f in (applog, uvout):
    try:
        logtxt += open(f, encoding="utf-8", errors="replace").read()
    except Exception:
        pass
secrets = {"password": PW, "new password": PW2, "app secret": APP_SECRET, "key secret": KEY, "rotated key": nsec, "session cookie": sess0, "refresh cookie": ref0}
leaks = [n for n, v in secrets.items() if v and v in logtxt]
if re.search(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.", logtxt):
    leaks.append("a JWT")
if re.search(r"wfy_[A-Za-z0-9_-]{12,}", logtxt):
    leaks.append("a wfy_ key")
rec("S-02", "M", "logs (app log and server output) contain no password, JWT, session cookie, app secret or API key", not leaks, leaks)
pl_leaks = [n for n, v in (("message text", "MARKER-MSG-7731"), ("full phone number", "919876543210")) if v in logtxt]
rec("S-03", "M", "logs contain no message text and no full phone number (redacted form only)", not pl_leaks, pl_leaks)
scan = re.compile(r"Traceback|File \"|site-packages|[A-Za-z]:\\\\|/home/|\.py\b")
dirty = []
for i, t in enumerate(BODIES):
    if i in EXEMPT:
        continue
    if scan.search(t):
        dirty.append(t[:60])
    for n, v in secrets.items():
        if v and v in t:
            dirty.append(f"{n} echoed")
rec("S-04", "M", "no response body contains a stack trace, a file path or any secret", not dirty, dirty[:3])
echo = []
for path, body in [("/api/auth/register", {"username": "zz", "password": "short-secret-pw"}), ("/api/auth/login", {"username": 5, "password": "plain-text-pw-4567"}), ("/api/groups", {"name": 5, "token": "leaky-value-123"})]:
    st, b, _, _ = new.call(port, "POST", path, body)
    txt = json.dumps(b)
    if any(s in txt for s in ("short-secret-pw", "plain-text-pw-4567", "leaky-value-123")):
        echo.append(path)
rec("S-05", "S", "validation errors do not echo back what was submitted (passwords, tokens)", not echo, echo)
q = new.call(port, "GET", f"/api/groups?api_key={KEY}")
time.sleep(0.5)
logtxt2 = ""
for f in (applog, uvout):
    try:
        logtxt2 += open(f, encoding="utf-8", errors="replace").read()
    except Exception:
        pass
rec("S-06", "S", "a key put in the URL by mistake is not written to the access log", KEY not in logtxt2 or not KEY, "")

W_ = {"M": 3, "S": 2, "C": 1}; V = {"PASS": 1, "PARTIAL": .5, "FAIL": 0}
got = sum(W_[r["tier"]] * V[r["result"]] for r in results); tot = sum(W_[r["tier"]] for r in results)
mf = [r["id"] for r in results if r["tier"] == "M" and r["result"] != "PASS"]
print(f"\n{sum(r['result']=='PASS' for r in results)}/{len(results)} pass, weighted {round(100*got/tot)}%, must-fails {mf}")
json.dump(results, open(out, "w"), indent=1)
