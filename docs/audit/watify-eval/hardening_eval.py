"""Hardening eval: dependency advisories, security headers, cookies, CORS, error
bodies, the retired env key, and the nginx/uvicorn launch settings.

usage: hardening_eval.py TREE BACKEND_PORT KEY_PORT FRONT_URL AUDIT_DIR OUT_JSON
  TREE      the code under test (contains backend/app, frontend, install)
  BACKEND_PORT  throwaway backend (plain)           KEY_PORT  one started with the retired WATIFY_API_KEY set
  FRONT_URL     throwaway `next start` or ''        AUDIT_DIR holds npm_prod.json npm_all.json pip.json lockcheck.txt
Weights M=3 S=2 C=1; PASS=1 PARTIAL=.5 FAIL=0. Nothing is sent to WhatsApp.
"""
import asyncio, http.cookiejar as cj, json, os, re, sys, urllib.error, urllib.request

tree, bport, kport, front, audit, out = sys.argv[1:7]
results = []


def rec(cid, tier, desc, ok, actual=""):
    r = "PASS" if ok is True else ("PARTIAL" if ok == "partial" else "FAIL")
    results.append(dict(id=cid, tier=tier, desc=desc, result=r, actual=str(actual)[:220]))
    print(f"{cid:5s} {tier} {r:7s} {desc}  | {str(actual)[:110]}", flush=True)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def http(base, method, path, body=None, headers=None, jar=None):
    ops = [NoRedirect()] + ([urllib.request.HTTPCookieProcessor(jar)] if jar is not None else [])
    op = urllib.request.build_opener(*ops)
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    h = {"Content-Type": "application/json", **(headers or {})}
    try:
        with op.open(urllib.request.Request(base + path, data=data, method=method, headers=h), timeout=40) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read().decode("utf-8", "replace"), r.headers
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read().decode("utf-8", "replace"), e.headers


B = f"http://127.0.0.1:{bport}"
XHR = {"X-Requested-With": "XMLHttpRequest"}
PW = "Throwaway-" + "x9Qm2" + "-pass-77"
jar = cj.CookieJar()

# ---------------------------------------------------------------- backend
http(B, "POST", "/api/auth/register", {"username": "hardener", "password": PW}, XHR, jar)
st, h_login, _, raw_login = http(B, "POST", "/api/auth/login", {"username": "hardener", "password": PW}, XHR, jar)
cookies = raw_login.get_all("Set-Cookie") or []
sess = next((c for c in cookies if c.startswith("watify_session=")), "")
refr = next((c for c in cookies if c.startswith("watify_refresh=")), "")

_kb = http(B, "POST", "/api/keys", {"name": "q", "scopes": ["groups:read"], "expires_in_days": 1, "password": PW}, XHR, jar)[2]
KEY_SECRET = (json.loads(_kb) if _kb.startswith("{") else {}).get("secret", "")
st, h_ok, _, _ = http(B, "GET", "/api/health")
rec("B-01", "M", "API responses carry X-Content-Type-Options: nosniff", h_ok.get("x-content-type-options", "").lower() == "nosniff", h_ok.get("x-content-type-options"))
frame_ok = h_ok.get("x-frame-options", "").upper() in ("DENY", "SAMEORIGIN") or "frame-ancestors" in h_ok.get("content-security-policy", "")
rec("B-02", "M", "API responses cannot be framed (X-Frame-Options or CSP frame-ancestors)", frame_ok, h_ok.get("x-frame-options"))
rp = h_ok.get("referrer-policy", "")
rec("B-03", "S", "API responses set a safe Referrer-Policy", bool(rp) and "unsafe" not in rp, rp)
rec("B-04", "S", "API responses set a Permissions-Policy", bool(h_ok.get("permissions-policy")), h_ok.get("permissions-policy", "")[:60])
need = ("x-content-type-options", "x-frame-options")
errs = {
    "401": http(B, "GET", "/api/groups")[1],
    "404": http(B, "GET", "/api/no-such-thing", None, None, jar)[1],
    "422": http(B, "POST", "/api/groups", b"{not json", XHR, jar)[1],
}
missing = [f"{c}:{n}" for c, hh in errs.items() for n in need if n not in hh]
rec("B-05", "S", "the same headers are on error responses (401, 404, 422)", not missing, missing or "all present")
st, hg, _, _ = http(B, "GET", "/api/groups", None, None, jar)
rec("B-06", "S", "logged-in JSON is not cacheable (Cache-Control: no-store)", "no-store" in hg.get("cache-control", ""), hg.get("cache-control"))
rec("B-07", "C", "the backend does not send HSTS itself over plain http (nginx owns it)", "strict-transport-security" not in h_ok, h_ok.get("strict-transport-security"))
d1 = http(B, "GET", "/api/docs")[0]
d2 = http(B, "GET", "/api/openapi.json")[0]
rec("B-08", "C", "API docs and schema need a login", d1 == 401 and d2 == 401, f"{d1} {d2}")

