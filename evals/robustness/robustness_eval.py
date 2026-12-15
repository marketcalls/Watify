"""Robustness eval: hard kills, locked database, storage faults, corrupt files, misbehaving WhatsApp layer, concurrency.

usage: robustness_eval.py CODE_ROOT SCRATCH OUT_JSON PYTHON
Throwaway backends (ports 18961-18969), fake WhatsApp layer, nothing real is sent. Weights M=3 S=2 C=1.
"""
import hashlib, http.cookiejar as cj, json, os, shutil, sqlite3, subprocess, sys, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

CODE, SCR, OUT, PY = sys.argv[1:5]
HERE = os.path.dirname(os.path.abspath(__file__))
BACK = os.path.join(CODE, "backend")
LAUNCH = os.path.join(HERE, "..", "_shared", "robust_server.py")
SECRET = hashlib.sha256(b"robustness-eval").hexdigest()
PW = "Throwaway-" + "Qq3Lm" + "-pass-52"
XHR = {"X-Requested-With": "XMLHttpRequest"}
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
    """One throwaway installation: own database, flag folder and sent log."""
    def __init__(self, tag, port, real=False, db=None):
        self.tag, self.port, self.real = tag, port, real
        self.dir = os.path.join(SCR, tag); shutil.rmtree(self.dir, ignore_errors=True); os.makedirs(os.path.join(self.dir, "flags"))
        self.db = db or os.path.join(self.dir, "app.db")
        self.sent = os.path.join(self.dir, "sent.jsonl")
        self.log = os.path.join(self.dir, "log.txt")
        self.out = os.path.join(self.dir, "out.txt")
        self.p = None

    def flag(self, name, val="1"):
        open(os.path.join(self.dir, "flags", name), "w").write(val)

    def unflag(self, name):
        try:
            os.remove(os.path.join(self.dir, "flags", name))
        except FileNotFoundError:
            pass

    def start(self, wait=True, secs=45):
        e = dict(os.environ)
        e.update(WATIFY_SESSION_ENCRYPTION_KEY="", WATIFY_APP_DB=self.db, WATIFY_WHATSAPP_DB=os.path.join(self.dir, "w.db"), WATIFY_LOG_FILE=self.log, WATIFY_APP_SECRET=SECRET,
                 WATIFY_WA_AUTO_CONNECT="true" if self.real else "false", WATIFY_RATE_LIMIT_SEND="100000/minute", WATIFY_KEY_MIN_DELAY_S="1",
                 PYTHONIOENCODING="utf-8", REAL="1" if self.real else "0")
        out = open(self.out, "a")
        self.p = subprocess.Popen([PY, "-X", "utf8", LAUNCH, BACK, str(self.port), self.sent, os.path.join(self.dir, "flags")],
                                  env=e, stdout=out, stderr=subprocess.STDOUT)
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
            self.p.kill()
            self.p.wait()

    def sent_rows(self):
        return [json.loads(l) for l in read(self.sent).splitlines() if l.strip()]

    def integrity(self):
        try:
            c = sqlite3.connect(self.db)
            r = c.execute("pragma integrity_check").fetchone()[0]
            c.close()
            return r == "ok"
        except Exception:
            return False


class Cl:
    def __init__(self, inst, ip="10.8.0.1"):
        self.i, self.ip, self.jar = inst, ip, cj.CookieJar()

    def call(self, method, path, body=None, headers=None, jar=True, timeout=60):
        op = urllib.request.build_opener(*([urllib.request.HTTPCookieProcessor(self.jar)] if jar else []))
        h = {"Content-Type": "application/json", "X-Forwarded-For": self.ip, **XHR, **(headers or {})}
        data = json.dumps(body).encode() if body is not None else None
        t0 = time.time()
        try:
            with op.open(urllib.request.Request(f"http://127.0.0.1:{self.i.port}{path}", data=data, method=method, headers=h), timeout=timeout) as x:
                txt, code, hd = x.read().decode("utf-8", "replace"), x.status, {k.lower(): v for k, v in x.headers.items()}
        except urllib.error.HTTPError as e:
            txt, code, hd = e.read().decode("utf-8", "replace"), e.code, {k.lower(): v for k, v in e.headers.items()}
        except Exception as e:  # noqa: BLE001
            return 0, str(e), {}, time.time() - t0
        try:
            return code, json.loads(txt), hd, time.time() - t0
        except Exception:
            return code, txt, hd, time.time() - t0

    def login(self):
        return self.call("POST", "/api/auth/login", {"username": "robowner", "password": PW})[0]


