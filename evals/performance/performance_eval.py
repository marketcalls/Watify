"""Performance eval: latency vs data size, query counts, plans, startup, load, memory, bundle, polling.

usage: performance_eval.py CODE_ROOT SCRATCH OUT_JSON PYTHON FRONTEND_BUILD_DIR
Throwaway backend (ports 18971..), fake WhatsApp, seeded database. Weights M=3 S=2 C=1.
"""
import gzip, hashlib, http.cookiejar as cj, json, os, random, re, sqlite3, statistics, subprocess, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

CODE, SCR, OUT, PY, FEB = sys.argv[1:6]
HERE = os.path.dirname(os.path.abspath(__file__))
BACK = os.path.join(CODE, "backend")
LAUNCH = os.path.join(HERE, "perf_server.py")
SECRET = hashlib.sha256(b"performance-eval").hexdigest()
PW = "Throwaway-" + "Pp5Tn" + "-pass-64"
XHR = {"X-Requested-With": "XMLHttpRequest"}
results, procs = [], []
os.makedirs(SCR, exist_ok=True)
PORT = 18971
DB = os.path.join(SCR, "perf.db")
random.seed(7)


def rec(cid, tier, desc, ok, actual=""):
    r = "PASS" if ok is True else ("PARTIAL" if ok == "partial" else "FAIL")
    results.append(dict(id=cid, tier=tier, desc=desc, result=r, actual=str(actual)[:220]))
    print(f"{cid:6s} {tier} {r:7s} {desc}  | {str(actual)[:120]}", flush=True)


def start():
    e = dict(os.environ)
    e.update(WATIFY_SESSION_ENCRYPTION_KEY="", WATIFY_APP_DB=DB, WATIFY_WHATSAPP_DB=os.path.join(SCR, "w.db"), WATIFY_LOG_FILE=os.path.join(SCR, "log.txt"), WATIFY_APP_SECRET=SECRET,
             WATIFY_WA_AUTO_CONNECT="false", WATIFY_RATE_LIMIT_SEND="100000/minute", PYTHONIOENCODING="utf-8")
    t0 = time.time()
    p = subprocess.Popen([PY, "-X", "utf8", LAUNCH, BACK, str(PORT)], env=e, stdout=open(os.path.join(SCR, "out.txt"), "a"), stderr=subprocess.STDOUT)
    procs.append(p)
    for _ in range(120):
        if p.poll() is not None:
            return p, None
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=2).read()
            return p, time.time() - t0
        except Exception:
            time.sleep(0.25)
    return p, None


class Cl:
    def __init__(self, ip="10.7.0.1"):
        self.ip, self.jar = ip, cj.CookieJar()

    def call(self, method, path, body=None, headers=None, jar=True, timeout=120):
        op = urllib.request.build_opener(*([urllib.request.HTTPCookieProcessor(self.jar)] if jar else []))
        h = {"Content-Type": "application/json", "X-Forwarded-For": self.ip, **XHR, **(headers or {})}
        data = json.dumps(body).encode() if body is not None else None
        t0 = time.time()
        try:
            with op.open(urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, method=method, headers=h), timeout=timeout) as x:
                raw, code = x.read(), x.status
        except urllib.error.HTTPError as e:
            raw, code = e.read(), e.code
        except Exception as e:  # noqa: BLE001
            return 0, str(e), 0, time.time() - t0
        el = time.time() - t0
        try:
            return code, json.loads(raw), len(raw), el
        except Exception:
            return code, raw, len(raw), el


def med_ms(c, path, n=5):
    c.call("GET", path)  # warm
    ts = [c.call("GET", path)[3] for _ in range(n)]
    return round(statistics.median(ts) * 1000)


def kill(p):
    if p and p.poll() is None:
        p.kill(); p.wait()


