"""Auth-area eval for Watify. Three throwaway instances:
  A  secret + api key set        (port A)
  B  secret set, api key empty   (port B)
  C  secret empty                (port C)
usage: auth_eval.py <label> <portA> <portB> <portC> <logA> <out.json> <watify_root>"""
import http.client, json, re, sys, time, base64
import jwt

LABEL, PA, PB, PC, LOGA, OUT, ROOT = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5], sys.argv[6], sys.argv[7]
KEY = "c" * 64
PW, PW2 = "AuthEvalPass-2026", "AuthEvalPass-2027-new"
RES = []


def call(port, method, path, body=None, ck=None, headers=None, xrw=True):
    h = {}
    if xrw:
        h["X-Requested-With"] = "XMLHttpRequest"
    if ck:
        h["Cookie"] = "; ".join(f"{k}={v}" for k, v in ck.items())
    if headers:
        h.update(headers)
    d = None
    if body is not None:
        d = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    c.request(method, path, body=d, headers=h)
    r = c.getresponse(); t = r.read().decode("utf-8", "replace")
    sc = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]
    c.close()
    try:
        js = json.loads(t) if t[:1] and t[:1] in "{[" else None
    except Exception:
        js = None
    return r.status, js, sc


def cookies(sc):
    return {x.split("=", 1)[0]: x.split("=", 1)[1].split(";", 1)[0] for x in sc}


# The single static WATIFY_API_KEY was retired: callers now use scoped, hashed keys created on the website.
# These checks measured the old key and are covered by the agent_api suite (61 checks) instead.
RETIRED = {"AU-07", "AU-08", "AU-09", "AU-20", "AU-21"}


def rec(i, area, check, expected, actual, ok, note=""):
    if i in RETIRED:
        print(f"SKIP {i} {check} (retired: replaced by scoped keys, see agent_api)", flush=True)
        return
    RES.append(dict(id=i, area=area, check=check, expected=expected, actual=str(actual)[:300],
                    result="PASS" if ok else "FAIL", note=note))
    print(f"{'PASS' if ok else 'FAIL'} {i} {check} | exp={expected} act={str(actual)[:140]} {note}", flush=True)


# ---------------------------------------------------------------- A: setup
s, js, sc = call(PA, "POST", "/api/auth/register", {"username": "owner", "password": PW})
R = cookies(sc)
rec("AU-01", "session", "register issues HttpOnly + SameSite=Lax cookies", "201, 2 cookies, flags", f"{s} {sorted(R)}",
    s == 201 and len(R) == 2 and all("httponly" in x.lower() and "samesite=lax" in x.lower() for x in sc))

s, *_ = call(PA, "GET", "/api/groups", xrw=False)
rec("AU-02", "session", "no credentials -> 401", "401", s, s == 401)

tok = R["watify_session"]
pl = jwt.decode(tok, options={"verify_signature": False})
nt = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode() + "." + base64.urlsafe_b64encode(json.dumps(pl).encode()).rstrip(b"=").decode() + "."
forg = [call(PA, "GET", "/api/groups", ck={"watify_session": t})[0] for t in (nt, jwt.encode(pl, "x" * 64, algorithm="HS256"), "garbage")]
rec("AU-03", "session", "alg=none, wrong-key and garbage tokens rejected", "401 x3", forg, forg == [401, 401, 401])

s1, *_ = call(PA, "POST", "/api/groups", {"name": "csrf1"}, ck=R, xrw=False)
s2, *_ = call(PA, "POST", "/api/groups", {"name": "csrf1"}, ck=R, xrw=False, headers={"Origin": "http://evil.example"})
s3, *_ = call(PA, "POST", "/api/groups", {"name": "csrf1"}, ck=R)
rec("AU-04", "csrf", "cookie writes need X-Requested-With or the allowed Origin", "403, 403, 201", [s1, s2, s3], [s1, s2, s3] == [403, 403, 201])

# ---------------------------------------------------------------- API key (programmatic clients)
kx = call(PA, "GET", "/api/groups", headers={"X-API-Key": KEY}, xrw=False)[0]
rec("AU-07", "api-key", "valid X-API-Key authenticates a read", "200", kx, kx == 200)
kb = call(PA, "GET", "/api/groups", headers={"Authorization": f"Bearer {KEY}"}, xrw=False)[0]
rec("AU-08", "api-key", "valid Bearer key authenticates a read", "200", kb, kb == 200)
kw, kj, _ = call(PA, "POST", "/api/groups", {"name": "by-key"}, headers={"X-API-Key": KEY}, xrw=False)
rec("AU-09", "api-key", "key-authenticated write needs no browser CSRF header", "201", kw, kw == 201)
bad1 = call(PA, "GET", "/api/groups", headers={"X-API-Key": "d" * 64}, xrw=False)[0]
bad2 = call(PA, "GET", "/api/groups", headers={"Authorization": "Bearer " + "d" * 64}, xrw=False)[0]
bad3 = call(PA, "GET", "/api/groups", ck=R, headers={"X-API-Key": "d" * 64})[0]
rec("AU-10", "api-key", "wrong key -> 401, even when a valid cookie is also sent", "401 x3", [bad1, bad2, bad3], [bad1, bad2, bad3] == [401, 401, 401])
k_me = call(PA, "GET", "/api/auth/me", headers={"X-API-Key": KEY}, xrw=False)[0]
k_pf = call(PA, "PATCH", "/api/auth/profile", {"current_password": PW, "new_password": "ByKeyChange-12345"}, headers={"X-API-Key": KEY})[0]
rec("AU-11", "api-key", "a key cannot read or change the admin account (/api/auth/*)", "401 x2", [k_me, k_pf], [k_me, k_pf] == [401, 401])
b1 = call(PB, "GET", "/api/health", xrw=False)[0]
b2 = call(PB, "GET", "/api/groups", headers={"X-API-Key": ""}, xrw=False)[0]
b3 = call(PB, "GET", "/api/groups", headers={"X-API-Key": "anything"}, xrw=False)[0]
rec("AU-12", "api-key", "with no key configured, no key value authenticates", "401, 401", [b2, b3], [b2, b3] == [401, 401])