def boot(tag, port, **kw):
    i = Inst(tag, port, **kw)
    assert i.start(), read(i.out)[-600:]
    c = Cl(i)
    c.call("POST", "/api/auth/register", {"username": "robowner", "password": PW})
    c.login()
    return i, c


def group_with(c, name, phones):
    st, g, _, _ = c.call("POST", "/api/groups", {"name": name})
    for n, ph in enumerate(phones):
        c.call("POST", f"/api/groups/{g['id']}/contacts", {"name": f"R{n}", "phone": ph})
    return g["id"]


def send(c, gid, msg="hello robust", lo=1, hi=1, schedule="now"):
    return c.call("POST", "/api/send", {"group_id": gid, "message": msg, "schedule": schedule, "min_delay_s": lo, "max_delay_s": hi})


def wait_status(c, jid, want=("completed", "failed", "cancelled", "missed"), secs=60):
    for _ in range(secs * 2):
        st, d, _, _ = c.call("GET", f"/api/jobs/{jid}")
        if st == 200 and d.get("status") in want:
            return d
        time.sleep(0.5)
    return d if isinstance(d, dict) else {}


PH = lambda n: f"+9198765{43000 + n}"  # noqa: E731

# ======================================================= K: hard kill
I, c = boot("kill", 18961)
gid = group_with(c, "KillGroup", [PH(i) for i in range(4)])
st, j, _, _ = send(c, gid, "kill-test-msg", 2, 2)
jid = j["id"]
for _ in range(60):
    if I.sent_rows():
        break
    time.sleep(0.25)
I.kill()
assert I.start(), read(I.out)[-500:]
c = Cl(I); c.login()
d = wait_status(c, jid, secs=20)
sent1 = [r[0] for r in I.sent_rows()]
cnt = d.get("counts", {})
st_list = [a["status"] for a in d.get("attempts", [])]
total_ok = sum(cnt.get(k, 0) for k in ("sent", "failed", "unconfirmed", "pending", "skipped")) == len(st_list) == 4
rec("K-01", "M", "hard kill mid-job: after restart the job is closed (not running), nothing was sent twice, finished work is kept, the one in flight is marked unconfirmed and the rest not attempted", d.get("status") == "failed" and total_ok and len(sent1) == len(set(sent1)) and st_list.count("sent") >= 1 and st_list.count("unconfirmed") <= 1 and "pending" not in st_list and I.integrity(), (d.get("status"), st_list, len(sent1)))
time.sleep(4)
more = I.sent_rows()
rec("K-02", "M", "after the restart the cut-off job is NOT resumed (nothing sent after the crash)", len(more) == len(sent1), (len(sent1), len(more)))
when = (datetime.now(timezone.utc) + timedelta(seconds=14)).isoformat()
gid2 = group_with(c, "SchedGroup", [PH(20)])
st, j2, _, _ = send(c, gid2, "scheduled-survivor", 1, 1, when)
I.kill()
assert I.start()
c = Cl(I); c.login()
d2 = wait_status(c, j2["id"], secs=40)
n2 = [r for r in I.sent_rows() if r[1] == "scheduled-survivor"]
rec("K-03", "M", "a scheduled job survives a hard kill and restart: it still goes out, exactly once", d2.get("status") == "completed" and len(n2) == 1, (d2.get("status"), len(n2)))
# burst of writes then kill
done = []
lock = threading.Lock()


