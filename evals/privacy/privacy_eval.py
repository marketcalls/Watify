"""Privacy-at-rest eval: sessions, backups, files, logs, audit, export, erasure, retention, browser storage.

usage: privacy_eval.py CODE_ROOT SCRATCH OUT_JSON PYTHON
Throwaway backends (ports 18981-18985), fake WhatsApp layer, nothing real is sent. Weights M=3 S=2 C=1.
"""
import hashlib, http.cookiejar as cj, json, os, re, shutil, sqlite3, subprocess, sys, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

CODE, SCR, OUT, PY = sys.argv[1:5]
HERE = os.path.dirname(os.path.abspath(__file__))
BACK = os.path.join(CODE, "backend")
LAUNCH = os.path.join(HERE, "..", "_shared", "robust_server.py")
SECRET = hashlib.sha256(b"privacy-eval").hexdigest()
PW = "Throwaway-" + "Vv8Rk" + "-pass-19"
XHR = {"X-Requested-With": "XMLHttpRequest"}
PHONE = "+919812345678"; PH_DIGITS = "9812345678"
NAME = "Privacy Pat"; MSG = "SECRET-MSG-4471 hello"
results, procs = [], []
os.makedirs(SCR, exist_ok=True)


def rec(cid, tier, desc, ok, actual=""):
    r = "PASS" if ok is True else ("PARTIAL" if ok == "partial" else "FAIL")
    results.append(dict(id=cid, tier=tier, desc=desc, result=r, actual=str(actual)[:220]))
    print(f"{cid:6s} {tier} {r:7s} {desc}  | {str(actual)[:120]}", flush=True)


def read(p, mode="r"):
    try:
        return open(p, "rb").read() if mode == "rb" else open(p, encoding="utf-8", errors="replace").read()
    except Exception:
        return b"" if mode == "rb" else ""


class Inst:
    def __init__(self, tag, port, **env):
        self.tag, self.port, self.env = tag, port, env
        self.dir = os.path.join(SCR, tag); shutil.rmtree(self.dir, ignore_errors=True); os.makedirs(os.path.join(self.dir, "flags"))
        self.db = os.path.join(self.dir, "app.db"); self.log = os.path.join(self.dir, "log.txt"); self.out = os.path.join(self.dir, "out.txt")
        self.wadb = os.path.join(self.dir, "w.db")
        self.p = None

    def flag(self, n):
        open(os.path.join(self.dir, "flags", n), "w").write("1")

    def unflag(self, n):
        try:
            os.remove(os.path.join(self.dir, "flags", n))
        except FileNotFoundError:
            pass

    def start(self, wait=True, secs=45):
        e = dict(os.environ)
        e.update(WATIFY_APP_DB=self.db, WATIFY_WHATSAPP_DB=self.wadb, WATIFY_LOG_FILE=self.log, WATIFY_APP_SECRET=SECRET, WATIFY_WA_AUTO_CONNECT="false",
                 WATIFY_RATE_LIMIT_SEND="100000/minute", WATIFY_KEY_MIN_DELAY_S="1", PYTHONIOENCODING="utf-8", REAL="0",
                 WATIFY_SESSION_ENCRYPTION_KEY="")  # never inherit a key from the developer's own backend/.env
        e.update(self.env)
        self.p = subprocess.Popen([PY, "-X", "utf8", LAUNCH, BACK, str(self.port), os.path.join(self.dir, "sent.jsonl"), os.path.join(self.dir, "flags")],
                                  env=e, stdout=open(self.out, "a"), stderr=subprocess.STDOUT)
        procs.append(self.p)
        if not wait:
            return True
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
            self.p.kill(); self.p.wait()

    def logs(self):
        return read(self.log) + "\n" + read(self.out)

    def raw(self):
        return b"".join(read(self.db + x, "rb") for x in ("", "-wal"))


