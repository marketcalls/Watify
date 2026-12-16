"""Restart-safety eval: what happens to jobs when the backend dies or is down.

Starts real backend processes (uvicorn) on a throwaway database, hard-kills
them (TerminateProcess, same as a crash or power cut), restarts them, and
inspects the jobs. WhatsApp is not linked in these runs, so sends fail at the
WhatsApp step; what is being measured is job bookkeeping.

Run from backend/:   python ../evals/restart/restart_eval.py out.json
Takes about 4 minutes. Uses port 18820 and a temp directory; touches nothing else.
"""
import datetime as dt
import http.client
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BACKEND = Path.cwd()
PORT = 18820
PW = "RestartEval-2026-Qm7"
SECRET, KEY = "b" * 64, "c" * 64
GRACE = 6  # seconds a job may be late (new code reads WATIFY_MISSED_JOB_GRACE_S)
RES = []


def call(method, path, body=None, ck=None):
    h = {"X-Requested-With": "XMLHttpRequest"}
    if ck:
        h["Cookie"] = "; ".join(f"{k}={v}" for k, v in ck.items())
    d = None
    if body is not None:
        d = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
    c.request(method, path, body=d, headers=h)
    r = c.getresponse()
    t = r.read().decode("utf-8", "replace")
    sc = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]
    c.close()
    try:
        js = json.loads(t) if t[:1] in ("{", "[") else None
    except Exception:  # noqa: BLE001
        js = None
    return r.status, js, sc


class Site:
    def __init__(self, name, grace=GRACE):
        self.dir = tempfile.mkdtemp(prefix=f"watify_rs_{name}_")
        self.db = os.path.join(self.dir, "app.db")
        self.grace = grace
        self.proc = None
        self.ck = None

    def start(self):
        env = dict(os.environ, WATIFY_APP_DB=self.db, WATIFY_WHATSAPP_DB=os.path.join(self.dir, "wa.db"),
                   WATIFY_LOG_FILE=os.path.join(self.dir, "log.txt"), WATIFY_CORS_ORIGIN="http://localhost:3000",
                   WATIFY_APP_SECRET=SECRET, WATIFY_API_KEY=KEY, WATIFY_RATE_LIMIT_SEND="100000/minute",
                   WATIFY_MISSED_JOB_GRACE_S=str(self.grace), WATIFY_SESSION_ENCRYPTION_KEY="")
        out = open(os.path.join(self.dir, "uv.out"), "ab")
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT)],
                                     cwd=BACKEND, env=env, stdout=out, stderr=out)
        for _ in range(60):
            try:
                if call("GET", "/api/health")[0] == 200:
                    return
            except OSError:
                pass
            time.sleep(0.5)
        raise RuntimeError("backend did not start")

    def crash(self):
        self.proc.kill()
        self.proc.wait()
        time.sleep(1)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()

    def login_or_register(self):
        s, js, sc = call("POST", "/api/auth/register", {"username": "owner", "password": PW})
        assert s == 201, (s, js)
        self.ck = {x.split("=", 1)[0]: x.split("=", 1)[1].split(";", 1)[0] for x in sc}

    def group(self, n=3):
        gid = call("POST", "/api/groups", {"name": "g"}, self.ck)[1]["id"]
        for i in range(n):
            s, js, _ = call("POST", f"/api/groups/{gid}/contacts", {"name": f"c{i}", "phone": f"+9198000{i:05d}"}, self.ck)
            assert s == 201, (s, js)
        return gid

    def send(self, gid, schedule="now", delay=20):
        s, js, _ = call("POST", "/api/send", {"group_id": gid, "message": "restart eval", "schedule": schedule,
                                              "min_delay_s": delay, "max_delay_s": delay}, self.ck)
        assert s in (200, 201, 202), (s, js)
        return js["id"]

    def job(self, jid):
        s, js, _ = call("GET", f"/api/jobs/{jid}", None, self.ck)
        return js

    def sql(self, q, args=()):
        c = sqlite3.connect(self.db, timeout=10)
        try:
            r = c.execute(q, args).fetchall()
            c.commit()
            return r
        finally:
            c.close()

    def insert_job(self, gid, status, age_s, scheduled=None):
        created = (dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(seconds=age_s)).strftime("%Y-%m-%d %H:%M:%S.%f")
        self.sql("insert into send_job (group_id,message,status,scheduled_at,min_delay_s,max_delay_s,created_at) values (?,?,?,?,?,?,?)",
                 (gid, "inserted", status, scheduled, 5, 5, created))
        return self.sql("select max(id) from send_job")[0][0]


def iso(secs):
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=secs)).strftime("%Y-%m-%dT%H:%M:%SZ")


def rec(i, tier, desc, ok, actual):
    RES.append(dict(id=i, tier=tier, desc=desc, result="PASS" if ok else "FAIL", actual=str(actual)[:300]))
    print(f"{i:6s} {tier} {'PASS' if ok else 'FAIL'}  {desc}  | {str(actual)[:200]}", flush=True)


def attempts(j):
    return [(a["status"], a.get("error")) for a in (j or {}).get("attempts", [])]


