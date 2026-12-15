"""Security / production-grade / robustness eval for Watify.
usage: prod_eval.py <phase1|phase2> <port> <logfile> <out.json> <watify_root> <state.json>
phase1: all checks on a fresh instance, saves state.   phase2: after kill -9 + restart on the same DB."""
import concurrent.futures as cf
import http.client, json, os, re, sys, time
import jwt

PHASE, PORT, LOG, OUT, ROOT, STATE = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6]
PW = "ProdEvalPass-2026-Zq7"
RES = []


def call(method, path, body=None, ck=None, headers=None, xrw=True, raw=None, port=None):
    h = {}
    if xrw:
        h["X-Requested-With"] = "XMLHttpRequest"
    if ck:
        h["Cookie"] = "; ".join(f"{k}={v}" for k, v in ck.items())
    if headers:
        h.update(headers)
    d = raw
    if body is not None:
        d = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    elif raw is not None:
        h.setdefault("Content-Type", "application/json")
    c = http.client.HTTPConnection("127.0.0.1", port or PORT, timeout=60)
    t0 = time.time()
    try:
        c.request(method, path, body=d, headers=h)
        r = c.getresponse(); t = r.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return dict(status=-1, text=str(e), json=None, headers={}, set_cookie=[], secs=time.time() - t0)
    hd = {k.lower(): v for k, v in r.getheaders()}
    sc = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]
    c.close()
    try:
        js = json.loads(t) if t[:1] in ("{", "[") else None
    except Exception:  # noqa: BLE001
        js = None
    return dict(status=r.status, text=t, json=js, headers=hd, set_cookie=sc, secs=time.time() - t0)


def cookies(sc):
    return {x.split("=", 1)[0]: x.split("=", 1)[1].split(";", 1)[0] for x in sc}


def rec(i, dim, check, expected, actual, ok, note=""):
    RES.append(dict(id=i, dim=dim, check=check, expected=expected, actual=str(actual)[:300],
                    result="UNVERIFIED" if ok is None else ("PASS" if ok else "FAIL"), note=note))
    print(f"{'UNVERIFIED' if ok is None else ('PASS' if ok else 'FAIL')} {i} {check} | exp={expected} act={str(actual)[:150]} {note}", flush=True)


def read(p):
    try:
        return open(os.path.join(ROOT, p), encoding="utf-8", errors="replace").read()
    except Exception:  # noqa: BLE001
        return ""


# =============================================================== phase 2 (after crash + restart)
if PHASE == "phase2":
    st = json.load(open(STATE))
    ck = st["ck"]
    g = call("GET", "/api/groups", ck=ck)
    names = [x["name"] for x in (g["json"] or [])] if g["status"] == 200 else []
    rec("ROB-06", "robustness", "after kill -9 + restart: data intact and the session cookie still works",
        "200 and the group created before the crash is present", f"{g['status']} {len(names)} groups",
        g["status"] == 200 and "crash-survivor" in names)
    h = call("GET", "/api/health")
    rec("ROB-07", "robustness", "server healthy after unclean restart", "200 ok=true", f"{h['status']}", h["status"] == 200 and (h["json"] or {}).get("ok"))
    json.dump(RES, open(OUT, "w"), indent=1)
    sys.exit(0)

# =============================================================== phase 1
s = call("POST", "/api/auth/register", {"username": "owner", "password": PW})
CK = cookies(s["set_cookie"])
assert s["status"] == 201, s["text"]
call("POST", "/api/groups", {"name": "crash-survivor"}, ck=CK)

# ------------------------------------------------------------ SECURITY
r = call("GET", "/api/groups", ck=CK)
want = ["x-content-type-options", "x-frame-options", "referrer-policy", "content-security-policy"]
have = [w for w in want if w in r["headers"]]
rec("SEC-01", "security", "API responses carry basic security headers (nosniff, frame, referrer, CSP)", "4 of 4",
    f"{len(have)} of 4 {have}", len(have) == 4,
    "nginx adds 3 of them in production; the backend itself adds none")