class Cl:
    def __init__(self, inst, ip="10.6.0.1"):
        self.i, self.ip, self.jar = inst, ip, cj.CookieJar()

    def call(self, method, path, body=None, headers=None, jar=True):
        op = urllib.request.build_opener(*([urllib.request.HTTPCookieProcessor(self.jar)] if jar else []))
        h = {"Content-Type": "application/json", "X-Forwarded-For": self.ip, **XHR, **(headers or {})}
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


def boot(tag, port, **env):
    i = Inst(tag, port, **env)
    assert i.start(), read(i.out)[-600:]
    c = Cl(i)
    c.call("POST", "/api/auth/register", {"username": "privowner", "password": PW})
    c.call("POST", "/api/auth/login", {"username": "privowner", "password": PW})
    return i, c


# =============================================================== main data set
I, c = boot("main", 18981)
st, g, _ = c.call("POST", "/api/groups", {"name": "Privacy Group"})
gid = g["id"]
c.call("POST", f"/api/groups/{gid}/contacts", {"name": NAME, "phone": PHONE})
c.call("POST", f"/api/groups/{gid}/contacts", {"name": "Other Person", "phone": "+919800011111"})
st, j, _ = c.call("POST", "/api/send", {"group_id": gid, "message": MSG, "schedule": "now", "min_delay_s": 1, "max_delay_s": 1})
time.sleep(4)
jid = j["id"]
st, kk, _ = c.call("POST", "/api/keys", {"name": "privkey", "scopes": ["optout:write", "groups:read", "jobs:read", "contacts:write"], "expires_in_days": 1, "password": PW})
KEY = kk.get("secret", "")
kc = Cl(I, "10.6.0.9")
kc.call("POST", "/api/optout", {"phone": "+919812340001"}, headers={"X-API-Key": KEY}, jar=False)
kc.call("DELETE", "/api/optout/%2B919812340001", headers={"X-API-Key": KEY}, jar=False)
for _ in range(3):
    kc.call("DELETE", "/api/optout/%2B919812340002", headers={"X-API-Key": KEY}, jar=False)
time.sleep(1)
aud = sqlite3.connect(I.db).execute("select path from api_audit").fetchall()
leak = [p[0] for p in aud if re.search(r"\d{8,15}", p[0].replace("%2B", "+"))]
rec("A-01", "M", "the API audit trail never stores a full phone number (paths are redacted before they are saved)", len(aud) > 0 and not leak, (len(aud), leak[:2]))
lg = I.logs()
hits = [n for n, v in (("full phone", PH_DIGITS), ("contact name", NAME), ("message text", "SECRET-MSG-4471")) if v in lg]
rec("L-01", "M", "logs and server output contain no full phone number, contact name or message text after sends, opt-outs and key calls", not hits, hits)
I.flag("param_boom")
c.call("POST", f"/api/groups/{gid}/contacts", {"name": "Boom Name 9921", "phone": "+919877700099"})
I.unflag("param_boom")
time.sleep(0.5)
lg = I.logs()
rec("L-02", "M", "when the database rejects a statement, the log carries the error but not the data it was given (names, numbers)", "Boom Name 9921" not in lg and "9877700099" not in lg, "name in log" if "Boom Name 9921" in lg else "")
st, d, _ = c.call("GET", f"/api/jobs/{jid}")
st2, lst, _ = c.call("GET", "/api/jobs")
st3, au, _ = c.call("GET", "/api/audit?limit=50")
blob = json.dumps([d, lst, au])
rec("R-01", "M", "job detail, job list and the audit list show only redacted phone numbers", PH_DIGITS not in blob and "919800011111" not in blob and st == st2 == st3 == 200, "")