def ts(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S.%f")


# ------------------------------------------------------------------ seeding (direct SQL, app stopped)
def seed(upto_jobs):
    con = sqlite3.connect(DB)
    n_groups = con.execute("select count(*) from friend_group").fetchone()[0]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if n_groups < 300:
        for g in range(n_groups, 300):
            con.execute("insert into friend_group (name, created_at) values (?,?)", (f"Seed group {g:04d}", ts(now - timedelta(days=400))))
            gid = con.execute("select max(id) from friend_group").fetchone()[0]
            con.executemany("insert into contact (group_id, name, phone_e164, created_at) values (?,?,?,?)",
                            [(gid, f"Person {g}-{k}", f"+9199{g:03d}{k:05d}", ts(now - timedelta(days=399))) for k in range(20)])
        con.executemany("insert into opt_out (phone_e164, created_at, source, note) values (?,?,?,?)",
                        [(f"+9188{i:07d}", ts(now), "owner", "") for i in range(3000)])
        for k in range(6):
            con.execute("insert into api_key (name, prefix, key_hash, scopes, created_at) values (?,?,?,?,?)",
                        (f"seed key {k}", "wfy_seed", hashlib.sha256(f"k{k}".encode()).hexdigest(), "groups:read", ts(now)))
        con.executemany("insert into api_audit (ts, key_id, key_name, method, path, scope, status, ip) values (?,?,?,?,?,?,?,?)",
                        [(ts(now - timedelta(minutes=i)), 1 + i % 6, f"seed key {i % 6}", "POST", "/api/groups", "groups:write", 201, "10.0.0.1") for i in range(50000)])
    have = con.execute("select count(*) from send_job").fetchone()[0]
    gids = [r[0] for r in con.execute("select id from friend_group")]
    contacts = {}
    for gid, cid, ph, nm in con.execute("select group_id, id, phone_e164, name from contact"):
        contacts.setdefault(gid, []).append((cid, ph, nm))
    for j in range(have, upto_jobs):
        gid = random.choice(gids)
        created = now - timedelta(minutes=(upto_jobs - j) * 7)
        status = random.choices(["completed", "failed", "missed", "cancelled"], [80, 14, 4, 2])[0]
        cur = con.execute(
            "insert into send_job (group_id, message, status, started_at, finished_at, min_delay_s, max_delay_s, created_at, api_key_id, group_name) values (?,?,?,?,?,?,?,?,?,?)",
            (gid, "Hello from the seed run, this is a realistic message of moderate length. " * 2, status, ts(created), ts(created + timedelta(minutes=2)), 3, 30, ts(created),
             random.choice([None, None, None, 1 + j % 6]), f"Seed group {gid}"))
        jid = cur.lastrowid
        cl = contacts[gid]
        pick = cl if j % 10 == 0 else cl[:5]
        rows = []
        for cid, ph, nm in pick:
            st = random.choices(["sent", "failed", "unconfirmed", "skipped"], [88, 8, 3, 1])[0]
            rows.append((jid, cid, st, ts(created) if st == "sent" else None, None if st == "sent" else "seed error", "3EB0SEED" if st == "sent" else None, ph, nm))
        con.executemany("insert into send_attempt (job_id, contact_id, status, sent_at, error, message_id, phone_e164, contact_name) values (?,?,?,?,?,?,?,?)", rows)
    con.commit(); con.close()


# ------------------------------------------------------------------ boot once to create the schema and the owner
p, _ = start()
assert _ is not None, open(os.path.join(SCR, "out.txt")).read()[-500:]
c = Cl()
c.call("POST", "/api/auth/register", {"username": "perfowner", "password": PW})
kill(p)
seed(2000)
p, boot2k = start()
c = Cl(); t0 = time.time(); lc = c.call("POST", "/api/auth/login", {"username": "perfowner", "password": PW}); login_ms = round((time.time() - t0) * 1000)
list2k = med_ms(c, "/api/jobs")
kill(p)
seed(10000)
p, boot10k = start()
assert boot10k is not None, open(os.path.join(SCR, "out.txt")).read()[-500:]
c = Cl(); c.call("POST", "/api/auth/login", {"username": "perfowner", "password": PW})
size = os.path.getsize(DB)

# ------------------------------------------------------------------ latency
list10k = med_ms(c, "/api/jobs")
rec("P-01", "M", "job list (History, 200 rows) at 10,000 jobs answers in under 300 ms", list10k < 300, f"{list10k} ms (2,000 jobs: {list2k} ms)")
rec("P-02", "M", "job list at 2,000 jobs answers in under 300 ms (the size the owner will actually reach first)", list2k < 300, f"{list2k} ms")
l500 = med_ms(c, "/api/jobs?limit=500")
rec("P-03", "S", "the largest allowed page (limit=500) answers in under 600 ms", l500 < 600, f"{l500} ms")
st, jl, _, _ = c.call("GET", "/api/jobs?limit=50")
big = next((j["id"] for j in jl if j["counts"]["total"] >= 20), jl[0]["id"])
det = med_ms(c, f"/api/jobs/{big}")
rec("P-04", "M", "job detail with 20 recipients answers in under 200 ms", det < 200, f"{det} ms")
gl = med_ms(c, "/api/groups")
rec("P-05", "M", "group list with 300 groups answers in under 300 ms", gl < 300, f"{gl} ms")
gid = c.call("GET", "/api/groups")[1][0]["id"]
gd = med_ms(c, f"/api/groups/{gid}")
rec("P-06", "S", "group detail (20 contacts) answers in under 200 ms", gd < 200, f"{gd} ms")
fl = max(med_ms(c, "/api/jobs?status=failed"), med_ms(c, f"/api/jobs?group_id={gid}"), med_ms(c, "/api/jobs?before=5000&limit=100"))
rec("P-07", "S", "filtered and paged job lists (status, group, before) answer in under 300 ms", fl < 300, f"{fl} ms")
au, ky = med_ms(c, "/api/audit?limit=100"), med_ms(c, "/api/keys")
rec("P-08", "S", "audit log (50,000 rows) page and key list answer in under 300 ms", au < 300 and ky < 300, f"audit {au} ms, keys {ky} ms")
s1 = c.call("GET", "/api/jobs?limit=100000")[0]
s2 = c.call("GET", "/api/audit?limit=100000")[0]
gsize = c.call("GET", "/api/groups")[2]
jsize = c.call("GET", "/api/jobs")[2]
rec("P-09", "M", "nothing is unbounded: oversized limits are refused (422), the default job page is under 300 KB and the group list under 200 KB", s1 == 422 and s2 == 422 and jsize < 300_000 and gsize < 200_000, (s1, s2, jsize, gsize))
rec("P-10", "M", "start-up with 10,000 jobs of history is ready in under 10 s", boot10k < 10, f"{boot10k:.1f} s (2,000 jobs: {boot2k:.1f} s)")
rec("P-11", "S", "login answers in under 500 ms", login_ms < 500, f"{login_ms} ms")

# ------------------------------------------------------------------ queries
def queries(path):
    c.call("GET", "/__perf/reset")
    c.call("GET", path)
    return c.call("GET", "/__perf/stats")[1]


q1, q2 = queries("/api/jobs"), queries(f"/api/jobs/{big}")
rec("P-12", "M", "no query-per-row: the job list needs at most 10 SQL statements and job detail at most 12", q1["queries"] <= 10 and q2["queries"] <= 12, (q1["queries"], q2["queries"]))
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
bad = []
for path in ("/api/jobs", f"/api/jobs/{big}", "/api/jobs?status=failed", f"/api/jobs?group_id={gid}", "/api/groups", "/api/audit?limit=100", "/api/keys"):
    for stmt, params in queries(path)["statements"]:
        try:
            plan = " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + stmt, params))
        except Exception:
            continue
        # a rowid-ordered walk with LIMIT (api_audit by id) is fine; the big tables must not be scanned bare
        for m in re.finditer(r"(SCAN (send_job|send_attempt|contact|opt_out)(?! USING)[^|]*)", plan):
            bad.append((path, m.group(1)[:40]))
        if "USE TEMP B-TREE FOR ORDER BY" in plan and re.search(r"send_job|send_attempt|api_audit", plan):
            bad.append((path, "temp b-tree sort"))
con.close()
rec("P-13", "S", "hot queries use indexes: no full table scan or temporary sort on jobs, attempts or audit", not bad, sorted(set(bad))[:4])

# ------------------------------------------------------------------ load, memory, disk
def rss_mb(pid):
    r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    m = re.findall(r'"([\d,]+) K"', r)
    return int(m[-1].replace(",", "")) / 1024 if m else -1


cls = [Cl(f"10.7.1.{n}") for n in range(20)]
for x in cls:
    x.call("POST", "/api/auth/login", {"username": "perfowner", "password": PW})
t0 = time.time()
with ThreadPoolExecutor(21) as ex:
    futs = [ex.submit(x.call, "GET", "/api/jobs") for x in cls]
    time.sleep(0.2)
    ready = Cl("10.7.2.1").call("GET", "/api/ready", jar=False)
    health = Cl("10.7.2.2").call("GET", "/api/health", jar=False)
    codes = [f.result()[0] for f in futs]
total = time.time() - t0
rec("P-14", "S", "20 simultaneous History loads all succeed within 5 s, and /api/ready stays under 500 ms meanwhile", all(x == 200 for x in codes) and total < 5 and ready[3] < 0.5, (round(total, 1), round(ready[3] * 1000)))
mem = rss_mb(p.pid)
rec("P-15", "S", "server memory after the load stays under 400 MB", 0 < mem < 400, f"{mem:.0f} MB")
wal = os.path.getsize(DB + "-wal") if os.path.exists(DB + "-wal") else 0
rec("P-16", "S", "the write-ahead log stays under 64 MB (database file is %d MB)" % (size // 1e6), wal < 64e6, f"{wal/1e6:.1f} MB")
hm = med_ms(Cl("10.7.2.3"), "/api/health", 7)
rec("P-17", "S", "/api/health answers in under 50 ms (the website polls it every 3 s)", hm < 50, f"{hm} ms")
kill(p)

# ------------------------------------------------------------------ frontend
tot_gz, biggest = 0, 0
chunks = os.path.join(FEB, ".next", "static", "chunks")
if os.path.isdir(chunks):
    for dp, _, fs in os.walk(chunks):
        for f in fs:
            if f.endswith(".js"):
                g = len(gzip.compress(open(os.path.join(dp, f), "rb").read(), 6))
                tot_gz += g; biggest = max(biggest, g)
rec("F-01", "S", "all JavaScript the website can load is under 900 KB gzipped, and no single chunk over 250 KB", 0 < tot_gz < 900_000 and biggest < 250_000, f"total {tot_gz//1000} KB gz, largest {biggest//1000} KB")
fe = os.path.join(CODE, "frontend", "src")
uj = open(os.path.join(fe, "hooks", "useJobs.ts"), encoding="utf-8").read()
send_pg = open(os.path.join(fe, "app", "send", "page.tsx"), encoding="utf-8").read()
blk = uj.split("export function useJobs()", 1)[-1].split("async function", 1)[0]
adaptive = re.search(r"refreshInterval:\s*\(", blk) is not None
rec("F-02", "S", "the job list is not polled every 3 s forever: polling slows down when no job is active", adaptive, "")
rec("F-03", "S", "pages that do not show the job list (Send) do not poll it", "useJobs(" not in send_pg, "")

W_ = {"M": 3, "S": 2, "C": 1}; V = {"PASS": 1, "PARTIAL": .5, "FAIL": 0}
got = sum(W_[r["tier"]] * V[r["result"]] for r in results); tot = sum(W_[r["tier"]] for r in results)
mf = [r["id"] for r in results if r["tier"] == "M" and r["result"] != "PASS"]
print(f"\n{sum(r['result']=='PASS' for r in results)}/{len(results)} pass, weighted {round(100*got/tot)}%, must-fails {mf}")
json.dump(results, open(OUT, "w"), indent=1)
for q in procs:
    kill(q)
