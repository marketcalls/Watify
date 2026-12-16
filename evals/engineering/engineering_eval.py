"""Engineering eval: browser cross-origin parity, upgrade from an old database, and repo health.

usage: engineering_eval.py CODE_ROOT SCRATCH OUT_JSON PYTHON OLD_COMMIT
Throwaway backends (ports 18961-18966), fake WhatsApp layer, nothing real is sent. Weights M=3 S=2 C=1.

CX  the browser can read every reply, including the 401/403/429 the gates send (dev runs the site and the API on
    different origins, so a reply without CORS headers looks like a dead server)
UP  a database created by an old release (OLD_COMMIT) opens under the current code with its data intact
EN  repo facts that decide how safely this can be changed and installed (static checks)
LS  lessons from the earlier loops, kept as guards so the same bug cannot come back unseen (static checks, each
    names the loop that found it). When a loop finds a new class of bug, add its guard here.
"""
import hashlib, http.cookiejar as cj, json, os, re, shutil, sqlite3, subprocess, sys, time, urllib.error, urllib.request

CODE, SCR, OUT, PY, OLD_COMMIT = sys.argv[1:6]
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
BACK = os.path.join(CODE, "backend")
LAUNCH = os.path.join(HERE, "..", "_shared", "robust_server.py")
SECRET = hashlib.sha256(b"engineering-eval").hexdigest()
PW = "Throwaway-" + "Qq3Zt" + "-pass-27"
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


# =============================================================== CX: cross-origin parity
M = Inst("main", 18961, BACK)
assert M.start(), read(M.out)[-600:]
c = Cl(M)
org = {"Origin": ORIGIN}
st, body, hd = c.call("GET", "/api/groups", headers=org, jar=False)
rec("CX-01", "M", "a 401 from the sign-in gate carries the CORS headers, so the website can read it (not a network failure)",
    st == 401 and hd.get("access-control-allow-origin") == ORIGIN and hd.get("access-control-allow-credentials") == "true", (st, hd.get("access-control-allow-origin")))