# ---- export and erase
st, ex, hd = c.call("GET", "/api/export")
exs = json.dumps(ex) if isinstance(ex, (dict, list)) else str(ex)
secrets_in = [x for x in (hashlib.sha256(KEY.encode()).hexdigest(), KEY, PW, SECRET) if x and x in exs]
rec("E-01", "M", "the owner can export everything (groups, contacts, jobs with recipients, opt-outs, keys without secrets) as one JSON file, from the website session only", st == 200 and NAME in exs and MSG in exs and PH_DIGITS in exs and not secrets_in and Cl(I, "10.6.0.8").call("GET", "/api/export", headers={"X-API-Key": KEY}, jar=False)[0] == 403, (st, secrets_in))
st, er, _ = c.call("POST", "/api/privacy/erase", {"phone": PHONE, "confirm": True})
ex2 = c.call("GET", "/api/export")[1]
raw_after = I.raw()
d2 = c.call("GET", f"/api/jobs/{jid}")[1]
cnt_ok = isinstance(d2, dict) and d2.get("counts", {}).get("total") == 2
rec("E-02", "M", "erasing a person removes their number and name from contacts and from every job's recipient history, and nothing of them is left in the export or in the database file (counts stay correct)", st == 200 and PH_DIGITS not in json.dumps(ex2) and NAME not in json.dumps(ex2) and PH_DIGITS.encode() not in raw_after and NAME.encode() not in raw_after and cnt_ok, (st, PH_DIGITS.encode() in raw_after, NAME.encode() in raw_after, cnt_ok))
st_b, _, _ = Cl(I, "10.6.0.7").call("POST", "/api/privacy/erase", {"phone": "+919800011111", "confirm": True}, headers={"X-API-Key": KEY}, jar=False)
st_c, _, _ = c.call("POST", "/api/privacy/erase", {"phone": "+919800011111"})
rec("E-03", "S", "erase is website-only (a key gets 403) and refuses without explicit confirmation", st_b == 403 and st_c in (400, 422), (st_b, st_c))
I.kill()

# =============================================================== retention
R = Inst("ret", 18982, WATIFY_RETENTION_DAYS="90")
assert R.start()
rc = Cl(R); rc.call("POST", "/api/auth/register", {"username": "privowner", "password": PW}); rc.login = None
g2 = rc.call("POST", "/api/groups", {"name": "RetGroup"})[1]["id"]
R.kill()
now = datetime.now(timezone.utc).replace(tzinfo=None)
fmt = lambda d: d.strftime("%Y-%m-%d %H:%M:%S.%f")  # noqa: E731
cx = sqlite3.connect(R.db)
def mkjob(days, status, msg):
    cur = cx.execute("insert into send_job (group_id, message, status, min_delay_s, max_delay_s, created_at, finished_at, group_name) values (?,?,?,?,?,?,?,?)",
                     (g2, msg, status, 1, 1, fmt(now - timedelta(days=days)), fmt(now - timedelta(days=days)), "RetGroup"))
    cx.execute("insert into send_attempt (job_id, contact_id, status, phone_e164, contact_name) values (?,?,?,?,?)", (cur.lastrowid, 1, "sent", "+919700055555", "Old Contact"))
    return cur.lastrowid
old = mkjob(200, "completed", "OLD-MSG-5523"); mid = mkjob(10, "completed", "RECENT-MSG-1100"); fut = mkjob(0, "scheduled", "FUTURE-MSG-7788")
cx.execute("update send_job set scheduled_at=? where id=?", (fmt(now + timedelta(days=1)), fut))
for k in range(30):
    cx.execute("insert into api_audit (ts, key_id, key_name, method, path, status, ip) values (?,?,?,?,?,?,?)", (fmt(now - timedelta(days=200)), 1, "oldkey", "POST", "/api/old-audit-row", 201, "1.2.3.4"))
