"""API contract eval: one error shape everywhere, and every status the API returns is declared in its OpenAPI document.

usage: api_contract_eval.py CODE_ROOT SCRATCH OUT_JSON PYTHON      (throwaway backend on port 18971, fake WhatsApp layer)
Weights M=3 S=2 C=1.

AC  every error reply has the same envelope {error, detail, request_id}; a 422 also lists the fields at fault
OA  the OpenAPI document declares the statuses each operation can return, and the shared error schema
"""
import hashlib, http.cookiejar as cj, json, os, re, shutil, sqlite3, subprocess, sys, time, urllib.error, urllib.request

CODE, SCR, OUT, PY = sys.argv[1:5]
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
BACK = os.path.join(CODE, "backend")
LAUNCH = os.path.join(HERE, "..", "_shared", "robust_server.py")
SECRET = hashlib.sha256(b"api-contract-eval").hexdigest()
PW = "Throwaway-" + "Rr4Yt" + "-pass-31"
XHR = {"X-Requested-With": "XMLHttpRequest"}
ORIGIN = "http://localhost:3000"
results, procs = [], []
os.makedirs(SCR, exist_ok=True)


def rec(cid, tier, desc, ok, actual=""):
    r = "PASS" if ok is True else ("PARTIAL" if ok == "partial" else "FAIL")
    results.append(dict(id=cid, tier=tier, desc=desc, result=r, actual=str(actual)[:220]))
    print(f"{cid:6s} {tier} {r:7s} {desc}  | {str(actual)[:120]}", flush=True)


def read(p):
    try:
        return open(p, encoding="utf-8", errors="replace").read()
    except Exception:
        return ""


class Inst:
    """A backend on a throwaway database. kind 'fake' = this code with the fake WhatsApp layer, 'plain' = plain uvicorn."""

    def __init__(self, tag, port, backend, kind="fake", db=None):
        self.tag, self.port, self.backend, self.kind = tag, port, backend, kind
        self.dir = os.path.join(SCR, tag)
        if db is None:
            shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(os.path.join(self.dir, "flags"), exist_ok=True)
        self.db = db or os.path.join(self.dir, "app.db")
        self.log, self.out, self.wadb = os.path.join(self.dir, "log.txt"), os.path.join(self.dir, "out.txt"), os.path.join(self.dir, "w.db")
        self.p = None

    def start(self, secs=45):
        e = dict(os.environ)
        e.update(WATIFY_APP_DB=self.db, WATIFY_WHATSAPP_DB=self.wadb, WATIFY_LOG_FILE=self.log, WATIFY_APP_SECRET=SECRET, PYTHONIOENCODING="utf-8", WATIFY_SESSION_ENCRYPTION_KEY="")
        if self.kind == "fake":
            e.update(WATIFY_WA_AUTO_CONNECT="false", REAL="0")
            cmd = [PY, "-X", "utf8", LAUNCH, self.backend, str(self.port), os.path.join(self.dir, "sent.jsonl"), os.path.join(self.dir, "flags")]
        else:  # an old release: only the settings it already knew
            cmd = [PY, "-X", "utf8", "-m", "uvicorn", "app.main:app", "--port", str(self.port), "--no-server-header"]
        self.p = subprocess.Popen(cmd, cwd=self.backend, env=e, stdout=open(self.out, "a"), stderr=subprocess.STDOUT)
        procs.append(self.p)
        for _ in range(secs):
            if self.p.poll() is not None:
                return False
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/health", timeout=2).read()
                return True
            except Exception:
                time.sleep(1)
        return False

    def kill(self):
        if self.p and self.p.poll() is None:
            self.p.kill()
            self.p.wait()
        time.sleep(1)

    def logs(self):
        return read(self.log) + "\n" + read(self.out)


class Cl:
    def __init__(self, inst, ip="10.7.0.1"):
        self.i, self.ip, self.jar = inst, ip, cj.CookieJar()

    def call(self, method, path, body=None, headers=None, jar=True, xhr=True):
        op = urllib.request.build_opener(*([urllib.request.HTTPCookieProcessor(self.jar)] if jar else []))
        h = {"Content-Type": "application/json", "X-Forwarded-For": self.ip, **(XHR if xhr else {}), **(headers or {})}
        data = json.dumps(body).encode() if body is not None else None
        try:
            with op.open(urllib.request.Request(f"http://127.0.0.1:{self.i.port}{path}", data=data, method=method, headers=h), timeout=60) as x:
                raw, code, hd = x.read().decode("utf-8", "replace"), x.status, {k.lower(): v for k, v in x.headers.items()}
        except urllib.error.HTTPError as e:
            raw, code, hd = e.read().decode("utf-8", "replace"), e.code, {k.lower(): v for k, v in e.headers.items()}
        except Exception as e:  # noqa: BLE001
            return 0, str(e), {}
        try:
            return code, json.loads(raw), hd
        except Exception:
            return code, raw, hd