st2, _, hd2 = c.call("OPTIONS", "/api/groups", headers={**org, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type,x-requested-with"}, jar=False, xhr=False)
rec("CX-02", "M", "the browser's pre-flight check is answered with the origin, credentials and methods",
    st2 == 200 and hd2.get("access-control-allow-origin") == ORIGIN and "POST" in hd2.get("access-control-allow-methods", ""), (st2, hd2.get("access-control-allow-origin")))
st3, _, hd3 = c.call("GET", "/api/groups", headers={"Origin": "https://evil.example"}, jar=False)
rec("CX-03", "M", "another website's origin is never allowed (no CORS header, no wildcard) even on a 401",
    st3 == 401 and "access-control-allow-origin" not in hd3, (st3, hd3.get("access-control-allow-origin")))
c.call("POST", "/api/auth/register", {"username": "engowner", "password": PW})
c.call("POST", "/api/auth/login", {"username": "engowner", "password": PW})
s404, _, h404 = c.call("GET", "/api/groups/99999", headers=org)
s422, _, h422 = c.call("POST", "/api/groups", {"bogus": 1}, headers=org)
rec("CX-04", "S", "a 404 and a 422 for a signed-in user also carry the CORS headers",
    s404 == 404 and s422 == 422 and h404.get("access-control-allow-origin") == ORIGIN and h422.get("access-control-allow-origin") == ORIGIN, (s404, s422))
bad = Cl(M, "10.7.0.50")
got429 = None
for _ in range(14):
    s, _, h = bad.call("POST", "/api/auth/login", {"username": "engowner", "password": "wrong-password-1"}, headers=org, jar=False)
    if s == 429:
        got429 = (s, h)
        break
if got429:
    rec("CX-05", "S", "the lock-out reply (429) carries the CORS headers and the wait time",
        got429[1].get("access-control-allow-origin") == ORIGIN and "retry-after" in got429[1], (got429[0], got429[1].get("access-control-allow-origin"), got429[1].get("retry-after")))
else:
    rec("CX-05", "S", "the lock-out reply (429) carries the CORS headers and the wait time", "partial", "no 429 reached in 14 tries")
rec("CX-06", "M", "error replies still carry a request id and the security headers (layer order not broken)",
    bool(hd.get("x-request-id")) and hd.get("x-content-type-options") == "nosniff" and bool(hd.get("x-frame-options")), (hd.get("x-request-id"), hd.get("x-content-type-options")))
rec("CX-07", "M", "the 401 body is readable JSON with an error code the website can act on",
    isinstance(body, dict) and body.get("error") == "auth_required", str(body)[:80])
M.kill()

# =============================================================== UP: upgrade an old database
OLD = os.path.join(SCR, "old_release")
shutil.rmtree(OLD, ignore_errors=True)
os.makedirs(OLD)
arch = subprocess.run(["git", "-C", REPO, "archive", OLD_COMMIT, "backend/app"], capture_output=True)
subprocess.run(["tar", "-x", "-C", OLD], input=arch.stdout)
O = Inst("old", 18962, os.path.join(OLD, "backend"), kind="plain")
made = None
if O.start():
    oc = Cl(O, "10.7.1.1")
    oc.call("POST", "/api/auth/register", {"username": "oldowner", "password": PW})
    oc.call("POST", "/api/auth/login", {"username": "oldowner", "password": PW})
    sg, g, _ = oc.call("POST", "/api/groups", {"name": "Old Bootcamp"})
    if sg == 201:
        sc, _, _ = oc.call("POST", f"/api/groups/{g['id']}/contacts", {"name": "Old Asha", "phone": "+919812300001"})
        made = (g["id"], sc)
    O.kill()
if not made or made[1] not in (200, 201):
    rec("UP-01", "M", "a database from the old release opens under the current code with its data", False, f"could not build the old data: {made} {read(O.out)[-200:]}")
    for cid, t, d in (("UP-02", "S", "new endpoints work on the upgraded data"), ("UP-03", "S", "no errors in the start-up log"), ("UP-04", "C", "a second start on the upgraded database changes nothing")):
        rec(cid, t, d, False, "skipped: no old data")
else:
    shutil.copy(O.db, os.path.join(SCR, "old_copy.db"))
    N = Inst("upg", 18963, BACK, kind="fake")
    shutil.copy(os.path.join(SCR, "old_copy.db"), N.db)
    ok = N.start()
    nc = Cl(N, "10.7.1.2")
    lg_st, _, _ = nc.call("POST", "/api/auth/login", {"username": "oldowner", "password": PW}) if ok else (0, 0, 0)
    gs, groups, _ = nc.call("GET", "/api/groups") if ok else (0, [], {})
    gd, det, _ = nc.call("GET", f"/api/groups/{made[0]}") if ok else (0, {}, {})
    names = [x.get("name") for x in groups] if isinstance(groups, list) else []
    contacts = det.get("contacts", []) if isinstance(det, dict) else []
    rec("UP-01", "M", "a database from the old release opens under the current code: same login works, group and contact are still there",
        ok and lg_st == 200 and "Old Bootcamp" in names and any("Old Asha" == x.get("name") for x in contacts), (ok, lg_st, names, len(contacts)))
    s1, _, _ = nc.call("GET", "/api/jobs/summary") if ok else (0, 0, 0)
    s2, ex, _ = nc.call("GET", "/api/export") if ok else (0, 0, 0)
    s3, _, _ = nc.call("POST", "/api/groups", {"name": "New After Upgrade"}) if ok else (0, 0, 0)
    rec("UP-02", "S", "endpoints added since then work on the upgraded data (summary, export, create)", s1 == 200 and s2 == 200 and s3 == 201, (s1, s2, s3))
    lg = N.logs()
    errs = [l for l in lg.splitlines() if re.search(r"\bERROR\b|Traceback", l)]
    rec("UP-03", "S", "no errors or tracebacks in the start-up log of the upgraded database", ok and not errs, errs[:2])
    N.kill()
    N2 = Inst("upg", 18964, BACK, kind="fake", db=N.db)
    ok2 = N2.start()
    nc2 = Cl(N2, "10.7.1.3")
    nc2.call("POST", "/api/auth/login", {"username": "oldowner", "password": PW})
    _, g2, _ = nc2.call("GET", "/api/groups") if ok2 else (0, [], {})
    n2 = sorted(x.get("name") for x in g2) if isinstance(g2, list) else []
    rec("UP-04", "C", "a second start on the upgraded database keeps everything and adds nothing", ok2 and n2 == ["New After Upgrade", "Old Bootcamp"], n2)
    N2.kill()
    ver = sqlite3.connect(N.db).execute("PRAGMA user_version").fetchone()[0]
    rec("UP-05", "S", "after the upgrade the database records its layout version (PRAGMA user_version is set)", ver >= 1, f"user_version={ver}")
    newer = os.path.join(SCR, "newer.db")
    shutil.copy(N.db, newer)
    con = sqlite3.connect(newer)
    con.execute("PRAGMA user_version = 99")
    con.commit()
    con.close()
    N3 = Inst("newer", 18965, BACK, kind="fake", db=newer)
    started = N3.start(secs=15)
    refused = (not started) and "layout version" in N3.logs()
    N3.kill()
    rec("UP-06", "M", "a database written by a newer release is refused with a clear message, not opened and altered", refused, "refused" if refused else f"started={started}")

# =============================================================== EN: repo health (static)
R = CODE


def f(*p):
    return os.path.join(R, *p)


ci = read(f(".github", "workflows", "ci.yml"))
pyproj = read(f("backend", "pyproject.toml"))
rec("EN-01", "S", "CI runs the audit suites (agent_api, hardening, security, privacy, ...) not only the five smoke scripts",
    bool(re.search(r"evals/|run_\w+_eval|agent_api_eval|hardening_eval|security_eval", ci)), "ci.yml references them" if re.search(r"evals/|run_\w+_eval", ci) else "only smoke scripts")
rec("EN-02", "S", "Python lint or type checks are configured and run in CI (ruff, mypy or pyright)",
    bool(re.search(r"\[tool\.(ruff|mypy|pyright)\]", pyproj)) and bool(re.search(r"ruff|mypy|pyright", ci)), "configured" if re.search(r"ruff|mypy|pyright", ci) else "none")
rec("EN-03", "S", "the frontend linter runs in CI", bool(re.search(r"biome|eslint|npm run lint", ci)), "yes" if re.search(r"biome|eslint|npm run lint", ci) else "type check and tests only")
dbpy = read(f("backend", "app", "db.py"))
rec("EN-04", "S", "the database schema carries a version number, so an upgrade knows where it starts",
    bool(re.search(r"user_version|schema_version|alembic", dbpy)), "versioned" if re.search(r"user_version|schema_version|alembic", dbpy) else "columns are added when missing, no version")
big = []
for root, _, files in os.walk(f("backend", "app")):
    for n in files:
        if n.endswith(".py"):
            k = sum(1 for _ in open(os.path.join(root, n), encoding="utf-8", errors="replace"))
            if k > 800:
                big.append((n, k))
rec("EN-05", "C", "no backend source file is longer than 800 lines", not big, big)
specs = 0
for root, _, files in os.walk(f("frontend", "e2e")):
    for n in files:
        if n.endswith(".spec.ts"):
            specs += len(re.findall(r"^\s*test\(", read(os.path.join(root, n)), re.M))
rec("EN-06", "S", "browser end-to-end tests cover at least five user flows", specs >= 5, f"{specs} test(s)")
ran = [l for l in ci.splitlines() if "install/install.sh" in l and "bash -n" not in l]
rec("EN-07", "S", "the installer is run automatically, not only syntax-checked (a CI job or container run executes install.sh)", bool(ran), "executed" if ran else "CI only runs bash -n on it")
sh_ok = all(subprocess.run(["bash", "-n", f("install", n)], capture_output=True).returncode == 0 for n in ("install.sh", "update.sh"))
rec("EN-08", "M", "install.sh and update.sh have no shell syntax errors", sh_ok, "bash -n")
rec("EN-09", "M", "dependencies are locked and CI installs from the lockfiles",
    os.path.exists(f("backend", "uv.lock")) and os.path.exists(f("frontend", "package-lock.json")) and "--frozen" in ci and "npm ci" in ci, "uv.lock + package-lock.json")
dep = os.path.exists(f(".github", "dependabot.yml")) or os.path.exists(f(".github", "renovate.json")) or bool(re.search(r"schedule:\s*\n\s*-\s*cron", ci))
rec("EN-10", "S", "dependency advisories are checked on a schedule or by a bot, not only when someone pushes", dep, "yes" if dep else "only on push")
tests = [n for root, _, files in os.walk(f("backend")) if ".venv" not in root and "site-packages" not in root for n in files if re.match(r"test_.*\.py$", n)]
rec("EN-11", "C", "backend tests run under a standard runner (pytest)", bool(tests) and "pytest" in ci, f"{len(tests)} test file(s)")
rec("EN-12", "S", "CI fails when the API guide and the routes drift apart", "check_api_docs" in ci, "check_api_docs.py in ci.yml")

# =============================================================== LS: lessons from the earlier loops (guards)
main = read(f("backend", "app", "main.py"))
mw = [m.start() for m in re.finditer(r"app\.add_middleware\(", main)]
cors_at = main.find("CORSMiddleware,", mw[-1]) if mw else -1
rec("LS-01", "M", "[CX loop] CORS is the last (outermost) middleware, so gate replies (401/403/429) stay readable by the website",
    bool(mw) and 0 <= cors_at - mw[-1] < 60, "CORSMiddleware is the last add_middleware" if bool(mw) and 0 <= cors_at - mw[-1] < 60 else "another layer was added after CORS")
rec("LS-02", "M", "[fit loop] a database pool timeout is answered 503 database_busy with Retry-After, never a bare 500, and the pool is not the 5+10 default",
    "PoolTimeoutError" in main and "database_busy" in main and re.search(r"pool_size\s*=\s*(\d+)", dbpy) is not None and int(re.search(r"pool_size\s*=\s*(\d+)", dbpy).group(1)) >= 10,
    "handler + pool_size>=10" if "PoolTimeoutError" in main else "no pool timeout handler")
rec("LS-03", "M", "[CX loop] the database refuses a layout newer than the code (an old release cannot start on a newer database)",
    "found > SCHEMA_VERSION" in dbpy and "RuntimeError" in dbpy, "refusal present" if "found > SCHEMA_VERSION" in dbpy else "missing")
api_ts, guard = read(f("frontend", "src", "lib", "api.ts")), read(f("frontend", "src", "components", "RequireAuth.tsx"))
rec("LS-04", "M", "[UX loop] a dead server is told apart from a signed-out user: network failure -> ApiError(0, UNREACHABLE), and the route guard does not send it to /login",
    "UNREACHABLE" in api_ts and "unreachable" in guard and bool(re.search(r"\[[^\]]*unreachable[^\]]*\]", guard)), "UNREACHABLE + guard deps" if "UNREACHABLE" in api_ts else "missing")
rec("LS-05", "S", "[auth loop] the website renews an expired sign-in once and retries (refresh on 401), so keys and sends do not fail with 'could not create'",
    bool(re.search(r"/auth/refresh", api_ts)) and "renew" in api_ts.lower(), "refresh-on-401 present" if "/auth/refresh" in api_ts else "missing")
css = read(f("frontend", "src", "app", "globals.css"))
rec("LS-06", "S", "[UX loop] dropdowns are readable in both themes (color-scheme set; option colours set for light and dark)",
    css.count("color-scheme") >= 2 and "select option" in css and ".dark select option" in css, "color-scheme + option rules" if "select option" in css else "missing")
rec("LS-07", "S", "[UX loop] every <button> in the pages has an explicit type (a button inside a form must not submit by accident)",
    not [1 for root, _, fs in os.walk(f("frontend", "src")) for n in fs if n.endswith(".tsx") and re.search(r"<button(?![^>]*\btype=)[^>]*>", read(os.path.join(root, n)))],
    "all buttons typed" )
jobs, groups = read(f("backend", "app", "routers", "jobs.py")), read(f("backend", "app", "routers", "groups.py"))
rec("LS-08", "M", "[delivery/agent loops] sends by an API key need an Idempotency-Key and respect a minimum delay; a group with a live job cannot be deleted",
    "idempotency_key_required" in jobs and "delay_too_short" in jobs and "group_has_active_jobs" in groups, "all three guards present")
inst = read(f("install", "install.sh"))
rec("LS-09", "M", "[privacy loop] the installer generates the session encryption key and keeps it on re-runs (a non-technical admin never hand-edits it)",
    "WATIFY_SESSION_ENCRYPTION_KEY" in inst and "SESSION_KEY" in inst and bool(re.search(r"openssl|secrets\.token|urandom|fernet", inst, re.I)), "generated + preserved")
wa_src, models_src, alerts_src = read(f("backend", "app", "whatsapp.py")), read(f("backend", "app", "models.py")), read(f("backend", "app", "alerts.py"))
rec("LS-14", "M", "[compliance loop] a STOP reply reaches the opt-out handler; consent columns carry a database default; alerts run in a thread with a time limit",
    "replies.handle_inbound" in wa_src and 'server_default' in models_src and "threading.Thread" in alerts_src and "timeout" in alerts_src,
    "hooked + defaults + non-blocking alerts" if "replies.handle_inbound" in wa_src else "reply handler not hooked")
jobs_src = read(f("backend", "app", "routers", "jobs.py")); main_src = read(f("backend", "app", "main.py"))
rec("LS-15", "M", "[api loop] errors go through one envelope handler (RequestValidationError and HTTPException) and the OpenAPI document declares them",
    "validation_exception_handler" in main_src and "_declare_errors" in main_src and "ApiError" in main_src,
    "envelope + declared errors" if "_declare_errors" in main_src else "error envelope handlers missing")
rec("LS-16", "S", "[send-guard loop] a website send repeated inside the window returns the first job, and the window is a setting",
    "Idempotent-Replay" in jobs_src and "duplicate_send_window_s" in jobs_src, "guard present" if "duplicate_send_window_s" in jobs_src else "guard missing")
rec("LS-17", "S", "[pytest] backend tests exist, pytest is a dev dependency and CI runs it; production installs skip dev packages",
    os.path.isdir(f("backend", "tests")) and "pytest" in read(f("backend", "pyproject.toml")) and "pytest" in ci and "--no-dev" in read(f("install", "install.sh")), "tests + CI + --no-dev")
# no secrets or personal paths in the tracked tree (the pushes were scanned by hand each time; this does it every run)
pat = re.compile("(" + "|".join([r"gh[op]" + "_[A-Za-z0-9]{20,}", r"\bwfy" + "_[A-Za-z0-9]{20,}", "ey" + r"J[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}", "Users" + r"[/\\]mar" + "ke" + r"[/\\]", "kalaiv" + "ani@"]) + ")")
leaks = []
for root, dirs, fs in os.walk(CODE):
    dirs[:] = [d for d in dirs if d not in (".git", "node_modules", ".venv", ".next", "__pycache__", "session-backup-before-encryption", "logs")]
    for n in fs:
        if n.endswith((".png", ".jpg", ".ico", ".woff2", ".lock", ".db", ".gif", ".zip")) or n.startswith(".env"):
            continue
        fp = os.path.join(root, n)
        if os.path.getsize(fp) > 2_000_000 or "MANUAL_TEST_CHECKLIST" in n or n in ("agent_add_contacts.py", "agent_send_test.py"):
            continue
        m = pat.search(read(fp))
        if m:
            leaks.append(os.path.relpath(fp, CODE) + ":" + m.group(0)[:6])
rec("LS-10", "M", "[every push] no tokens, API keys, JWTs, personal paths or e-mail addresses in the tree", not leaks, leaks[:5] or "clean")
# the evals themselves: the ones that start a throwaway server must not read the owner's real encryption key from backend/.env
EV = os.path.abspath(os.path.join(HERE, ".."))
AREAS = sorted(d for d in os.listdir(EV) if os.path.isdir(os.path.join(EV, d)) and not d.startswith(("_", "reports")))
shared = [os.path.join(EV, "_shared", n) for n in os.listdir(os.path.join(EV, "_shared"))] if os.path.isdir(os.path.join(EV, "_shared")) else []
bad, miss = [], []
for area in AREAS:
    ad = os.path.join(EV, area)
    names = os.listdir(ad)
    runners_txt = "".join(read(os.path.join(ad, n)) for n in names if n.endswith(".sh"))
    for n in names:
        t = read(os.path.join(ad, n)) if n.endswith(("_eval.py", "_server.py", "ux_env.py")) else ""
        # an eval that starts a throwaway server, itself or through a shared launcher, must blank the key in it or its runner
        if ("WATIFY_APP_DB" in t or "_shared" in t) and "SESSION_ENCRYPTION_KEY" not in t and "SESSION_ENCRYPTION_KEY" not in runners_txt:
            bad.append(f"{area}/{n}")
        m = re.match(r"(\w+?)_eval\.py$", n)
        if m and not any(x.endswith(".sh") for x in names) and not re.search(r"(?im)^(run from|from backend|usage:)", t[:1500]):
            miss.append(f"{area}/{n}")
rec("LS-11", "S", "[privacy loop] evals that start a server blank WATIFY_SESSION_ENCRYPTION_KEY (a real key in backend/.env once failed a check that was fine)",
    not bad, bad or "every server-starting eval or its runner blanks it")
# every eval area is re-runnable in one command, and has a README saying how
noreadme = [a for a in AREAS if not os.path.exists(os.path.join(EV, a, "README.md"))]
rec("LS-12", "C", "[all loops] every eval area has a runner or a usage line in its header (so it can be re-run in one command)", not miss, miss or "all areas re-runnable")
rec("LS-13", "C", "[all loops] every eval area has a README (what it checks, how to run it, which files hold the results)", not noreadme, noreadme or "all have one")
# LS-18: a script that imports the app and is run by hand or by the regression must not touch the real app.db.
import glob
_unsafe = []
for _f in sorted(glob.glob(os.path.join(REPO, "backend", "scripts", "*.py"))):
    _name = os.path.basename(_f)
    _t = open(_f, encoding="utf-8", errors="ignore").read()
    if _name != "pair.py" and re.search(r"from app\.db import|from app import db|import app\.db", _t) and "WATIFY_APP_DB" not in _t:
        _unsafe.append(_name)
rec("LS-18", "M", "[incident 12-16] every backend script that imports the app points it at a throwaway database first (smoke_auth had deleted the real owner account)", not _unsafe, _unsafe or "all set a temp WATIFY_APP_DB (pair.py is the one intended live tool)")

for p in procs:
    if p.poll() is None:
        p.kill()
w = {"M": 3, "S": 2, "C": 1}
pts = {"PASS": 1, "PARTIAL": 0.5, "FAIL": 0}
tot = sum(w[r["tier"]] for r in results)
got = sum(w[r["tier"]] * pts[r["result"]] for r in results)
mf = [r["id"] for r in results if r["tier"] == "M" and r["result"] != "PASS"]
print(f"\n{sum(r['result']=='PASS' for r in results)}/{len(results)} pass, weighted {round(100*got/tot)}%, must-fails {mf}")
json.dump(dict(results=results, weighted=round(100 * got / tot, 1)), open(OUT, "w"), indent=1)