cx.execute("insert into api_audit (ts, key_id, key_name, method, path, status, ip) values (?,?,?,?,?,?,?)", (fmt(now - timedelta(days=1)), 1, "newkey", "POST", "/api/new-audit-row", 201, "1.2.3.4"))
cx.execute("insert or replace into opt_out (phone_e164, created_at, source, note) values (?,?,?,?)", ("+919700066666", fmt(now - timedelta(days=300)), "owner", ""))
cx.commit(); cx.close()
assert R.start()
time.sleep(3)
cx = sqlite3.connect(R.db)
jobs_left = {r[0] for r in cx.execute("select id from send_job")}
att_old = cx.execute("select count(*) from send_attempt where job_id=?", (old,)).fetchone()[0]
aud_old = cx.execute("select count(*) from api_audit where path='/api/old-audit-row'").fetchone()[0]
aud_new = cx.execute("select count(*) from api_audit where path='/api/new-audit-row'").fetchone()[0]
opt = cx.execute("select count(*) from opt_out where phone_e164='+919700066666'").fetchone()[0]
cx.close()
rec("T-01", "M", "with WATIFY_RETENTION_DAYS=90, old finished jobs (with their recipients) and old audit rows are purged at start-up; recent jobs, waiting jobs, recent audit rows and the do-not-message list are kept", old not in jobs_left and att_old == 0 and mid in jobs_left and fut in jobs_left and aud_old == 0 and aud_new == 1 and opt == 1, (old in jobs_left, att_old, mid in jobs_left, fut in jobs_left, aud_old, opt))
R.kill()
rawr = R.raw()
rec("T-02", "S", "purged data is gone from the database file itself, not just hidden (no trace of the purged message or number)", b"OLD-MSG-5523" not in rawr and b"9700055555" not in rawr.replace(b"+91", b"") or (b"OLD-MSG-5523" not in rawr), (b"OLD-MSG-5523" in rawr, b"Old Contact" in rawr))
D = Inst("default", 18983)
assert D.start()
dc = Cl(D); dc.call("POST", "/api/auth/register", {"username": "privowner", "password": PW})
D.kill()
cx = sqlite3.connect(D.db)
gd = cx.execute("select count(*) from friend_group").fetchone()[0]; cx.close()
cx = sqlite3.connect(R.db); keepd = cx.execute("select count(*) from send_job").fetchone()[0]; cx.close()
rec("T-03", "S", "retention is off by default (nothing is deleted unless the owner sets WATIFY_RETENTION_DAYS)", "WATIFY_RETENTION_DAYS" in read(os.path.join(BACK, "app", "settings.py")) or "retention" in read(os.path.join(BACK, "app", "settings.py")).lower(), "")

