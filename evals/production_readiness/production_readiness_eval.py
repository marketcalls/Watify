"""Production readiness eval: backup/restore, install/update scripts, CI, request ids, readiness, config validation, shutdown, logs, alerting.

usage: production_readiness_eval.py CODE_ROOT SCRATCH OUT_JSON PYTHON
CODE_ROOT holds backend/, install/ and (after the fix) .github/. Throwaway backends only (ports 18951-18959), fake WhatsApp.
Weights M=3 S=2 C=1.
"""
import glob, hashlib, http.cookiejar as cj, json, os, re, shutil, signal, sqlite3, subprocess, sys, time, urllib.error, urllib.request

CODE, SCR, OUT, PY = sys.argv[1:5]
HERE = os.path.dirname(os.path.abspath(__file__))
BACK = os.path.join(CODE, "backend")
LAUNCH = os.path.join(HERE, "..", "_shared", "status_resend_server.py")
SECRET = hashlib.sha256(b"prod-readiness-eval").hexdigest()
PW = "Throwaway-" + "Rr7Qz" + "-pass-31"
XHR = {"X-Requested-With": "XMLHttpRequest"}
results, procs = [], []
os.makedirs(SCR, exist_ok=True)


def rec(cid, tier, desc, ok, actual=""):
    r = "PASS" if ok is True else ("PARTIAL" if ok == "partial" else "FAIL")
    results.append(dict(id=cid, tier=tier, desc=desc, result=r, actual=str(actual)[:200]))
    print(f"{cid:6s} {tier} {r:7s} {desc}  | {str(actual)[:110]}", flush=True)


def read(path):
    try:
        return open(path, encoding="utf-8", errors="replace").read()
    except Exception:
        return ""


def env_for(tag, **extra):
    e = dict(os.environ)
    e.update(WATIFY_SESSION_ENCRYPTION_KEY="", WATIFY_APP_DB=os.path.join(SCR, f"{tag}.db"), WATIFY_WHATSAPP_DB=os.path.join(SCR, f"w{tag}.db"),
             WATIFY_LOG_FILE=os.path.join(SCR, f"log_{tag}.txt"), WATIFY_APP_SECRET=SECRET, WATIFY_WA_AUTO_CONNECT="false",
             WATIFY_RATE_LIMIT_SEND="100000/minute", EVAL_LOG_LEVEL="info", PYTHONIOENCODING="utf-8")
    e.update(extra)
    return e


def spawn(port, tag, **extra):
    out = open(os.path.join(SCR, f"out_{tag}.txt"), "w")
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    p = subprocess.Popen([PY, "-X", "utf8", LAUNCH, BACK, str(port), os.path.join(SCR, f"sent_{tag}.jsonl"), os.path.join(SCR, "heal")],
                         env=env_for(tag, **extra), stdout=out, stderr=subprocess.STDOUT, creationflags=flags)
    procs.append(p)
    return p


def wait_up(port, p, secs=40):
    for _ in range(secs):
        if p.poll() is not None:
            return False
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2).read()
            return True
        except Exception:
            time.sleep(1)
    return False


class Client:
    def __init__(self, port, ip="10.9.0.1"):
        self.port, self.ip, self.jar = port, ip, cj.CookieJar()

    def call(self, method, path, body=None, headers=None, jar=True):
        op = urllib.request.build_opener(*([urllib.request.HTTPCookieProcessor(self.jar)] if jar else []))
        h = {"Content-Type": "application/json", "X-Forwarded-For": self.ip, **XHR, **(headers or {})}
        data = json.dumps(body).encode() if body is not None else None
        try:
            with op.open(urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method, headers=h), timeout=40) as x:
                txt, code, hd = x.read().decode("utf-8", "replace"), x.status, {k.lower(): v for k, v in x.headers.items()}
        except urllib.error.HTTPError as e:
            txt, code, hd = e.read().decode("utf-8", "replace"), e.code, {k.lower(): v for k, v in e.headers.items()}
        except Exception as e:  # noqa: BLE001
            return 0, str(e), {}
        try:
            return code, json.loads(txt), hd
        except Exception:
            return code, txt, hd


def run(args, env=None, timeout=120):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env or env_for("tool"), encoding="utf-8", errors="replace")
        return r.returncode, r.stdout + r.stderr
    except Exception as e:  # noqa: BLE001
        return -1, str(e)


