"""Send guard eval: pressing Send twice (double click, retry, two tabs) must not message everyone twice.

usage: send_guard_eval.py CODE_ROOT SCRATCH OUT_JSON PYTHON      (throwaway backends on 18972-18973, fake WhatsApp layer)
Weights M=3 S=2 C=1.

SG  the website's own sends: an identical send a moment after another is answered with the first job, not a second one
"""
import hashlib, http.cookiejar as cj, json, os, re, shutil, sqlite3, subprocess, sys, time, urllib.error, urllib.request

CODE, SCR, OUT, PY = sys.argv[1:5]
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
BACK = os.path.join(CODE, "backend")
LAUNCH = os.path.join(HERE, "..", "_shared", "robust_server.py")
SECRET = hashlib.sha256(b"send-guard-eval").hexdigest()
PW = "Throwaway-" + "Ss5Wp" + "-pass-31"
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

    def __init__(self, tag, port, backend, kind="fake", db=None, extra=None):
        self.extra = extra or {}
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
        e.update(WATIFY_APP_DB=self.db, WATIFY_WHATSAPP_DB=self.wadb, WATIFY_LOG_FILE=self.log, WATIFY_APP_SECRET=SECRET, PYTHONIOENCODING="utf-8", WATIFY_SESSION_ENCRYPTION_KEY="", WATIFY_RATE_LIMIT_SEND="100000/minute", WATIFY_DAILY_CAP_GLOBAL="100000", **self.extra)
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




import concurrent.futures as cf
import datetime as dt


def mk(inst, name, n=2):
    c = Cl(inst)
    c.call("POST", "/api/auth/register", {"username": "sguard", "password": PW})
    c.call("POST", "/api/auth/login", {"username": "sguard", "password": PW})
    g = c.call("POST", "/api/groups", {"name": name})[1]["id"]
    for i in range(n):
        c.call("POST", f"/api/groups/{g}/contacts", {"name": f"P{i}", "phone": f"+9198111000{i:02d}"})
    return c, g


def future(hours=24):
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def jobs(c):
    st, body, hd = c.call("GET", "/api/jobs?limit=200")
    return body if isinstance(body, list) else []


A = Inst("a", 18972, BACK, extra={"WATIFY_DUPLICATE_SEND_WINDOW_S": "4"})
assert A.start(), read(A.out)[-600:]
c, g = mk(A, "sg-a")
# hold every job (scheduled far ahead) so nothing actually runs
when = future()
r1 = c.call("POST", "/api/send", {"group_id": g, "message": "double-click test", "schedule": when})
r2 = c.call("POST", "/api/send", {"group_id": g, "message": "double-click test", "schedule": when})
same = r1[0] == 201 and r2[0] in (200, 201) and isinstance(r1[1], dict) and isinstance(r2[1], dict) and r1[1].get("id") == r2[1].get("id")
rec("SG-01", "M", "the same send twice in a moment gives one job; the second answer is the first job (200, Idempotent-Replay)",
    same and r2[0] == 200 and r2[2].get("idempotent-replay") == "true", f"{r1[0]} job {r1[1].get('id') if isinstance(r1[1], dict) else r1[1]}; {r2[0]} job {r2[1].get('id') if isinstance(r2[1], dict) else r2[1]}")
n0 = len(jobs(c))

def go(_):
    return c.call("POST", "/api/send", {"group_id": g, "message": "parallel test", "schedule": when})
with cf.ThreadPoolExecutor(10) as ex:
    out = list(ex.map(go, range(10)))
ids = {o[1].get("id") for o in out if isinstance(o[1], dict) and "id" in o[1]}
codes = sorted({o[0] for o in out})
rec("SG-02", "M", "ten identical sends at once (two tabs, a retry storm) make exactly one job and no error", len(ids) == 1 and set(codes) <= {200, 201}, f"{len(ids)} job(s), statuses {codes}")
r3 = c.call("POST", "/api/send", {"group_id": g, "message": "another message", "schedule": when})
r4 = c.call("POST", "/api/send", {"group_id": g, "message": "double-click test", "schedule": future(48)})
rec("SG-03", "S", "a different message, or the same message at a different time, is a new job", r3[0] == 201 and r4[0] == 201 and r3[1].get("id") != r1[1].get("id") and r4[1].get("id") != r1[1].get("id"), f"{r3[0]} {r4[0]}")
g2 = c.call("POST", "/api/groups", {"name": "sg-a2"})[1]["id"]
c.call("POST", f"/api/groups/{g2}/contacts", {"name": "Z", "phone": "+919811100090"})
r5 = c.call("POST", "/api/send", {"group_id": g2, "message": "double-click test", "schedule": when})
rec("SG-04", "S", "the same message to a different group is a new job", r5[0] == 201 and r5[1].get("id") != r1[1].get("id"), r5[0])
time.sleep(4.5)
r6 = c.call("POST", "/api/send", {"group_id": g, "message": "double-click test", "schedule": when})
rec("SG-05", "S", "after the short window the owner can deliberately send the same message again", r6[0] == 201 and r6[1].get("id") != r1[1].get("id"), f"{r6[0]}")
jid = r6[1].get("id")
c.call("DELETE", f"/api/jobs/{jid}")
r7 = c.call("POST", "/api/send", {"group_id": g, "message": "double-click test", "schedule": when})
rec("SG-06", "S", "a cancelled job does not block sending it again straight away", r7[0] == 201 and r7[1].get("id") != jid, f"{r7[0]}")
body = json.dumps(r2[1]) if isinstance(r2[1], dict) else ""
rec("SG-07", "C", "the repeated answer is the normal job record (so the page shows it without special handling)", isinstance(r2[1], dict) and {"id", "status", "group_id"} <= set(r2[1]), sorted(r2[1])[:6] if isinstance(r2[1], dict) else r2[1])
st, sm, _ = c.call("GET", "/api/jobs/summary")
n_after = len(jobs(c))
rec("SG-08", "S", "the repeats were not counted: the list holds one job per distinct send", n_after - n0 == 6, f"{n0} -> {n_after} jobs (expected +6: parallel 1, other message, other time, other group, and two deliberate re-sends)")

B = Inst("b", 18973, BACK, extra={"WATIFY_DUPLICATE_SEND_WINDOW_S": "0"})
assert B.start(), read(B.out)[-600:]
cb, gb = mk(B, "sg-b")
x1 = cb.call("POST", "/api/send", {"group_id": gb, "message": "same", "schedule": when})
x2 = cb.call("POST", "/api/send", {"group_id": gb, "message": "same", "schedule": when})
rec("SG-09", "C", "the owner can switch the guard off (WATIFY_DUPLICATE_SEND_WINDOW_S=0)", x1[0] == 201 and x2[0] == 201 and x1[1].get("id") != x2[1].get("id"), f"{x1[0]} {x2[0]}")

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