M = Inst("main", 18971, BACK)
assert M.start(), read(M.out)[-600:]
c = Cl(M)
c.call("POST", "/api/auth/register", {"username": "apicontract", "password": PW})
c.call("POST", "/api/auth/login", {"username": "apicontract", "password": PW})
gid = c.call("POST", "/api/groups", {"name": "ac-group"})[1].get("id")
c.call("POST", f"/api/groups/{gid}/contacts", {"name": "A", "phone": "+919811100001"})

def _job():
    import datetime as _dt
    when = (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = c.call("POST", "/api/send", {"group_id": gid, "message": "ac", "schedule": when})[1]
    return r.get("id", 0) if isinstance(r, dict) else 0


SAMPLES = {
    "401 no login": lambda: c.call("GET", "/api/groups", jar=False),
    "403 no csrf header": lambda: c.call("POST", "/api/groups", {"name": "x"}, xhr=False),
    "404 group": lambda: c.call("GET", "/api/groups/999999"),
    "404 job": lambda: c.call("GET", "/api/jobs/999999"),
    "404 contact": lambda: c.call("DELETE", f"/api/groups/{gid}/contacts/999999"),
    "404 unknown path": lambda: c.call("GET", "/api/nothing-here"),
    "405 wrong method": lambda: c.call("PUT", "/api/health"),
    "409 duplicate group": lambda: c.call("POST", "/api/groups", {"name": "ac-group"}),
    "409 duplicate contact": lambda: c.call("POST", f"/api/groups/{gid}/contacts", {"name": "A", "phone": "+919811100001"}),
    "409 approve a job that is not held": lambda: c.call("POST", f"/api/jobs/{_job()}/approve"),
    "422 empty name": lambda: c.call("POST", "/api/groups", {"name": ""}),
    "422 wrong type": lambda: c.call("POST", "/api/send", {"group_id": "abc", "message": 5}),
    "422 bad phone": lambda: c.call("POST", f"/api/groups/{gid}/contacts", {"name": "B", "phone": "12"}),
    "422 not json": lambda: c.call("POST", "/api/groups", None),
}
got = {k: f() for k, f in SAMPLES.items()}
shapes = {}
for k, (st, body, hd) in got.items():
    shapes[k] = (st, tuple(sorted(body.keys())) if isinstance(body, dict) else type(body).__name__)
need = {"error", "detail", "request_id"}
bad = {k: v for k, v in shapes.items() if not (isinstance(v[1], tuple) and need <= set(v[1]))}
rec("AC-01", "M", "every error reply (401, 403, 404, 405, 409, 422) has the same envelope: error, detail, request_id", not bad, f"{len(bad)} of {len(shapes)} differ: {dict(list(bad.items())[:4])}")
codes = {k: (b.get("error") if isinstance(b, dict) else None) for k, (s, b, h) in got.items()}
badc = [k for k, v in codes.items() if not (isinstance(v, str) and re.fullmatch(r"[a-z][a-z0-9_]*", v))]
rec("AC-02", "S", "the `error` value is always a short machine code (lower-case words with underscores), never a sentence or a number", not badc, badc or "all codes")
dets = [k for k, (s, b, h) in got.items() if not (isinstance(b, dict) and isinstance(b.get("detail"), str) and b["detail"])]
rec("AC-03", "S", "`detail` is always a plain text sentence a person or a bot can show", not dets, dets or "all text")
v = [got[k] for k in got if k.startswith("422")]
fields_ok = all(isinstance(b, dict) and b.get("error") == "validation_error" and isinstance(b.get("fields"), list) and b["fields"]
                and all({"field", "message"} <= set(x) for x in b["fields"]) for s, b, h in v[:3])
rec("AC-04", "M", "a 422 says `validation_error` and lists which fields are wrong, each with a message", fields_ok, str(v[0][1])[:200] if v else "")
rids = [k for k, (s, b, h) in got.items() if not (isinstance(b, dict) and b.get("request_id") and b.get("request_id") == h.get("x-request-id"))]
rec("AC-05", "C", "the request id in the body matches the X-Request-ID header", not rids, rids or "all match")
nf = got["404 unknown path"]
rec("AC-06", "S", "an unknown /api path and a wrong method answer in the same JSON envelope, not plain text", isinstance(nf[1], dict) and isinstance(got["405 wrong method"][1], dict), (nf[0], got["405 wrong method"][0]))
c2 = Cl(M, ip="10.7.0.9")
lock = None
for _ in range(14):
    lock = c2.call("POST", "/api/auth/login", {"username": "apicontract", "password": "wrong-password-xx"})
    if lock[0] == 429:
        break
b429 = lock[1] if lock and lock[0] == 429 and isinstance(lock[1], dict) else {}
rec("AC-07", "S", "the lock-out reply (429) uses the same envelope and says how long to wait", need <= set(b429) and ("retry_after" in b429 or "retry_after" in str(b429)), (lock[0], sorted(b429)))

# ---------------------------------------------------------------- OA: the OpenAPI document
spec = c.call("GET", "/api/openapi.json")[1]
comps = spec.get("components", {}).get("schemas", {}) if isinstance(spec, dict) else {}
rec("OA-01", "S", "the document defines one shared error schema with error, detail and request_id", "ApiError" in comps and need <= set(comps["ApiError"].get("properties", {})), sorted(comps.get("ApiError", {}).get("properties", {})))
skip = ("/api/wa/connect", "/api/wa/disconnect", "/api/wa/unlink", "/api/auth/logout", "/api/auth/register", "/api/auth/login", "/api/auth/refresh", "/api/auth/profile")
undeclared, seen, declared_bad = [], 0, []
c3 = Cl(M, ip="10.7.0.77")
c3.call("POST", "/api/auth/login", {"username": "apicontract", "password": PW})
for path, ops in spec.get("paths", {}).items():
    if path in skip:
        continue
    for m, op in ops.items():
        if m not in ("get", "post", "put", "patch", "delete"):
            continue
        url = re.sub(r"\{[^}]+\}", "999999", path)
        st, body, hd = c3.call(m.upper(), url, body={} if m in ("post", "patch", "put") else None)
        seen += 1
        if str(st) not in op.get("responses", {}) and "default" not in op.get("responses", {}):
            undeclared.append((m.upper(), path, st))
rec("OA-02", "M", "every status the API actually returns when probed with an empty or unknown request is declared for that operation", not undeclared, f"{len(undeclared)} of {seen} operations: {undeclared[:5]}")
noerr = []
for path, ops in spec.get("paths", {}).items():
    for m, op in ops.items():
        if m not in ("get", "post", "put", "patch", "delete"):
            continue
        for code, r in op.get("responses", {}).items():
            if code.startswith(("4", "5")):
                ref = json.dumps(r.get("content", {}))
                if "ApiError" not in ref:
                    noerr.append((m.upper(), path, code))
rec("OA-03", "S", "each declared 4xx/5xx response points at the shared error schema (not the framework's own)", not noerr, f"{len(noerr)}: {noerr[:4]}")
auth_ops = [(m, p) for p, ops in spec.get("paths", {}).items() for m, op in ops.items() if m in ("get", "post", "put", "patch", "delete")
            and p not in ("/api/health", "/api/ready", "/api/auth/login", "/api/auth/register", "/api/auth/refresh", "/api/auth/logout", "/api/auth/me")]
miss401 = [(m, p) for m, p in auth_ops if "401" not in spec["paths"][p][m].get("responses", {})]
rec("OA-04", "S", "every operation that needs a sign-in or key declares 401", not miss401, f"{len(miss401)} missing: {miss401[:4]}")

kr = c.call("POST", "/api/keys", {"name": "reader", "scopes": ["groups:read"], "password": PW})[1]
sec = kr.get("secret", "") if isinstance(kr, dict) else ""
st_k, js_k, _ = Cl(M, ip="10.7.0.55").call("GET", "/api/openapi.json", headers={"X-API-Key": sec}, jar=False)
st_n, _, _ = Cl(M, ip="10.7.0.56").call("GET", "/api/openapi.json", jar=False)
rec("OA-05", "S", "a bot can read the API description with its own key (no browser login), and nobody without a key or login can", bool(sec) and st_k == 200 and isinstance(js_k, dict) and "paths" in js_k and st_n == 401, f"key {st_k}, none {st_n}")

for p in procs:
    if p.poll() is None:
        p.kill()
w = {"M": 3, "S": 2, "C": 1}
pts = {"PASS": 1, "PARTIAL": 0.5, "FAIL": 0}
tot = sum(w[r["tier"]] for r in results)
got_ = sum(w[r["tier"]] * pts[r["result"]] for r in results)
mf = [r["id"] for r in results if r["tier"] == "M" and r["result"] != "PASS"]
print(f"\n{sum(r['result']=='PASS' for r in results)}/{len(results)} pass, weighted {round(100*got_/tot)}%, must-fails {mf}")
json.dump(dict(results=results, weighted=round(100 * got_ / tot, 1)), open(OUT, "w"), indent=1)