# ---------------------------------------------------------------- fail closed without a secret
c_get = call(PC, "GET", "/api/groups", xrw=False)[0]
c_post = call(PC, "POST", "/api/groups", {"name": "anon"})[0]
c_health = call(PC, "GET", "/api/health", xrw=False)[0]
rec("AU-13", "fail-closed", "secret empty: data API refuses, health still answers", "503, 503, 200", [c_get, c_post, c_health],
    c_get == 503 and c_post == 503 and c_health == 200)

# ---------------------------------------------------------------- sessions
s, js, sc = call(PA, "POST", "/api/auth/login", {"username": "owner", "password": PW})
L = cookies(sc)
rec("AU-05a", "session", "login with the right password", "200", s, s == 200)
e1 = call(PA, "POST", "/api/auth/login", {"username": "owner", "password": "wrong-password-1"})
e2 = call(PA, "POST", "/api/auth/login", {"username": "nobody", "password": "wrong-password-1"})
def _same(x):  # the per-request id is meant to differ on every reply
    return x[0], ({k: v for k, v in x[1].items() if k != "request_id"} if isinstance(x[1], dict) else x[1])


rec("AU-05", "session", "bad password and unknown user look identical (the request id aside)", "same status+body", [_same(e1), _same(e2)], _same(e1) == _same(e2))

s, js, sc = call(PA, "POST", "/api/auth/refresh", ck={"watify_refresh": L["watify_refresh"]})
L2 = cookies(sc)
r_ok = call(PA, "GET", "/api/groups", ck=L2)[0] if L2 else None
rec("AU-16", "session", "refresh issues a working access token", "200 then 200", [s, r_ok], s == 200 and r_ok == 200)

s, js, sc = call(PA, "PATCH", "/api/auth/profile", {"current_password": PW, "new_password": PW2}, ck=L2)
N = cookies(sc)
old_after_pw = call(PA, "GET", "/api/groups", ck=L2)[0]
new_after_pw = call(PA, "GET", "/api/groups", ck=N)[0] if N else None
rec("AU-15", "revocation", "after a password change the old access token stops working", "old 401, new 200", f"patch={s} old={old_after_pw} new={new_after_pw}",
    s == 200 and old_after_pw == 401 and new_after_pw == 200)
rf_old = call(PA, "POST", "/api/auth/refresh", ck={"watify_refresh": L["watify_refresh"]})[0]
rec("AU-17a", "revocation", "after a password change the old refresh token is rejected", "401", rf_old, rf_old == 401)

s, *_ = call(PA, "POST", "/api/auth/logout", ck=N)
after_logout = call(PA, "GET", "/api/groups", ck=N)[0]
rf_after = call(PA, "POST", "/api/auth/refresh", ck={"watify_refresh": N.get("watify_refresh", "")})[0]
rec("AU-14", "revocation", "after logout the access token stops working", "logout 200, then 401", f"logout={s} access={after_logout}", s == 200 and after_logout == 401)
rec("AU-17", "revocation", "after logout the refresh token is rejected", "401", rf_after, rf_after == 401)
key_after = call(PA, "GET", "/api/groups", headers={"X-API-Key": KEY}, xrw=False)[0]
rec("AU-21", "api-key", "logout does not kill the API key (it is a separate credential)", "200 if keys are supported", key_after, key_after == 200,
    "regression guard: only meaningful once AU-07 passes")

# ---------------------------------------------------------------- brute force
codes = []
for i in range(8):
    codes.append(call(PA, "POST", "/api/auth/login", {"username": "owner", "password": f"wrong-{i}-pass-xx"})[0])
rec("AU-06", "brute-force", "repeated failed logins are throttled", "401s then 429", codes, 429 in codes)

# ---------------------------------------------------------------- static
login_src = open(f"{ROOT}/frontend/src/app/login/page.tsx", encoding="utf-8").read()
reg_src = open(f"{ROOT}/frontend/src/app/register/page.tsx", encoding="utf-8").read()
fl = re.findall(r"<form\b[^>]*>", login_src)[0]; fr = re.findall(r"<form\b[^>]*>", reg_src)[0]
rec("AU-18", "login-form", "login and register forms never send the password in the URL", 'method="post" on both',
    {"login": 'method="post"' in fl, "register": 'method="post"' in fr}, 'method="post"' in fl and 'method="post"' in fr)
logs = open(LOGA, encoding="utf-8", errors="replace").read()
rec("AU-19", "api-key", "the API key never appears in the log", "0 occurrences", logs.count(KEY), logs.count(KEY) == 0)
ident = open(f"{ROOT}/backend/app/identity.py", encoding="utf-8").read()
rec("AU-20", "api-key", "key comparison is constant-time", "secrets.compare_digest", "compare_digest" in ident, "compare_digest" in ident)

json.dump(RES, open(OUT, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
p = sum(r["result"] == "PASS" for r in RES)
print(f"SUMMARY {LABEL}: {p}/{len(RES)} pass; failing: {[r['id'] for r in RES if r['result']=='FAIL']}", flush=True)
