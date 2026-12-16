"""Throwaway UX environment: a seeded backend (fake WhatsApp layer) and the Next.js dev server, for browser checks.

usage: python ux_env.py CODE_ROOT FE_DIR SCRATCH PYTHON [BACKEND_PORT FRONTEND_PORT]
Seeds a test account, groups (20 contacts with long names and emoji), and jobs in every state, then runs both
servers until the file SCRATCH/stop appears (or the process is killed). Writes SCRATCH/env.json with the login.
Never talks to WhatsApp; never touches the live app (ports default 18991 / 18990).
"""
import hashlib, json, os, shutil, sqlite3, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone

CODE, FE, SCR, PY = sys.argv[1:5]
BP = int(sys.argv[5]) if len(sys.argv) > 5 else 18991
FP = int(sys.argv[6]) if len(sys.argv) > 6 else 18990
HERE = os.path.dirname(os.path.abspath(__file__))
BACK = os.path.join(CODE, "backend")
SECRET = hashlib.sha256(b"ux-eval").hexdigest()
PW = "Throwaway-" + "Uu7Qm" + "-pass-23"
USER = "uxowner"
os.makedirs(SCR, exist_ok=True)
DB = os.path.join(SCR, "app.db")
LOG = os.path.join(SCR, "backend.log")
FLAGS = os.path.join(SCR, "flags")
for p in (DB, DB + "-wal", DB + "-shm", os.path.join(SCR, "w.db")):
    if os.path.exists(p):
        os.remove(p)
shutil.rmtree(FLAGS, ignore_errors=True); os.makedirs(FLAGS)
if os.path.exists(os.path.join(SCR, "stop")):
    os.remove(os.path.join(SCR, "stop"))

env = dict(os.environ)
env.update(WATIFY_SESSION_ENCRYPTION_KEY="", WATIFY_APP_DB=DB, WATIFY_WHATSAPP_DB=os.path.join(SCR, "w.db"), WATIFY_LOG_FILE=LOG, WATIFY_APP_SECRET=SECRET,
           WATIFY_WA_AUTO_CONNECT="false", WATIFY_RATE_LIMIT_SEND="100000/minute", WATIFY_KEY_MIN_DELAY_S="1",
           WATIFY_CORS_ORIGIN=f"http://localhost:{FP}", PYTHONIOENCODING="utf-8", REAL="0")
LAUNCH = os.path.join(HERE, "..", "_shared", "robust_server.py")


def backend():
    return subprocess.Popen([PY, "-X", "utf8", LAUNCH, BACK, str(BP), os.path.join(SCR, "sent.jsonl"), FLAGS], env=env,
                            stdout=open(os.path.join(SCR, "backend.out"), "a"), stderr=subprocess.STDOUT)


def wait(url, secs=60):
    for _ in range(secs):
        try:
            urllib.request.urlopen(url, timeout=2).read()
            return True
        except Exception:
            time.sleep(1)
    return False


def api(method, path, body=None, cookie=None):
    h = {"Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest", "X-Forwarded-For": "10.9.0.1"}
    if cookie:
        h["Cookie"] = cookie
    r = urllib.request.Request(f"http://127.0.0.1:{BP}{path}", data=json.dumps(body).encode() if body is not None else None, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=30) as x:
            raw = x.read().decode()
            ck = "; ".join(v.split(";")[0] for k, v in x.headers.items() if k.lower() == "set-cookie")
            return x.status, (json.loads(raw) if raw else {}), ck
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:200], ""


b = backend()
assert wait(f"http://127.0.0.1:{BP}/api/health"), "backend did not start"
api("POST", "/api/auth/register", {"username": USER, "password": PW})
st, _, cookie = api("POST", "/api/auth/login", {"username": USER, "password": PW})
assert st == 200, st

NAMES = ["Asha Raman", "Bhaskar Iyer", "Chitra Venkataraman-Subramanian-Krishnamurthy", "Deepak 🚀", "Esha", "Farhan Qureshi",
         "Gita 💐 Menon", "Hari", "Indira Nair", "Jai", "Kavya", "Lakshmi Narasimhan", "Mohan", "Nandini", "Omar", "Priya",
         "Quincy", "Rashmi", "Suresh", "Tara 🌟"]
st, g1, _ = api("POST", "/api/groups", {"name": "Bootcamp Jan"}, cookie)
st, g2, _ = api("POST", "/api/groups", {"name": "Webinar: Spring Launch 🚀 with a very long group name to test wrapping"}, cookie)
st, g3, _ = api("POST", "/api/groups", {"name": "Empty group"}, cookie)
ids = []
for i, n in enumerate(NAMES):
    st, c, _ = api("POST", f"/api/groups/{g1['id']}/contacts", {"name": n, "phone": f"+9198765{43210 + i}"}, cookie)
    ids.append(c["id"] if isinstance(c, dict) else None)
for i in range(3):
    api("POST", f"/api/groups/{g2['id']}/contacts", {"name": f"Webinar guest {i + 1}", "phone": f"+9199000{11110 + i}"}, cookie)
api("POST", "/api/optout", {"phone": "+919876543215"}, cookie)
b.kill(); b.wait()