def burst(n):
    cc = Cl(I, f"10.8.1.{n % 200}"); cc.login()
    for k in range(15):
        st, g, _, _ = cc.call("POST", "/api/groups", {"name": f"burst-{n}-{k}"})
        if st == 201:
            with lock:
                done.append(g["id"])


ths = [threading.Thread(target=burst, args=(n,)) for n in range(8)]
[t.start() for t in ths]
time.sleep(1.5)
I.kill()
[t.join() for t in ths]
assert I.start()
c = Cl(I); c.login()
have = {g["id"] for g in c.call("GET", "/api/groups")[1]}
lost = [g for g in done if g not in have]
rec("K-04", "M", "hard kill during a burst of writes: database intact and every write that was confirmed (201) is still there", I.integrity() and not lost and len(done) > 0, (len(done), len(lost)))
ok_all = True; info = []
for r in range(5):
    I.kill(); ok = I.start(); c = Cl(I); c.login() if ok else None
    g = c.call("GET", "/api/groups")[1] if ok else None
    info.append(ok and isinstance(g, list))
    ok_all = ok_all and ok and isinstance(g, list)
st, hl, _, _ = Cl(I).call("GET", "/api/health")
rec("K-05", "S", "five hard kills and restarts in a row: it comes back every time with its data and no duplicate scheduler entries", ok_all and I.integrity() and sqlite3.connect(I.db).execute("select count(*) from apscheduler_jobs").fetchone()[0] <= 1, info)
I.kill()

# ======================================================= L: locked database
I, c = boot("lock", 18962)
def hold(secs):
    cx = sqlite3.connect(I.db, isolation_level=None, timeout=1)
    cx.execute("BEGIN IMMEDIATE")
    time.sleep(secs)
    cx.execute("ROLLBACK"); cx.close()

t = threading.Thread(target=hold, args=(9,)); t.start(); time.sleep(0.5)
st, b, hd, el = c.call("POST", "/api/groups", {"name": "during-lock"})
rd = c.call("GET", "/api/groups")[0]
t.join()
after = c.call("POST", "/api/groups", {"name": "after-lock"})[0]
rec("L-01", "M", "a database locked for 9 s: a write gets a clean 503 (JSON, Retry-After), never a 500 or a hang; reads keep working; the next write works", st == 503 and isinstance(b, dict) and "retry-after" in hd and rd == 200 and after == 201 and el < 20, (st, round(el, 1), rd, after))
t = threading.Thread(target=hold, args=(2,)); t.start(); time.sleep(0.4)
st2 = c.call("POST", "/api/groups", {"name": "short-lock"})[0]
t.join()
rec("L-02", "S", "a 2 s lock is absorbed: the write waits and succeeds", st2 == 201, st2)
pcl = [Cl(I, f"10.8.2.{n}") for n in range(10)]
for x in pcl:
    x.login()
t = threading.Thread(target=hold, args=(9,)); t.start(); time.sleep(0.4)
with ThreadPoolExecutor(10) as ex:
    rs = list(ex.map(lambda n: (n, pcl[n].call("POST", "/api/groups", {"name": f"par-{n}"})), range(10)))
t.join()
names = {g["name"] for g in c.call("GET", "/api/groups")[1]}
created = [n for n, r in rs if r[0] == 201]
bad = [n for n, r in rs if r[0] not in (201, 503, 429)]
rec("L-03", "M", "ten parallel writes during a lock: each is 201 (and exists) or a clean 503; none is lost or a 500", not bad and all(f"par-{n}" in names for n in created) and all((f"par-{n}" in names) == (n in created) for n, _ in rs), (len(created), bad))
I.kill()