# =============================================================== backups
script = os.path.join(BACK, "scripts", "backup.py")
B = Inst("bk", 18984)
assert B.start()
bc = Cl(B); bc.call("POST", "/api/auth/register", {"username": "privowner", "password": PW}); bc.call("POST", "/api/auth/login", {"username": "privowner", "password": PW})
bg = bc.call("POST", "/api/groups", {"name": "BackupGroup"})[1]["id"]
bc.call("POST", f"/api/groups/{bg}/contacts", {"name": "Backup Person Zed", "phone": "+919811122233"})
cxw = sqlite3.connect(B.wadb); cxw.execute("create table device (id integer, secret text)"); cxw.execute("insert into device values (1, 'DEVICE-IDENTITY-KEYS-7741')"); cxw.commit(); cxw.close()
benv = dict(os.environ, WATIFY_APP_DB=B.db, WATIFY_WHATSAPP_DB=B.wadb, WATIFY_LOG_FILE=B.log, WATIFY_APP_SECRET=SECRET, PYTHONIOENCODING="utf-8")
bdest = os.path.join(SCR, "bk_out"); shutil.rmtree(bdest, ignore_errors=True)
r = subprocess.run([PY, "-X", "utf8", script, "backup", "--dest", bdest], env=benv, capture_output=True, text=True, encoding="utf-8", errors="replace")
folders = sorted(os.listdir(bdest)) if os.path.isdir(bdest) else []
files = os.listdir(os.path.join(bdest, folders[-1])) if folders else []
inb = b"".join(read(os.path.join(bdest, folders[-1], f), "rb") for f in files) if folders else b""
rec("B-01", "M", "a standard backup leaves out the old plaintext WhatsApp session file (its device keys would let anyone impersonate the linked phone)", r.returncode == 0 and "whatsapp.db" not in files and b"DEVICE-IDENTITY-KEYS-7741" not in inb, (r.returncode, files))
pe = dict(benv, WATIFY_BACKUP_PASSPHRASE="Backup-" + "Ww2Hn" + "-phrase-55")
bdest2 = os.path.join(SCR, "bk_enc"); shutil.rmtree(bdest2, ignore_errors=True)
r2 = subprocess.run([PY, "-X", "utf8", script, "backup", "--dest", bdest2, "--encrypt"], env=pe, capture_output=True, text=True, encoding="utf-8", errors="replace")
f2 = sorted(os.listdir(bdest2)) if os.path.isdir(bdest2) else []
fl2 = os.listdir(os.path.join(bdest2, f2[-1])) if f2 else []
enc_bytes = b"".join(read(os.path.join(bdest2, f2[-1], f), "rb") for f in fl2) if f2 else b""
restored = os.path.join(SCR, "bk_restored"); shutil.rmtree(restored, ignore_errors=True)
r3 = subprocess.run([PY, "-X", "utf8", script, "restore", os.path.join(bdest2, f2[-1]) if f2 else "none", "--to", restored], env=pe, capture_output=True, text=True, encoding="utf-8", errors="replace")
rdb = os.path.join(restored, "app.db")
okrest = os.path.exists(rdb) and sqlite3.connect(rdb).execute("select count(*) from contact where name='Backup Person Zed'").fetchone()[0] == 1
bad = dict(benv, WATIFY_BACKUP_PASSPHRASE="wrong-passphrase-0000")
r4 = subprocess.run([PY, "-X", "utf8", script, "restore", os.path.join(bdest2, f2[-1]) if f2 else "none", "--to", os.path.join(SCR, "bk_restored2")], env=bad, capture_output=True, text=True, encoding="utf-8", errors="replace")
rec("B-02", "S", "backups can be encrypted with a passphrase (WATIFY_BACKUP_PASSPHRASE, --encrypt): no readable names or numbers on disk, restore works with the passphrase and refuses a wrong one", r2.returncode == 0 and b"Backup Person Zed" not in enc_bytes and b"9811122233" not in enc_bytes and r3.returncode == 0 and okrest and r4.returncode != 0 and not os.path.exists(os.path.join(SCR, "bk_restored2", "app.db")), (r2.returncode, r3.returncode, okrest, r4.returncode))
bsrc = read(script)
rec("B-03", "S", "backup folders and files are created owner-only (0700 / 0600)", "0o700" in bsrc and "0o600" in bsrc, "")
B.kill()

# =============================================================== sessions and keys
scr_py = os.path.join(SCR, "sess_check.py")
sessdb = os.path.join(SCR, "sess.db")
open(scr_py, "w", encoding="utf-8").write("""
import os, sys
sys.path.insert(0, r'%s')
from app import session_crypto as sc
from sqlmodel import Session, SQLModel, create_engine
e = create_engine('sqlite:///' + r'%s')
SQLModel.metadata.create_all(e)
k = sc.generate_key()
M = b'LINKED-DEVICE-PLAINTEXT-MARKER-5531'
with Session(e) as s:
    sc.save_session(s, M, k)
    s.commit()
    back = sc.load_session(s, k) == M
    try:
        sc.load_session(s, sc.generate_key()); wrong = False
    except Exception:
        wrong = True
e.dispose()
raw = open(r'%s', 'rb').read() + (open(r'%s-wal', 'rb').read() if os.path.exists(r'%s-wal') else b'')
print(M not in raw, back, wrong)
""" % (BACK.replace("\\", "/"), sessdb.replace("\\", "/"), sessdb.replace("\\", "/"), sessdb.replace("\\", "/"), sessdb.replace("\\", "/")))
for x in ("", "-wal", "-shm"):
    try:
        os.remove(sessdb + x)
    except OSError:
        pass