rec("C-01", "M", "session cookie is HttpOnly and SameSite=Lax", "httponly" in sess.lower() and "samesite=lax" in sess.lower(), sess.split(";", 1)[1] if ";" in sess else sess)
rec("C-02", "M", "refresh cookie is HttpOnly and SameSite", "httponly" in refr.lower() and bool(re.search(r"samesite=(lax|strict)", refr.lower())), refr.split(";", 1)[1] if ";" in refr else refr)
rec("C-06", "S", "cookies are host-only (no Domain attribute)", bool(sess) and "domain=" not in (sess + refr).lower(), "")
j2 = cj.CookieJar()
st, _, _, rr = http(B, "POST", "/api/auth/login", {"username": "hardener", "password": PW}, {**XHR, "X-Forwarded-Proto": "https"}, j2)
sec = [c for c in (rr.get_all("Set-Cookie") or []) if c.startswith("watify_")]
rec("C-03", "M", "cookies get Secure when the proxy says the visitor used https", bool(sec) and all("secure" in c.lower() for c in sec), f"{st} {len(sec)} cookies")

# C-04: the real uvicorn proxy-header middleware, a client-less (unix socket) peer, and the flags install.sh launches with
install = open(os.path.join(tree, "install", "install.sh"), encoding="utf-8", errors="replace").read()
exec_line = next((l for l in install.splitlines() if l.startswith("ExecStart=") and "uvicorn" in l), "")
m = re.search(r"--forwarded-allow-ips[= ]'?([^' ]+)'?", exec_line)
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware  # noqa: E402

seen = {}


async def _probe(scope, receive, send):
    seen["scheme"], seen["client"] = scope["scheme"], scope.get("client")


async def _run(trusted):
    mw = ProxyHeadersMiddleware(_probe, trusted_hosts=trusted)
    await mw({"type": "http", "scheme": "http", "client": None,
              "headers": [(b"x-forwarded-proto", b"https"), (b"x-forwarded-for", b"203.0.113.9")]}, None, None)


asyncio.run(_run(m.group(1) if m else "127.0.0.1"))
rec("C-04", "M", "behind nginx on a unix socket, uvicorn honours X-Forwarded-Proto/For (so cookies are Secure and clients are told apart)", seen.get("scheme") == "https" and seen.get("client") and seen["client"][0] == "203.0.113.9", f"flags={m.group(1) if m else 'default'} -> {seen}")