now = datetime.now(timezone.utc).replace(tzinfo=None)
fmt = lambda d: d.strftime("%Y-%m-%d %H:%M:%S.%f")  # noqa: E731
cx = sqlite3.connect(DB)
cids = [r[0] for r in cx.execute("select id from contact where group_id=? order by id", (g1["id"],))]
LONGMSG = ("Hello everyone 👋 Our January bootcamp starts this Saturday at 10:00. Please bring your laptop and charger. "
           "Reply STOP to opt out. https://example.com/a/very/long/link/that/does/not/break/at/spaces/and/keeps/going/and/going/and/going " * 2)


def job(msg, status, mins_ago, group=g1["id"], gname="Bootcamp Jan", sched=None, key=None, resend=None):
    t = now - timedelta(minutes=mins_ago)
    cur = cx.execute("insert into send_job (group_id, message, status, scheduled_at, started_at, finished_at, min_delay_s, max_delay_s, created_at, api_key_id, group_name, resend_of_job_id) values (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (group, msg, status, fmt(sched) if sched else None, fmt(t) if status not in ("scheduled", "awaiting_approval", "pending") else None,
                      fmt(t + timedelta(minutes=2)) if status in ("completed", "failed", "cancelled") else None, 1, 3, fmt(t), key, gname, resend))
    return cur.lastrowid


def att(j, i, status, err=None, erased=False):
    cx.execute("insert into send_attempt (job_id, contact_id, status, sent_at, error, message_id, phone_e164, contact_name) values (?,?,?,?,?,?,?,?)",
               (j, cids[i], status, fmt(now) if status == "sent" else None, err, "3EB0ABCDEF%04d" % i if status == "sent" else None,
                None if erased else f"+9198765{43210 + i}", "(erased)" if erased else NAMES[i]))


j1 = job("Bootcamp starts Saturday at 10 AM. Bring a laptop.", "completed", 300)
for i in range(10):
    att(j1, i, "sent")
j2 = job(LONGMSG, "failed", 120)  # partly accepted: raw status failed
for i in range(5):
    att(j2, i, "sent")
att(j2, 5, "failed", "not on whatsapp"); att(j2, 6, "failed", "wa_not_ready:disconnected")
att(j2, 7, "unconfirmed", "send_timeout: no answer from WhatsApp in 30s (it may still be delivered)")
att(j2, 8, "skipped", "opted_out")
j3 = job("Reminder: workshop tomorrow", "failed", 90)  # nothing accepted, all failed
for i in range(4):
    att(j3, i, "failed", "relink_needed")
j4 = job("Erased-person job", "completed", 60)
att(j4, 0, "sent"); att(j4, 1, "sent", erased=True); att(j4, 2, "sent")
j5 = job("Scheduled promotion for next week", "scheduled", 5, sched=now + timedelta(days=2))
for i in range(6):
    att(j5, i, "pending")
j6 = job("Held for approval by an agent", "awaiting_approval", 30, key=1)
for i in range(6):
    att(j6, i, "pending")
j7 = job("Cancelled message", "cancelled", 200)
att(j7, 0, "skipped", "cancelled")
j8 = job("Missed while the app was down", "missed", 400)
att(j8, 0, "skipped", "interrupted: nothing was sent")
for k in range(12):
    jj = job(f"Filler announcement {k + 1}", "completed", 600 + k * 40)
    for i in range(3):
        att(jj, i, "sent")
# 230 more jobs in the last 24 hours, so counts that come from the newest 200 jobs are visibly wrong
for k in range(230):
    jj = job(f"Bulk {k + 1}", "completed", 700 + k * 3)
    att(jj, k % 20, "sent")
cx.commit(); cx.close()

cx = sqlite3.connect(DB)
sent24 = cx.execute("select count(*) from send_attempt a join send_job j on j.id=a.job_id where a.status='sent' and j.created_at >= ?", (fmt(now - timedelta(hours=24)),)).fetchone()[0]
created = [r[0].replace(" ", "T") + "Z" for r in cx.execute("select created_at from send_job")]
cx.close()
os.makedirs(os.path.join(FE, "public"), exist_ok=True)
json.dump({"sent24h": sent24, "jobs_created": created, "groups": 3}, open(os.path.join(FE, "public", "ux_expect.json"), "w"))
b = backend()
assert wait(f"http://127.0.0.1:{BP}/api/health"), "backend restart failed"
fe_env = dict(os.environ, NEXT_PUBLIC_API_BASE=f"http://localhost:{BP}", NEXT_TELEMETRY_DISABLED="1", PORT=str(FP))
f = subprocess.Popen(["npm", "run", "dev", "--", "-p", str(FP), "-H", "127.0.0.1"], cwd=FE, env=fe_env, shell=(os.name == "nt"),
                     stdout=open(os.path.join(SCR, "frontend.out"), "a"), stderr=subprocess.STDOUT)
ok = wait(f"http://127.0.0.1:{FP}/login", 120)
json.dump({"backend": BP, "frontend": FP, "user": USER, "password": PW, "ready": ok, "groups": [g1["id"], g2["id"], g3["id"]]}, open(os.path.join(SCR, "env.json"), "w"))
print("READY" if ok else "FRONTEND-FAILED", flush=True)
while not os.path.exists(os.path.join(SCR, "stop")) and b.poll() is None:
    time.sleep(2)
b.kill()
subprocess.run(["taskkill", "/PID", str(f.pid), "/F", "/T"], capture_output=True)