sites = []
try:
    # ---- A. backend killed while a job is running -------------------------
    A = Site("A"); sites.append(A); A.start(); A.login_or_register()
    jid = A.send(A.group(3), "now", delay=20)
    for _ in range(30):
        if (A.job(jid) or {}).get("status") == "running":
            break
        time.sleep(0.5)
    was_running = (A.job(jid) or {}).get("status") == "running"
    time.sleep(2)
    A.crash(); A.start()
    j = A.job(jid)
    rec("RS-00", "S", "precondition: job was running when the backend was killed", was_running, (j or {}).get("status"))
    rec("RS-01", "M", "after restart the interrupted job is not left 'running'", j["status"] != "running", j["status"])
    rec("RS-02", "M", "its unsent recipients are not left 'pending'", all(s != "pending" for s, _ in attempts(j)), attempts(j))
    rec("RS-03", "S", "the interrupted recipients say why (interrupted)", any("interrupt" in (e or "").lower() for _, e in attempts(j)), attempts(j))
    rec("RS-04", "S", "the interrupted job has a finished time", j.get("finished_at") is not None, j.get("finished_at"))
    time.sleep(4)
    j2 = A.job(jid)
    rec("RS-05", "M", "the interrupted job is not resumed (no repeat sends)", j2["status"] != "running" and attempts(j2) == attempts(j), f"{j2['status']} {attempts(j2)}")
    A.stop()

    # ---- B. job due while the backend was down, later than the grace -------
    B = Site("B"); sites.append(B); B.start(); B.login_or_register()
    jid = B.send(B.group(2), iso(10), delay=5)
    B.crash()
    time.sleep(10 + GRACE + 4)  # now ~ GRACE+4 s past due
    B.start(); time.sleep(3)
    j = B.job(jid)
    rec("RS-06", "M", "a job missed by more than the grace is marked 'missed', not run and not left 'scheduled'", j["status"] == "missed" and not attempts(j), f"{j['status']} attempts={len(attempts(j))}")
    s, _, _ = call("DELETE", f"/api/jobs/{jid}", None, B.ck)
    rec("RS-07", "S", "a missed job is final (cancel says already terminal)", s == 409, s)
    B.stop()

    # ---- C. job due during a short outage, inside the grace -----------------
    C = Site("C", grace=60); sites.append(C); C.start(); C.login_or_register()
    jid = C.send(C.group(2), iso(8), delay=5)
    C.crash(); time.sleep(10)
    C.start(); time.sleep(4)
    j = C.job(jid)
    rec("RS-08", "M", "a job late by less than the grace still runs after restart", j["status"] != "scheduled" and len(attempts(j)) > 0, f"{j['status']} attempts={len(attempts(j))}")
    C.stop()

    # ---- D. future job survives a restart (regression) ----------------------
    D = Site("D", grace=60); sites.append(D); D.start(); D.login_or_register()
    jid = D.send(D.group(2), iso(22), delay=5)
    D.crash(); D.start()
    j = D.job(jid)
    still = j["status"] == "scheduled"
    time.sleep(24)
    j = D.job(jid)
    rec("RS-09", "M", "a job due in the future survives a restart and fires on time (regression)", still and j["status"] != "scheduled" and len(attempts(j)) > 0, f"{j['status']} attempts={len(attempts(j))}")
    D.stop()

    # ---- E. cancelled job does not come back --------------------------------
    E = Site("E", grace=60); sites.append(E); E.start(); E.login_or_register()
    jid = E.send(E.group(2), iso(10), delay=5)
    call("DELETE", f"/api/jobs/{jid}", None, E.ck)
    E.crash(); E.start(); time.sleep(12)
    j = E.job(jid)
    rec("RS-10", "S", "a cancelled scheduled job stays cancelled and never sends", j["status"] == "cancelled" and not attempts(j), f"{j['status']} attempts={len(attempts(j))}")
    E.stop()

    # ---- F. jobs with no scheduler entry (lost, or crash between save and schedule)
    F = Site("F", grace=60); sites.append(F); F.start(); F.login_or_register()
    gid = F.group(2)
    F.crash()
    old_pending = F.insert_job(gid, "pending", age_s=7200)
    fresh_pending = F.insert_job(gid, "pending", age_s=5)
    done_ids = {s: F.insert_job(gid, s, age_s=9000) for s in ("completed", "failed", "cancelled")}
    F.start(); time.sleep(4)
    jo, jf = F.job(old_pending), F.job(fresh_pending)
    rec("RS-11", "M", "an old job that never got scheduled is marked 'missed', not pending forever", jo["status"] == "missed", jo["status"])
    rec("RS-12", "S", "a recent job that lost its schedule entry is queued and runs", jf["status"] != "pending" and len(attempts(jf)) > 0, f"{jf['status']} attempts={len(attempts(jf))}")
    unchanged = {s: F.job(i)["status"] for s, i in done_ids.items()}
    rec("RS-13", "M", "finished jobs are untouched by the startup check (regression)", unchanged == {s: s for s in done_ids}, unchanged)
    t0 = time.time(); F.crash(); F.start()
    rec("RS-14", "S", "a restart with nothing to repair is quick", time.time() - t0 < 15, f"{time.time()-t0:.1f}s")
    F.stop()
finally:
    for s_ in sites:
        s_.stop()

W = {"M": 3, "S": 2, "C": 1}
got = sum(W[x["tier"]] for x in RES if x["result"] == "PASS")
tot = sum(W[x["tier"]] for x in RES)
print(f"\n{sum(x['result']=='PASS' for x in RES)}/{len(RES)} pass, weighted {round(100*got/tot)}%, must-fails {[x['id'] for x in RES if x['tier']=='M' and x['result']!='PASS']}", flush=True)
json.dump(RES, open(sys.argv[1], "w"), indent=1)