# ======================================================= D: storage faults
I, c = boot("disk", 18963)
gid = group_with(c, "DiskGroup", [PH(30), PH(31), PH(32)])
I.flag("disk_full")
st, b, hd, _ = c.call("POST", "/api/groups", {"name": "no-space"})
rd = c.call("GET", "/api/groups")[0]
hl = Cl(I, "10.8.3.9").call("GET", "/api/health")[0]
I.unflag("disk_full")
st_after = c.call("POST", "/api/groups", {"name": "space-back"})[0]
rec("D-01", "M", "storage full: writes answer a clean 503 (not 500), reads and health keep working, writes work again once space returns", st == 503 and isinstance(b, dict) and rd == 200 and hl == 200 and st_after == 201, (st, rd, hl, st_after))
st, j, _, _ = send(c, gid, "disk-mid-job", 2, 2)
time.sleep(1.5)
I.flag("disk_full"); time.sleep(5); I.unflag("disk_full")
dj = wait_status(c, j["id"], secs=25)
rec("D-02", "M", "a short storage fault in the middle of a send job does not leave the job stuck 'running' forever", dj.get("status") in ("completed", "failed"), (dj.get("status"), dj.get("counts")))
st, hl, _, _ = Cl(I, "10.8.3.10").call("GET", "/api/ready")
rec("D-03", "S", "after the fault the app is still ready and serving (no crashed worker threads)", st == 200 and c.call("GET", "/api/jobs")[0] == 200, st)
I.kill()