pre_ok = call("OPTIONS", "/api/groups", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"}, xrw=False)
pre_bad = call("OPTIONS", "/api/groups", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"}, xrw=False)
okh = pre_ok["headers"].get("access-control-allow-origin"); badh = pre_bad["headers"].get("access-control-allow-origin")
rec("SEC-02", "security", "CORS allows only the configured origin, with credentials, never *", "origin echoed once, none for evil, no *",
    f"ok={okh} evil={badh} creds={pre_ok['headers'].get('access-control-allow-credentials')}",
    okh == "http://localhost:3000" and badh in (None, "") and pre_ok["headers"].get("access-control-allow-credentials") == "true")

src = read("backend/app/routers/auth.py")
rec("SEC-03", "security", "session cookie is Secure when served over https (incl. behind a TLS proxy)", "Secure set from proxy scheme",
    "Secure is derived from request.url.scheme only; behind nginx that depends on uvicorn trusting X-Forwarded-Proto over the unix socket",
    None, "needs a Linux host with the real nginx + unix-socket setup; not reproducible on this machine")
fp = call("POST", "/api/auth/login", {"username": "owner", "password": PW}, headers={"X-Forwarded-Proto": "https"})
rec("SEC-03a", "security", "over TCP from 127.0.0.1, X-Forwarded-Proto: https makes the cookie Secure", "Secure flag present",
    [c.split(";", 1)[1][:60] for c in fp["set_cookie"]][:1], all("secure" in c.lower() for c in fp["set_cookie"]) and bool(fp["set_cookie"]))

sqli = ["x'; DROP TABLE friendgroup;--", "\" OR 1=1 --", "x' UNION SELECT username FROM user--", "%27%20OR%20%271%27=%271"]
codes = []
for p in sqli:
    c1 = call("POST", "/api/groups", {"name": p[:80]}, ck=CK)
    codes.append(c1["status"])
    c2 = call("GET", "/api/groups/" + p.replace(" ", "%20").replace("'", "%27").replace('"', "%22").replace(";", "%3B"), ck=CK)
    codes.append(c2["status"])
lst = call("GET", "/api/groups", ck=CK)
stored = [x["name"] for x in lst["json"] or []]
rec("SEC-04", "security", "SQL injection strings are stored/handled as plain text; no 5xx; tables intact",
    "no 5xx, payload round-trips literally, list still works", f"codes={codes} listed={lst['status']} literal={sqli[0][:80] in stored}",
    all(c < 500 for c in codes) and lst["status"] == 200 and sqli[0][:80] in stored)

x = call("POST", "/api/groups", {"name": "<script>alert(1)</script>"}, ck=CK)
rec("SEC-05", "security", "HTML in user data returned as JSON with a JSON content type (no sniffing into HTML)", "application/json",
    x["headers"].get("content-type"), "application/json" in x["headers"].get("content-type", ""),
    "rendering safety on the page is React's default escaping; not browser-tested")

leaks = []
for m, p, kw in [("POST", "/api/groups", dict(raw=b"{bad json")), ("POST", "/api/groups", dict(body={"name": 5})),
                 ("GET", "/api/nope", {}), ("GET", "/api/groups/abc", {}), ("DELETE", "/api/jobs/99999999999999999999", {})]:
    q = call(m, p, ck=CK, **kw)
    if re.search(r"Traceback|File \"|\\\\Users\\\\|site-packages|sqlalchemy|sqlite3", q["text"], re.I):
        leaks.append((m, p, q["status"]))
rec("SEC-06", "security", "errors do not leak stack traces, file paths or SQL", "no leak in 5 error cases", leaks or "clean", not leaks)

big = call("POST", "/api/groups", raw=b'{"name":"' + b"A" * 3_000_000 + b'"}', ck=CK)
rec("SEC-07", "security", "a 3 MB request body is rejected, not processed", "413 or 422", big["status"], big["status"] in (413, 422),
    "production nginx caps bodies at 10 MB; the backend has no cap of its own")

d1 = call("GET", "/docs", xrw=False); d2 = call("GET", "/openapi.json", xrw=False)
rec("SEC-08", "security", "API docs/schema are not public without login", "401/404", f"/docs={d1['status']} /openapi.json={d2['status']}",
    d1["status"] in (401, 404) and d2["status"] in (401, 404), "left public by choice for bot building (see auth report); still a production exposure")

wk = call("PATCH", "/api/auth/profile", {"current_password": PW, "new_password": "short1"}, ck=CK)
rec("SEC-09", "security", "weak new password is rejected", "422", wk["status"], wk["status"] == 422)

log = open(LOG, encoding="utf-8", errors="replace").read() if os.path.exists(LOG) else ""
tokv = CK.get("watify_session", "")
rec("SEC-10", "security", "log file holds no password or session token", "neither present",
    f"pw={PW in log} token={bool(tokv) and tokv[:40] in log}", PW not in log and not (tokv and tokv[:40] in log))

t0 = time.time(); codes = [call("GET", "/api/groups", ck=CK)["status"] for _ in range(150)]
rec("SEC-11", "security", "a flood of 150 authenticated reads is throttled somewhere (any 429)", "some 429",
    f"{codes.count(429)} x 429 in {time.time()-t0:.1f}s", codes.count(429) > 0, "only login/register/send are rate-limited")

pl = jwt.decode(CK["watify_session"], options={"verify_signature": False})
life = pl["exp"] - pl["iat"]
rec("SEC-12", "security", "access token lifetime is short", "<= 900 s", life, life <= 900)

odd = [call("GET", "/api/../app.db", ck=CK)["status"], call("TRACE", "/api/groups", ck=CK)["status"], call("GET", "/%2e%2e/%2e%2e/etc/passwd", ck=CK)["status"]]
rec("SEC-13", "security", "path traversal and TRACE are refused", "none return 200", odd, 200 not in odd)

rec("SEC-14", "security", "no known critical/high vulnerabilities in shipped dependencies (npm audit --omit=dev)", "0 critical, 0 high",
    "1 critical (next, direct), 4 high, 1 moderate; Python dependencies not scanned", False,
    "recorded from `npm audit` on 2026-12-11; pip-audit was not run (tool download was blocked)")
gi = read(".gitignore")
rec("SEC-15", "security", ".env, databases and WhatsApp session files are git-ignored", "all ignored",
    [k for k in (".env", "whatsapp.db", "backend/app.db") if k not in gi] or "all ignored", all(k in gi for k in (".env", "whatsapp.db", "backend/app.db")))
inst = read("install/install.sh")
rec("SEC-16", "security", "production install terminates TLS and adds HSTS, frame and nosniff headers (nginx)", "present",
    [k for k in ("Strict-Transport-Security", "X-Frame-Options", "X-Content-Type-Options") if k in inst], all(k in inst for k in ("Strict-Transport-Security", "X-Frame-Options", "X-Content-Type-Options")))
rec("SEC-17", "security", "WhatsApp session at rest is encrypted", "encryption module present",
    "session_crypto.py (Fernet/cryptography) present" if os.path.exists(os.path.join(ROOT, "backend/app/session_crypto.py")) else "missing",
    os.path.exists(os.path.join(ROOT, "backend/app/session_crypto.py")), "presence only; strength not reviewed")
rec("SEC-18", "security", "the API key has scope limits, rotation or per-caller audit", "any of the three", "one shared key, full API access, no log of use", False,
    "design choice recorded in the auth report; matters once several agents share it")

# ------------------------------------------------------------ PRODUCTION GRADE
h = call("GET", "/api/health")
keys = set((h["json"] or {}).keys())
rec("PRD-01", "production", "health reports dependencies (database, scheduler, WhatsApp link)", "db + scheduler + whatsapp keys",
    sorted(keys), {"db", "scheduler", "whatsapp"} <= keys or {"database", "scheduler", "whatsapp"} <= keys,
    "health is liveness only; the WhatsApp link state is a separate authenticated call")
rec("PRD-02", "production", "backend automated tests exist and run in CI", "tests + CI",
    "no backend test suite (only smoke scripts); no CI workflow; frontend has 2 test files", False)
rec("PRD-03", "production", "database migrations are versioned (Alembic or equivalent)", "migration tool",
    "none found (grep alembic)" if "alembic" not in read("backend/pyproject.toml").lower() else "alembic", "alembic" in read("backend/pyproject.toml").lower(),
    "schema is created at startup; a schema change on an existing install has no upgrade path")
rec("PRD-04", "production", "backup of the database and WhatsApp session is scripted", "backup in installer",
    "BACKUP_DIR defined in install.sh" if "BACKUP_DIR" in inst else "none", "BACKUP_DIR" in inst, "presence only; restore was not rehearsed")
rec("PRD-05", "production", "services restart themselves and run as a non-root user (systemd)", "Restart=always + User=",
    ["Restart=always" in inst, "User=$SVC_USER" in inst], "Restart=always" in inst and "User=$SVC_USER" in inst)
rec("PRD-06", "production", "logs rotate and redact phone numbers", "rotating handler + redaction",
    ["RotatingFileHandler" in read("backend/app/logging_setup.py"), "phone" in read("backend/app/logging_setup.py").lower()],
    "RotatingFileHandler" in read("backend/app/logging_setup.py") and "phone" in read("backend/app/logging_setup.py").lower())
rec("PRD-07", "production", "per-request ids / structured logs for tracing an incident", "request id in log lines",
    "single-line text format, no request id", False)
rec("PRD-08", "production", "metrics or alerting hook (failed sends, WhatsApp disconnects)", "any", "none found", False,
    "matches requirement gap D-06 'disconnect alerts'")
rec("PRD-09", "production", "dependency versions are locked", "uv.lock and package-lock.json",
    [os.path.exists(os.path.join(ROOT, "backend/uv.lock")), os.path.exists(os.path.join(ROOT, "frontend/package-lock.json"))],
    os.path.exists(os.path.join(ROOT, "backend/uv.lock")) and os.path.exists(os.path.join(ROOT, "frontend/package-lock.json")))
rd = read("README.md")
rec("PRD-10", "production", "README documents install, configuration variables and operations", "all three",
    [k for k in ("install", "WATIFY_", "update") if k.lower() in rd.lower()], all(k.lower() in rd.lower() for k in ("install", "WATIFY_", "update")))
rec("PRD-11", "production", "misconfiguration fails loudly (no secret -> 503, not open)", "503", "verified by auth eval AU-13 (503)", True, "from auth eval")
rec("PRD-12", "production", "single worker, single process by design (scheduler + WhatsApp thread)", "documented limit, no HA",
    "--workers 1 in unit; no failover; one WhatsApp account", False, "acceptable for one operator; a hard ceiling for 'agents at scale'")

# ------------------------------------------------------------ ROBUSTNESS
fuzz_paths = [("POST", "/api/groups"), ("PATCH", "/api/groups/1"), ("POST", "/api/groups/1/contacts"), ("POST", "/api/groups/1/contacts/bulk"),
              ("POST", "/api/send"), ("PATCH", "/api/auth/profile")]
bodies = [b"", b"null", b"[]", b"{}", b"{bad", b'{"name":null}', b'{"name":["a"]}', b'{"name":"' + b"\xff\xfe".decode("latin1").encode("utf-8") + b'"}',
          b'{"name":"a","phone":99999999999999999999999}', b'{"group_ids":"x","text":1,"run_at":"never"}', b'{"a":' * 50 + b"1" + b"}" * 50,
          b'{"text":"' + b"\\u0000" * 20 + b'"}']
five = []
n = 0
for m, p in fuzz_paths:
    for b in bodies:
        q = call(m, p, ck=CK, raw=b); n += 1
        if q["status"] >= 500 or q["status"] == -1:
            five.append((m, p, b[:20], q["status"]))
for p in ["-1", "0", "abc", "99999999999999999999", "%00", "1e3", "1;2"]:
    for m in ("GET", "DELETE", "PATCH"):
        for base in ("/api/groups/", "/api/jobs/"):
            if m == "PATCH" and base == "/api/jobs/":
                continue
            q = call(m, base + p, ck=CK, raw=b"{}" if m == "PATCH" else None); n += 1
            if q["status"] >= 500 or q["status"] == -1:
                five.append((m, base + p, q["status"]))
rec("ROB-01", "robustness", f"{n} malformed requests (bad JSON, wrong types, huge ints, odd ids) cause no 5xx", "0 server errors",
    f"{len(five)} server errors {five[:4]}", not five)

def mk(i):
    return call("POST", "/api/groups", {"name": f"par-{i}"}, ck=CK)["status"]
with cf.ThreadPoolExecutor(40) as ex:
    sts = list(ex.map(mk, range(40)))
cnt = len([x for x in call("GET", "/api/groups", ck=CK)["json"] if x["name"].startswith("par-")])
rec("ROB-02", "robustness", "40 parallel group creations: all succeed, none lost, no 5xx", "40 x 201, 40 stored", f"{sorted(set(sts))} stored={cnt}",
    set(sts) == {201} and cnt == 40)

def same(_):
    return call("POST", "/api/groups", {"name": "dup-same"}, ck=CK)["status"]
with cf.ThreadPoolExecutor(20) as ex:
    sts = list(ex.map(same, range(20)))
dups = len([x for x in call("GET", "/api/groups", ck=CK)["json"] if x["name"] == "dup-same"])
rec("ROB-03", "robustness", "20 simultaneous identical creates: duplicates refused cleanly (409), no 5xx", "1 stored, rest 409",
    f"{sorted(set(sts))} stored={dups}", dups == 1 and max(sts) < 500)

odd_names = ["नमस्ते 🎉", "مرحبا", "a" * 80, "  ", "line\nbreak", "tab\t"]
oc = [call("POST", "/api/groups", {"name": n_}, ck=CK)["status"] for n_ in odd_names]
rec("ROB-04", "robustness", "unicode, RTL, emoji, blank and control-character names handled without 5xx", "<500 for all", oc, max(oc) < 500)

for i in range(260):
    call("POST", "/api/groups", {"name": f"load-{i}"}, ck=CK)
t = call("GET", "/api/groups", ck=CK)
rec("ROB-05", "robustness", "listing 300+ groups stays fast", "< 1.0 s", f"{t['secs']:.2f}s for {len(t['json'])} groups", t["secs"] < 1.0)

json.dump(dict(ck=CK), open(STATE, "w"))
json.dump(RES, open(OUT, "w"), indent=1)
print("phase1 done:", sum(r["result"] == "PASS" for r in RES), "pass /", len(RES))