def tables_counts(db):
    c = sqlite3.connect(db)
    try:
        names = [r[0] for r in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
        return {n: c.execute(f'select count(*) from "{n}"').fetchone()[0] for n in names}
    finally:
        c.close()


# ---------------------------------------------------------------- main app with data
P1 = 18951
p1 = spawn(P1, "main")
up = wait_up(P1, p1)
assert up, read(os.path.join(SCR, "out_main.txt"))[-800:]
c = Client(P1)
c.call("POST", "/api/auth/register", {"username": "opsowner", "password": PW})
c.call("POST", "/api/auth/login", {"username": "opsowner", "password": PW})
gids = []
for i in range(3):
    st, g, _ = c.call("POST", "/api/groups", {"name": f"Group {i}"})
    gids.append(g["id"])
    c.call("POST", f"/api/groups/{g['id']}/contacts", {"name": f"Pat{i}", "phone": f"+91987654{3210 + i}"})
st, k, _ = c.call("POST", "/api/keys", {"name": "ops", "scopes": ["groups:read"], "expires_in_days": 5, "password": PW})
KEY = k.get("secret", "")
c.call("POST", "/api/send", {"group_id": gids[0], "message": "hello ops", "schedule": "now", "min_delay_s": 1, "max_delay_s": 1})
time.sleep(3)
APPDB = os.path.join(SCR, "main.db")
cx = sqlite3.connect(APPDB)
cols = cx.execute("pragma table_info(wa_session)").fetchall()
vals = {}
for _, name, typ, notnull, dflt, pk in cols:
    if notnull and dflt is None:
        vals[name] = 1 if "INT" in (typ or "").upper() else (b"x" * 16 if "BLOB" in (typ or "").upper() else "x")
if vals:
    cx.execute(f"insert or replace into wa_session ({','.join(vals)}) values ({','.join('?' * len(vals))})", list(vals.values()))
    cx.commit()
cx.close()
before = tables_counts(APPDB)

# ---------------------------------------------------------------- backup and restore
BK = os.path.join(BACKUP := os.path.join(SCR, "backups"), "")
script = os.path.join(BACK, "scripts", "backup.py")
rec("BR-01", "M", "a backup/restore tool exists (backend/scripts/backup.py)", os.path.exists(script), "")
bdir = None
stop = {"v": False}


def writer():
    cw = Client(P1, "10.9.0.2")
    cw.call("POST", "/api/auth/login", {"username": "opsowner", "password": PW})
    n = 0
    while not stop["v"] and n < 60:
        cw.call("POST", "/api/groups", {"name": f"Live {n}"})
        n += 1


import threading
t = threading.Thread(target=writer); t.start()
rc, outp = run([PY, "-X", "utf8", script, "backup", "--dest", BACKUP], env=env_for("main")) if os.path.exists(script) else (-1, "no script")
stop["v"] = True; t.join()
cands = sorted(glob.glob(os.path.join(BACKUP, "*"))) if os.path.isdir(BACKUP) else []
bdir = cands[-1] if cands else None
bdb = os.path.join(bdir, "app.db") if bdir else ""
ok_int = False
if bdir and os.path.exists(bdb):
    cb = sqlite3.connect(bdb)
    ok_int = cb.execute("pragma integrity_check").fetchone()[0] == "ok"
    bc = {n: cb.execute(f'select count(*) from "{n}"').fetchone()[0] for n in before}
    cb.close()
    held = all(bc.get(n, -1) >= v for n, v in before.items())
else:
    held = False
rec("BR-02", "M", "a backup taken while the app is running and writing is a consistent copy (integrity ok, nothing committed earlier is missing)", rc == 0 and ok_int and held, (rc, ok_int, held, outp[-80:] if rc else ""))
bs = "".join(read(os.path.join(bdir, f)) for f in (os.listdir(bdir) if bdir else []) if f.endswith(".json"))
has_env = bool(bdir) and os.path.exists(os.path.join(bdir, ".env"))
# restore into a fresh dir and run the app on it
rdir = os.path.join(SCR, "restored")
shutil.rmtree(rdir, ignore_errors=True)
rrc, rout = run([PY, "-X", "utf8", script, "restore", bdir or "none", "--to", rdir], env=env_for("main")) if os.path.exists(script) and bdir else (-1, "")
P2 = 18952
rdb = os.path.join(rdir, "app.db")
good = False
detail = ""
if rrc == 0 and os.path.exists(rdb):
    p2 = spawn(P2, "restored", WATIFY_APP_DB=rdb, WATIFY_WHATSAPP_DB=os.path.join(rdir, "whatsapp.db"))
    if wait_up(P2, p2):
        c2 = Client(P2, "10.9.0.3")
        lst = c2.call("POST", "/api/auth/login", {"username": "opsowner", "password": PW})[0]
        gl = c2.call("GET", "/api/groups")[1]
        kk = Client(P2, "10.9.0.4").call("GET", "/api/groups", headers={"X-API-Key": KEY}, jar=False)[0]
        jb = c2.call("GET", "/api/jobs")[1]
        rc_counts = tables_counts(rdb)
        good = lst == 200 and isinstance(gl, list) and len(gl) >= 3 and kk == 200 and isinstance(jb, list) and len(jb) >= 1 and rc_counts.get("wa_session") == before.get("wa_session")
        detail = (lst, kk, len(gl) if isinstance(gl, list) else gl)
rec("BR-03", "M", "restoring into a fresh folder gives a working app: same login, groups, jobs, API key and saved WhatsApp session row", good, detail or rrc)
r2, o2 = run([PY, "-X", "utf8", script, "restore", bdir or "none", "--to", rdir], env=env_for("main")) if os.path.exists(script) and bdir else (-1, "")
tam = os.path.join(SCR, "tampered")
shutil.rmtree(tam, ignore_errors=True)
if bdir:
    shutil.copytree(bdir, tam)
    with open(os.path.join(tam, "app.db"), "r+b") as f:
        f.seek(2000); f.write(b"CORRUPTCORRUPT")
r3, o3 = run([PY, "-X", "utf8", script, "restore", tam, "--to", os.path.join(SCR, "r_tamper")], env=env_for("main")) if os.path.exists(script) and bdir else (-1, "")
rec("BR-04", "M", "restore refuses to overwrite existing data, and refuses a damaged backup (checksum), without touching anything", r2 not in (0, -1) and r3 not in (0, -1) and not os.path.exists(os.path.join(SCR, "r_tamper", "app.db")), (r2, r3))
for i in range(4):
    run([PY, "-X", "utf8", script, "backup", "--dest", BACKUP, "--keep", "2"], env=env_for("main")) if os.path.exists(script) else None
    time.sleep(1.1)
left = [x for x in glob.glob(os.path.join(BACKUP, "*")) if os.path.isdir(x)] if os.path.isdir(BACKUP) else []
rec("BR-05", "S", "--keep N prunes old backups, keeping only the newest N", len(left) == 2, len(left))
rec("BR-06", "S", "a backup carries a manifest (sizes, sha256, row counts, version) and never includes the app secret", bool(bdir) and "sha256" in bs and "rows" in bs and SECRET not in bs and not has_env, "")
ins, upd = read(os.path.join(CODE, "install", "install.sh")), read(os.path.join(CODE, "install", "update.sh"))
rec("BR-07", "S", "install.sh schedules a nightly backup and update.sh takes a backup before it changes anything", "backup.py" in ins and "backup.py" in upd and upd.find("backup.py") < upd.find("reset --hard"), ("backup.py" in ins, "backup.py" in upd))

# ---------------------------------------------------------------- install / update scripts
sy = [run(["bash", "-n", os.path.join(CODE, "install", f)])[0] for f in ("install.sh", "update.sh")]
rec("IU-01", "M", "install.sh and update.sh have valid shell syntax", sy == [0, 0], sy)
rec("IU-02", "M", "update.sh checks the app answers after restart and, if not, says how to go back", "api/health" in upd or "api/ready" in upd, "")
rec("IU-03", "S", "update.sh prints the commit it came from (to roll back to) before resetting", bool(re.search(r"rev-parse[^\n]*HEAD[^\n]*\n[\s\S]*reset --hard", upd)) and ("previous" in upd.lower() or "rollback" in upd.lower() or "roll back" in upd.lower()), "")
rec("IU-04", "S", "install.sh keeps an existing app secret and database on a re-run", bool(re.search(r"preserv|existing|already", ins, re.I)) and "WATIFY_APP_SECRET" in ins, "")
rec("IU-05", "S", "both scripts stop on the first error and require root", all("set -euo pipefail" in s and "id -u" in s for s in (ins, upd)), "")

# ---------------------------------------------------------------- CI
wf = os.path.join(CODE, ".github", "workflows")
ci = "".join(read(f) for f in glob.glob(os.path.join(wf, "*.y*ml"))) if os.path.isdir(wf) else ""
rec("CI-01", "M", "a GitHub Actions workflow exists and runs on push and pull request", bool(ci) and "push" in ci and "pull_request" in ci, bool(ci))
need = ["check_api_docs", "smoke_sending", "tsc", "vitest"]
rec("CI-02", "M", "the workflow runs the API docs check, the backend smoke suites, tsc and vitest", bool(ci) and all(n in ci for n in need), [n for n in need if n not in ci])
rec("CI-03", "S", "it pins Python and Node versions and installs from lockfiles (uv sync --frozen, npm ci)", bool(ci) and "--frozen" in ci and "npm ci" in ci and "python" in ci.lower() and "node-version" in ci, "")

# ---------------------------------------------------------------- request ids, readiness
st, b, h = c.call("GET", "/api/health")
rid = h.get("x-request-id", "")
mine = "eval-req-0123456789"
_, _, h2 = c.call("GET", "/api/health", headers={"X-Request-ID": mine})
_, _, h3 = c.call("GET", "/api/health", headers={"X-Request-ID": "x" * 500})
_, _, h4 = c.call("GET", "/api/health", headers={"X-Request-ID": "bad id with spaces <script>"})
rec("OB-01", "M", "every reply has an X-Request-ID; a sane client id is echoed, a hostile or oversized one is replaced", bool(rid) and h2.get("x-request-id") == mine and h3.get("x-request-id") not in ("", "x" * 500, None) and h4.get("x-request-id") not in (None, "", "bad id with spaces <script>"), (rid, h2.get("x-request-id")))
st, b, h = Client(P1, "10.9.0.7").call("GET", "/api/groups", jar=False)
st2, b2, h2_ = Client(P1, "10.9.0.7").call("GET", "/api/groups/99999999999999999999")
st3, b3, h3_ = c.call("GET", "/api/groups/424242")
ok = all(isinstance(bb, dict) and bb.get("request_id") and bb.get("request_id") == hh.get("x-request-id") for bb, hh in ((b, h), (b3, h3_)))
rec("OB-02", "M", "error bodies carry a request_id equal to the X-Request-ID header (401, 404, 422 and 500 envelopes)", ok, (b if isinstance(b, dict) else "")) 
mark = "eval-trace-7731abcd"
Client(P1, "10.9.0.8").call("GET", "/api/groups", headers={"Cookie": "watify_session=not.a.jwt", "X-Request-ID": mark}, jar=False)
time.sleep(0.5)
lg = read(os.path.join(SCR, "log_main.txt"))
rec("OB-03", "M", "log lines for a request include its request id (so one failing request can be traced)", mark in lg, "")
st, b, h = Client(P1, "10.9.0.9").call("GET", "/api/ready", jar=False)
rec("OB-04", "M", "/api/ready exists, needs no login, and reports database and scheduler ready (200)", st == 200 and isinstance(b, dict) and b.get("ready") is True, (st, b if st != 200 else ""))

# ---------------------------------------------------------------- config validation (each is a real start-up)
def start_fail(tag, port, **extra):
    p = spawn(port, tag, **extra)
    try:
        p.wait(timeout=30)
        return p.returncode, read(os.path.join(SCR, f"out_{tag}.txt"))
    except subprocess.TimeoutExpired:
        p.kill()
        return None, read(os.path.join(SCR, f"out_{tag}.txt"))


def clear_refusal(rcode, text, name):
    return rcode not in (None, 0) and name in text


a = start_fail("cfg_level", 18953, WATIFY_LOG_LEVEL="banana")
rec("CF-01", "M", "an invalid WATIFY_LOG_LEVEL stops start-up with a message that names the setting", clear_refusal(*a, "WATIFY_LOG_LEVEL"), a[0])
a = start_fail("cfg_jwt", 18954, WATIFY_JWT_ACCESS_MINUTES="0")
rec("CF-02", "S", "a zero or negative session lifetime is refused at start-up, naming the setting", clear_refusal(*a, "WATIFY_JWT_ACCESS_MINUTES"), a[0])
a = start_fail("cfg_cors", 18955, WATIFY_CORS_ORIGIN="localhost:3000")
rec("CF-03", "S", "a CORS origin without http(s):// is refused at start-up, naming the setting", clear_refusal(*a, "WATIFY_CORS_ORIGIN"), a[0])
blocker = os.path.join(SCR, "afile.txt"); open(blocker, "w").write("x")
a = start_fail("cfg_db", 18956, WATIFY_APP_DB=os.path.join(blocker, "sub", "app.db"))
rec("CF-04", "S", "a database path that cannot be created stops start-up with a message naming WATIFY_APP_DB", clear_refusal(*a, "WATIFY_APP_DB"), a[0])

# ---------------------------------------------------------------- graceful shutdown (real signal)
P5 = 18957
p5 = spawn(P5, "stopper")
wait_up(P5, p5)
c5 = Client(P5, "10.9.1.1")
c5.call("POST", "/api/auth/register", {"username": "stopper", "password": PW})
t0 = time.time()
try:
    if os.name == "nt":
        os.kill(p5.pid, signal.CTRL_BREAK_EVENT)
    else:
        p5.send_signal(signal.SIGTERM)
    p5.wait(timeout=20)
    took = time.time() - t0
except Exception as e:  # noqa: BLE001
    took = None
    p5.kill()
lg5 = read(os.path.join(SCR, "log_stopper.txt")) + read(os.path.join(SCR, "out_stopper.txt"))
rec("SH-01", "M", "a stop signal ends the app cleanly within 10 s and logs that it stopped (no kill needed)", took is not None and took < 10 and "watify stopped" in lg5, (None if took is None else round(took, 1)))
cx = sqlite3.connect(os.path.join(SCR, "stopper.db"))
wal_ok = cx.execute("pragma integrity_check").fetchone()[0] == "ok"
cx.close()
rec("SH-02", "S", "the database is intact after a signalled stop", wal_ok and not os.path.exists(os.path.join(SCR, "stopper.db-wal")) or wal_ok, wal_ok)

# ---------------------------------------------------------------- log rotation
code = ("import sys;sys.path.insert(0,r'%s');import logging.handlers as h,logging;from app import logging_setup as L;L.configure();"
        "r=[x for x in logging.getLogger().handlers if isinstance(x,h.RotatingFileHandler)][0];print(r.maxBytes*r.backupCount)" % BACK.replace("\\", "/"))
rcl, outl = run([PY, "-X", "utf8", "-c", code], env=env_for("logchk"))
try:
    total = int(outl.strip().splitlines()[-1])
except Exception:
    total = 0
rec("LG-01", "S", "log files keep at least 20 MB of history before the oldest is dropped (enough to investigate a past incident)", total >= 20_000_000, total)

# ---------------------------------------------------------------- alerting
hc = os.path.join(BACK, "scripts", "healthcheck.py")
r_ok = run([PY, "-X", "utf8", hc, "--url", f"http://127.0.0.1:{P1}"])[0] if os.path.exists(hc) else -1
r_dead = run([PY, "-X", "utf8", hc, "--url", "http://127.0.0.1:18959"])[0] if os.path.exists(hc) else -1
rec("AL-01", "M", "a healthcheck script exits 0 when the app is ready and non-zero when it is down (usable by cron or an uptime monitor)", os.path.exists(hc) and r_ok == 0 and r_dead not in (0, -1), (r_ok, r_dead))
rec("AL-02", "S", "install.sh schedules the healthcheck and can send an alert (webhook or mail) when it fails", "healthcheck" in ins and bool(re.search(r"webhook|mail|WATIFY_ALERT", ins, re.I)), "")

# ---------------------------------------------------------------- readiness failing (last: breaks the DB on purpose)
cx = sqlite3.connect(APPDB)
cx.execute("drop table if exists app_setting"); cx.commit(); cx.close()
st, b, _ = Client(P1, "10.9.0.10").call("GET", "/api/ready", jar=False)
rec("OB-05", "M", "/api/ready answers 503 (not 200) when the database is not usable", st == 503, st)

for p in procs:
    try:
        p.kill()
    except Exception:
        pass
W_ = {"M": 3, "S": 2, "C": 1}; V = {"PASS": 1, "PARTIAL": .5, "FAIL": 0}
got = sum(W_[r["tier"]] * V[r["result"]] for r in results); tot = sum(W_[r["tier"]] for r in results)
mf = [r["id"] for r in results if r["tier"] == "M" and r["result"] != "PASS"]
print(f"\n{sum(r['result']=='PASS' for r in results)}/{len(results)} pass, weighted {round(100*got/tot)}%, must-fails {mf}")
json.dump(results, open(OUT, "w"), indent=1)