# ======================================================= C: corrupt files at start
good, _ = boot("corrupt_src", 18964)
gid = group_with(_, "Precious", [PH(40)])
good.kill()
_c = sqlite3.connect(good.db); _c.execute('pragma wal_checkpoint(TRUNCATE)'); _c.close()  # fold the WAL in so the main file holds the data
for tag, mode in (("trunc", "truncate"), ("junk", "garbage")):
    inst = Inst(tag, 18965 if tag == "trunc" else 18966)
    shutil.copyfile(good.db, inst.db)
    data = open(inst.db, "rb").read()
    if mode == "truncate":
        open(inst.db, "wb").write(data[: max(4096, len(data) // 2) + 123])
    else:
        open(inst.db, "wb").write(b"this is not a database " * 400)
    before_hash = hashlib.sha256(open(inst.db, "rb").read()).hexdigest()
    started = inst.start(wait=False)
    try:
        inst.p.wait(timeout=30); code = inst.p.returncode
    except subprocess.TimeoutExpired:
        code = None; inst.kill()
    outtxt = read(inst.out)
    same = hashlib.sha256(open(inst.db, "rb").read()).hexdigest() == before_hash
    for ext in ("-wal", "-shm"):
        pass
    clear = code not in (None, 0) and ("WATIFY_APP_DB" in outtxt or "damaged" in outtxt.lower() or "corrupt" in outtxt.lower()) and "backup" in outtxt.lower()
    rec("C-01" if mode == "truncate" else "C-02", "M", f"a {'truncated' if mode == 'truncate' else 'garbage'} database file at start-up: refuses to start with a message that says the database is damaged and points to restoring a backup, and the original file is untouched", clear and same, (code, same, outtxt.strip().splitlines()[-1][:80] if outtxt.strip() else ""))
# missing/garbage whatsapp session row, real WhatsApp layer (never connects)
inst, cc = boot("session", 18967)
gidx = group_with(cc, "S1", [PH(50)])
inst.kill()
cx = sqlite3.connect(inst.db)
cols = cx.execute("pragma table_info(wa_session)").fetchall()
vals = {}
for _, name, typ, notnull, dflt, pk in cols:
    if notnull and dflt is None:
        vals[name] = 1 if "INT" in (typ or "").upper() else (b"garbage-not-a-session" if "BLOB" in (typ or "").upper() else "garbage")
cx.execute(f"insert or replace into wa_session ({','.join(vals)}) values ({','.join('?' * len(vals))})", list(vals.values())); cx.commit(); cx.close()
inst.real = True
ok = inst.start(secs=60)
time.sleep(6)
hs = Cl(inst, "10.8.4.1").call("GET", "/api/health")
alive = inst.p.poll() is None
rec("C-03", "S", "a corrupt saved WhatsApp session does not stop the app: it starts, serves data, and reports WhatsApp as not connected", ok and alive and hs[0] == 200 and hs[1].get("whatsapp") != "ready", (ok, hs[0], hs[1].get("whatsapp") if isinstance(hs[1], dict) else ""))
inst.kill()

# ======================================================= W: misbehaving WhatsApp layer
I, c = boot("wa", 18968)
gid = group_with(c, "WeirdGroup", ["+919876547777", "+919876543101", "+919876546666", "+919876543102"])
I.flag("weird")
st, j, _, _ = send(c, gid, "weird-test", 1, 1)
d = wait_status(c, j["id"], secs=30)
sts = [a["status"] for a in d.get("attempts", [])]
rec("W-01", "M", "unexpected exceptions from the WhatsApp layer (not just 'refused'): the job still finishes, the other recipients are still sent, the failures say why", d.get("status") == "failed" and sts.count("sent") == 2 and sts.count("failed") == 2 and all(a.get("error") for a in d.get("attempts", []) if a["status"] == "failed"), sts)
I.unflag("weird")
I.flag("slow", "5")
gidA = group_with(c, "SlowA", [PH(60), PH(61)])
gidB = group_with(c, "SlowB", [PH(62)])
_, ja, _, _ = send(c, gidA, "slow-A", 1, 1)
_, jb, _, _ = send(c, gidB, "slow-B", 1, 1)
time.sleep(2)
lat = [c.call("GET", "/api/groups")[3] for _ in range(5)]
da = wait_status(c, ja["id"], secs=40); db_ = wait_status(c, jb["id"], secs=40)
I.unflag("slow")
rec("W-02", "M", "a slow WhatsApp (5 s per message): the website stays responsive (<2 s) and a second job waits its turn and then runs", max(lat) < 2 and da.get("status") == "completed" and db_.get("status") == "completed", (round(max(lat), 2), da.get("status"), db_.get("status")))
I.flag("snapshot_err")
gidC = group_with(c, "SnapErr", [PH(70), PH(71)])
_, jc, _, _ = send(c, gidC, "snap-err", 1, 1)
dc = wait_status(c, jc["id"], secs=20)
I.unflag("snapshot_err")
rec("W-03", "S", "if the connection-state check itself blows up, the job still ends (failed with a reason) instead of staying 'running'", dc.get("status") in ("failed", "completed"), dc.get("status"))
I.flag("caps_err")
gidD = group_with(c, "CapsErr", [PH(72), PH(73)])
_, jd, _, _ = send(c, gidD, "caps-err", 1, 1)
dd = wait_status(c, jd["id"], secs=20)
I.unflag("caps_err")
rec("W-04", "S", "an unexpected error inside the job runner ends the job as failed with every recipient accounted for; the next job still runs", dd.get("status") == "failed" and "pending" not in [a["status"] for a in dd.get("attempts", [])], dd.get("status"))
gidE = group_with(c, "AfterErr", [PH(74)])
_, je, _, _ = send(c, gidE, "after-err", 1, 1)
de = wait_status(c, je["id"], secs=20)
rec("W-05", "S", "after all those faults a normal job still completes", de.get("status") == "completed", de.get("status"))

# ======================================================= X: concurrency
def par(fn, n, workers=20):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(fn, range(n)))


def cn(n):
    return Cl(I, f"10.8.5.{n % 250}")


sess = [cn(n) for n in range(30)]
for s_ in sess:
    s_.login()
rs = par(lambda n: sess[n].call("POST", "/api/groups", {"name": "Same Name"}), 30, 30)
codes = [r[0] for r in rs]
gl = [g for g in c.call("GET", "/api/groups")[1] if g["name"] == "Same Name"]
rec("X-01", "M", "30 parallel creates of the same group name: exactly one is made, the rest are 409, none is a 500", codes.count(201) == 1 and len(gl) == 1 and all(x in (201, 409) for x in codes), (codes.count(201), codes.count(409), [x for x in codes if x not in (201, 409)]))
gidX = group_with(c, "DupContact", [])
rs = par(lambda n: sess[n].call("POST", f"/api/groups/{gidX}/contacts", {"name": "Dup", "phone": "+919876500001"}), 20)
codes = [r[0] for r in rs]
rec("X-02", "S", "20 parallel adds of the same phone to one group: one is made, the rest are 409, none is a 500", codes.count(201) == 1 and all(x in (201, 409) for x in codes), (codes.count(201), sorted(set(codes))))
st, kk, _, _ = c.call("POST", "/api/keys", {"name": "racekey", "scopes": ["groups:read", "send:create", "jobs:read"], "expires_in_days": 1, "password": PW})
KEY = kk.get("secret", "")
gidK = group_with(c, "KeyGroup", [PH(80)])
def keysend(n):
    return Cl(I, f"10.8.6.{n}").call("POST", "/api/send", {"group_id": gidK, "message": "race msg", "schedule": "now", "min_delay_s": 1, "max_delay_s": 1}, headers={"X-API-Key": KEY, "Idempotency-Key": "race-key-0001"}, jar=False)
rs = par(keysend, 20)
codes = [r[0] for r in rs]
ids = {r[1].get("id") for r in rs if isinstance(r[1], dict) and r[1].get("id")}
nj = sqlite3.connect(I.db).execute("select count(*) from send_job where idempotency_key='race-key-0001'").fetchone()[0]
rec("X-03", "M", "20 parallel requests with the same Idempotency-Key: exactly one job exists, every caller gets that same job, none is a 500", nj == 1 and len(ids) == 1 and all(x in (200, 201, 202, 409) for x in codes), (nj, len(ids), sorted(set(codes))))
gidR = group_with(c, "RunningGroup", [PH(90), PH(91), PH(92)])
_, jr, _, _ = send(c, gidR, "delete-while-running", 2, 2)
time.sleep(2.5)
stdel = c.call("DELETE", f"/api/groups/{gidR}")[0]
dr = wait_status(c, jr["id"], secs=30)
rec("X-04", "M", "deleting a group while its job runs: refused cleanly (409), the job finishes, history is kept", stdel == 409 and dr.get("status") == "completed" and dr.get("group_name") == "RunningGroup", (stdel, dr.get("status")))
gids = [group_with(c, f"Mix{n}", [PH(100 + n)]) for n in range(6)]
def mixed(n):
    cc = sess[n % 30]
    g = gids[n % 6]
    op = n % 5
    if op == 0:
        return cc.call("POST", f"/api/groups/{g}/contacts", {"name": f"M{n}", "phone": f"+9198765{50000 + n}"}, timeout=30)[0]
    if op == 1:
        return cc.call("PATCH", f"/api/groups/{g}", {"name": f"Mix-renamed-{n}"}, timeout=30)[0]
    if op == 2:
        return cc.call("GET", f"/api/groups/{g}", timeout=30)[0]
    if op == 3:
        return cc.call("GET", "/api/jobs", timeout=30)[0]
    return cc.call("POST", "/api/groups", {"name": f"MixNew{n}"}, timeout=30)[0]
t0 = time.time(); codes = par(mixed, 150); el = time.time() - t0
bad = [x for x in codes if x >= 500 or x == 0]
rec("X-05", "S", "150 mixed parallel requests (create, rename, read, list): no 500, nothing hangs", not bad and el < 60, (len(bad), round(el, 1)))
I.kill()

# ======================================================= repeated graceful restarts keep one scheduler entry
I, c = boot("again", 18969)
gid = group_with(c, "Later", [PH(120)])
send(c, gid, "far-future", 1, 1, (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat())
for r in range(4):
    I.kill(); I.start(); c = Cl(I); c.login()
cnt_aps = sqlite3.connect(I.db).execute("select count(*) from apscheduler_jobs").fetchone()[0]
jobs = c.call("GET", "/api/jobs")[1]
rec("R-01", "S", "four restarts with a scheduled job waiting: still exactly one scheduler entry and one job, still scheduled", cnt_aps == 1 and len(jobs) == 1 and jobs[0]["status"] in ("scheduled", "pending"), (cnt_aps, len(jobs), jobs[0]["status"] if jobs else None))
I.kill()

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