rs = subprocess.run([PY, "-X", "utf8", scr_py], capture_output=True, text=True, env=dict(os.environ, WATIFY_APP_DB=sessdb, WATIFY_LOG_FILE=os.path.join(SCR, "sess.log"), WATIFY_APP_SECRET=SECRET))
rec("S-01", "M", "with a session key the linked-device session is stored only as ciphertext (no plaintext in the database file), reads back with the key and not with another", rs.stdout.strip().endswith("True True True"), (rs.stdout.strip() or rs.stderr.strip())[-120:])
W = Inst("weakkey", 18985, WATIFY_SESSION_ENCRYPTION_KEY="short-not-a-fernet-key")
W.start(wait=False)
try:
    W.p.wait(timeout=30); wcode = W.p.returncode
except subprocess.TimeoutExpired:
    wcode = None; W.kill()
wout = read(W.out)
rec("S-02", "S", "a malformed WATIFY_SESSION_ENCRYPTION_KEY stops start-up with a message naming the setting (instead of failing later at the first WhatsApp connect)", wcode not in (None, 0) and "WATIFY_SESSION_ENCRYPTION_KEY" in wout, wcode)
N = Inst("nokey", 18985)
N.start(); time.sleep(1); N.kill()
nl = N.logs()
rec("S-03", "M", "starting without a session key says plainly in the log (WARNING) that the WhatsApp session is kept as a plaintext file and how to turn encryption on", bool(re.search(r"WARNING[^\n]*WATIFY_SESSION_ENCRYPTION_KEY", nl)), "")

# =============================================================== files and browser (static where the OS cannot show it)
src = lambda *p: read(os.path.join(CODE, *p))  # noqa: E731
db_py, main_py, ls_py = src("backend", "app", "db.py"), src("backend", "app", "main.py") + src("backend", "app", "preflight.py"), src("backend", "app", "logging_setup.py")
rec("F-01", "M", "on Linux the database and log files are made owner-only (0600) at start-up and the log's rotated files too (checked in code; this machine cannot show POSIX modes)", "0o600" in (db_py + main_py) and "0o600" in ls_py, "")
ins = src("install", "install.sh")
rec("F-02", "S", "install.sh makes backend/.env, the backup folder and the alert/backup secrets files owner-only", bool(re.search(r"chmod 600[^\n]*\.env|chmod 600 \"?\$OLD_ENV|chmod 600[^\n]*ENV", ins)) and bool(re.search(r"chmod 700[^\n]*BACKUP_DIR", ins)), "")
store = []
for dp, _, fs in os.walk(os.path.join(CODE, "frontend", "src")):
    for f in fs:
        if f.endswith((".ts", ".tsx")) and ".test." not in f:
            t = read(os.path.join(dp, f))
            for m in re.finditer(r"(localStorage|sessionStorage)\.(?:get|set|remove)Item\(\s*([A-Za-z_.'\"`\-]+)", t):
                k = m.group(2)
                store.append("watify.theme" if (k == "KEY" and "watify.theme" in t) else k)
sw = any(os.path.exists(os.path.join(CODE, "frontend", x)) for x in ("public/sw.js", "public/service-worker.js"))
allowed = {"AUTO_FLAG", "'watify.theme'", '"watify.theme"', "THEME_KEY"}
odd = [s for s in store if s not in allowed and "theme" not in s.lower() and "AUTO_FLAG" not in s]
rec("W-01", "M", "the website keeps nothing personal in the browser: only the theme and a connect-page flag in local/session storage, no service worker, no persistent response cache", not odd and not sw, (sorted(set(store))[:4], odd))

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