ALLOWED = "http://localhost:3000"
evil = http(B, "GET", "/api/health", None, {"Origin": "https://evil.example"})[1]
pre_evil = http(B, "OPTIONS", "/api/groups", None, {"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})[1]
rec("O-01", "M", "a foreign website gets no CORS permission (simple and preflight)", "access-control-allow-origin" not in evil and "access-control-allow-origin" not in pre_evil, f"{evil.get('access-control-allow-origin')} {pre_evil.get('access-control-allow-origin')}")
good = http(B, "GET", "/api/health", None, {"Origin": ALLOWED})[1]
rec("O-02", "M", "the app's own origin is allowed, exactly, with credentials", good.get("access-control-allow-origin") == ALLOWED and good.get("access-control-allow-credentials") == "true", good.get("access-control-allow-origin"))
nul = http(B, "GET", "/api/health", None, {"Origin": "null"})[1]
rec("O-03", "S", "Origin: null is refused", "access-control-allow-origin" not in nul, nul.get("access-control-allow-origin"))
pre_h = http(B, "OPTIONS", "/api/groups", None, {"Origin": ALLOWED, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-evil-header"})[1]
ach = pre_h.get("access-control-allow-headers", "")
rec("O-04", "S", "preflight does not accept arbitrary request headers", "x-evil-header" not in ach.lower() and ach.strip() != "*", ach)
pre_m = http(B, "OPTIONS", "/api/groups", None, {"Origin": ALLOWED, "Access-Control-Request-Method": "TRACE"})
rec("O-05", "C", "preflight does not accept unusual methods (TRACE)", pre_m[0] >= 400 or "trace" not in pre_m[1].get("access-control-allow-methods", "").lower(), pre_m[0])

st, _, body, _ = http(B, "GET", "/api/no-such-thing", None, None, jar)
leak = re.compile(r"Traceback|File \"|\.py|[A-Za-z]:\\\\|/home/|/usr/|site-packages")
rec("E-01", "M", "404 body is a short JSON error with no paths", st == 404 and not leak.search(body) and len(body) < 300, body[:90])
st, _, body, _ = http(B, "DELETE", "/api/health", None, XHR, jar)
rec("E-02", "M", "405 body has no paths", st in (404, 405) and not leak.search(body), f"{st} {body[:70]}")
st, _, body, _ = http(B, "POST", "/api/groups", b"{not json", XHR, jar)
rec("E-03", "M", "malformed JSON gives a 4xx with no paths or code", 400 <= st < 500 and not leak.search(body), f"{st} {body[:90]}")
sys.path.insert(0, os.path.join(tree, "backend"))
os.environ.setdefault("WATIFY_APP_DB", os.path.join(os.environ.get("TEMP", "/tmp"), "watify_hard_inproc.db"))
os.environ.setdefault("WATIFY_WHATSAPP_DB", os.path.join(os.environ.get("TEMP", "/tmp"), "watify_hard_inproc_wa.db"))
import logging  # noqa: E402
logging.disable(logging.CRITICAL)
from app import main as appmain  # noqa: E402


class _Req:
    class url:
        path = "/api/x"
    method = "GET"


class Boom(Exception):
    pass


resp = asyncio.run(appmain.unhandled_exception_handler(_Req, Boom("secret C:\\Users\\bob\\app.db password=hunter2")))
bodytxt = resp.body.decode()
rec("E-04", "M", "an unexpected crash returns no message, path or class name", resp.status_code == 500 and "hunter2" not in bodytxt and "Boom" not in bodytxt and not leak.search(bodytxt), bodytxt)
logging.disable(logging.NOTSET)
st1, _, b1, _ = http(B, "POST", "/api/auth/login", {"username": "nobody-here", "password": PW}, XHR)
st2, _, b2, _ = http(B, "POST", "/api/auth/login", {"username": "hardener", "password": PW + "x"}, XHR)
rec("E-05", "S", "login fails the same way for an unknown user and a wrong password", st1 == st2 and re.sub(r',?"request_id":"[^"]*"', "", b1) == re.sub(r',?"request_id":"[^"]*"', "", b2), f"{st1}/{st2} {b1[:50]} | {b2[:50]}")
rec("E-06", "S", "the uvicorn launch hides the Server banner (--no-server-header)", "--no-server-header" in exec_line, exec_line[-90:])
k = {}
secret = KEY_SECRET
qs = [http(B, "GET", f"/api/groups?{n}={secret}")[0] for n in ("api_key", "key", "token")]
hdr = http(B, "GET", "/api/groups", None, {"X-API-Key": secret})[0]
rec("E-07", "S", "an API key in the URL is refused, in the header it works", all(s == 401 for s in qs) and hdr == 200, f"query={qs} header={hdr}")

st, _, _, lo = http(B, "POST", "/api/auth/logout", None, XHR, jar)
gone = [c for c in (lo.get_all("Set-Cookie") or []) if c.startswith("watify_")]
rec("C-05", "S", "logout expires both cookies", len(gone) >= 2 and all(re.search(r"max-age=0|expires=", c.lower()) for c in gone), f"{st} {len(gone)}")

K = f"http://127.0.0.1:{kport}"
OLD = "retired-env-key-" + "7f3a9c1e2b4d"
r1 = http(K, "GET", "/api/groups", None, {"X-API-Key": OLD})[0]
r2 = http(K, "GET", "/api/groups", None, {"Authorization": "Bearer " + OLD})[0]
rec("K-01", "M", "the retired WATIFY_API_KEY env value is not accepted as a key", r1 == 401 and r2 == 401, f"{r1} {r2}")

# ---------------------------------------------------------------- frontend
if front:
    st, fh, fbody, _ = http(front, "GET", "/")
    st2, fh2, _, _ = http(front, "GET", "/login")
    csp = fh.get("content-security-policy", "")
    rec("F-01", "M", "pages carry X-Content-Type-Options: nosniff", fh.get("x-content-type-options", "").lower() == "nosniff" and fh2.get("x-content-type-options", "").lower() == "nosniff", fh.get("x-content-type-options"))
    rec("F-02", "M", "pages cannot be framed", fh.get("x-frame-options", "").upper() in ("DENY", "SAMEORIGIN") or "frame-ancestors" in csp, fh.get("x-frame-options") or csp[:40])
    rec("F-03", "S", "pages set a safe Referrer-Policy", bool(fh.get("referrer-policy")) and "unsafe" not in fh.get("referrer-policy", ""), fh.get("referrer-policy"))
    rec("F-04", "S", "pages set a Permissions-Policy", bool(fh.get("permissions-policy")), fh.get("permissions-policy", "")[:50])
    sp = re.search(r"script-src([^;]*)", csp)
    good_csp = bool(csp) and "object-src 'none'" in csp and "base-uri" in csp and "frame-ancestors" in csp and "default-src" in csp and bool(sp) and " * " not in (sp.group(1) + " ") and "http:" not in sp.group(1)
    rec("F-05", "M", "a Content-Security-Policy limits scripts, objects, base and framing", good_csp, csp[:140] or "none")
    rec("F-06", "S", "no X-Powered-By banner", "x-powered-by" not in fh, fh.get("x-powered-by"))
    st3, _, _, _ = http(front, "GET", "/_next/image?url=%2Fnext.svg&w=64&q=75")
    rec("F-07", "S", "the image optimiser endpoint is not active (the app does not use it)", st3 in (400, 404), st3)
    chunk = re.search(r'/_next/static/chunks/[^"\']+?\.js', fbody)
    sm = http(front, "GET", (chunk.group(0) + ".map") if chunk else "/_next/static/none.js.map")[0]
    rec("F-08", "C", "no source maps are served", sm == 404, sm)
    api_base = "http://localhost:8000"
    rec("F-09", "S", "CSP lets the page reach its own API (connect-src covers the API base)", bool(csp) and re.search(r"connect-src[^;]*('self'|" + re.escape(api_base) + ")", csp) is not None, re.search(r"connect-src[^;]*", csp).group(0) if re.search(r"connect-src[^;]*", csp) else "none")

# ---------------------------------------------------------------- dependencies
def load(n):
    try:
        return json.load(open(os.path.join(audit, n), encoding="utf-8"))
    except Exception:
        return None


def sev_count(d):
    return (d or {}).get("metadata", {}).get("vulnerabilities", {})


npm_prod, npm_all, pip = load("npm_prod.json"), load("npm_all.json"), load("pip.json")
sp_ = sev_count(npm_prod)
rec("D-01", "M", "no critical advisories in the production frontend packages", sp_.get("critical", 99) == 0, sp_)
rec("D-02", "M", "no high advisories in the production frontend packages", sp_.get("high", 99) == 0, sp_)
rec("D-03", "S", "no moderate advisories in the production frontend packages", sp_.get("moderate", 99) == 0, sp_)
sa = sev_count(npm_all)
rec("D-04", "S", "no high or critical advisories in the dev tooling either", sa.get("high", 99) == 0 and sa.get("critical", 99) == 0, sa)
DIRECT = {"apscheduler", "argon2-cffi", "cryptography", "fastapi", "pydantic-settings", "pyjwt", "slowapi", "sqlmodel", "tzlocal", "uvicorn", "wars", "starlette", "pydantic", "anyio", "sqlalchemy"}
bad = {}
for dep in (pip or {}).get("dependencies", []):
    if dep.get("vulns"):
        bad[dep["name"].lower()] = (dep["version"], sorted({v["id"] for v in dep["vulns"]}))
direct_bad = {n: v for n, v in bad.items() if n in DIRECT}
fixable_direct = {n: v for n, v in direct_bad.items()}
rec("D-05", "M", "no known advisories in the packages the backend runs on (web stack, auth, crypto)", pip is not None and not direct_bad, {n: (v[0], len(v[1])) for n, v in direct_bad.items()} or "none")
rec("D-06", "S", "no known advisories in any backend package", pip is not None and not bad, {n: (v[0], len(v[1])) for n, v in bad.items()} or "none")
lc = open(os.path.join(audit, "lockcheck.txt"), encoding="utf-8", errors="replace").read() if os.path.exists(os.path.join(audit, "lockcheck.txt")) else "missing"
rec("D-07", "C", "uv.lock is in step with pyproject.toml", lc.strip().startswith("OK"), lc.strip()[:80])

# ---------------------------------------------------------------- nginx / launch settings
def need_all(*subs):
    return all(s in install for s in subs)


rec("N-01", "S", "nginx hides the headers the backend/Next also set, so each appears once", need_all("proxy_hide_header X-Content-Type-Options", "proxy_hide_header X-Frame-Options", "proxy_hide_header Referrer-Policy", "proxy_hide_header Permissions-Policy"), "")
rec("N-02", "C", "nginx does not send the retired X-XSS-Protection: 1; mode=block", "X-XSS-Protection \"1; mode=block\"" not in install, "")
snippet = install[install.find("watify-proxy.conf <<"):] if "watify-proxy.conf <<" in install else ""
rec("N-03", "M", "nginx overwrites X-Forwarded-For with the visitor address instead of appending a client-supplied list", "proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for" not in snippet and "proxy_set_header X-Forwarded-For" in snippet, "")
rec("N-04", "S", "the Next.js service listens on 127.0.0.1 only", "run start -- -H 127.0.0.1" in install, "")

W_ = {"M": 3, "S": 2, "C": 1}
V = {"PASS": 1, "PARTIAL": .5, "FAIL": 0}
got = sum(W_[r["tier"]] * V[r["result"]] for r in results)
tot = sum(W_[r["tier"]] for r in results)
mf = [r["id"] for r in results if r["tier"] == "M" and r["result"] != "PASS"]
print(f"\n{sum(r['result']=='PASS' for r in results)}/{len(results)} pass, weighted {round(100*got/tot)}%, must-fails {mf}")
json.dump(results, open(out, "w"), indent=1)
