"""WhatsApp connection-health eval: does Watify notice a lost link, say so,
try to recover, and refuse sends early with a clear reason?

Runs the REAL app.whatsapp.WaSingleton, app.sender and the FastAPI app against
a fake `wars` module scripted per scenario. No network, temp databases only.

From backend/:   uv run python ../evals/wa_health/wa_health_eval.py [results.json]
Exit code 1 if any check fails. Takes about 1-2 minutes.

Weights: M=3 S=2 C=1; PASS=1 PARTIAL=.5 FAIL=0.
"""
import json
import os
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

BACKEND = Path.cwd()
sys.path.insert(0, str(BACKEND))
TMP = tempfile.mkdtemp(prefix="watify_wahealth_")
os.environ.update(
    WATIFY_APP_DB=os.path.join(TMP, "app.db"),
    WATIFY_WHATSAPP_DB=os.path.join(TMP, "wa.db"),
    WATIFY_SESSION_ENCRYPTION_KEY="",
    WATIFY_LOG_FILE=os.path.join(TMP, "log.txt"),
    WATIFY_WA_AUTO_CONNECT="false",
    WATIFY_APP_SECRET="eval-" + os.urandom(16).hex(),
    # new tunables (ignored by older code): short so the eval is quick
    WATIFY_WA_RECONNECT_DELAYS="1,2",
    WATIFY_WA_PROBE_S="1",
)

SENT = []


class FakeWA:
    """One live instance at a time (the worker builds one)."""
    inst = None
    connect_mode = "ok"      # ok | qr | fail | slow
    callbacks: dict = {}

    def __init__(self, *a, **k):
        FakeWA.inst = self
        self.connected = False
        self.connects = 0

    @classmethod
    def from_bytes(cls, b):
        return cls()

    def _reg(name):
        def deco(self, fn):
            FakeWA.callbacks[name] = fn
            return fn
        return deco

    on_qr = _reg("qr"); on_connected = _reg("connected"); on_disconnect = _reg("disconnect")
    on_message = _reg("message"); on_pair_code = _reg("pair_code")

    def connect(self, *a):
        self.connects += 1
        m = FakeWA.connect_mode
        if m == "fail":
            raise RuntimeError("network unreachable")
        if m == "qr":                     # session no longer valid: wars asks for a fresh QR
            self.connected = False
            threading.Thread(target=lambda: FakeWA.callbacks["qr"]("QRCODE"), daemon=True).start()
            return
        self.connected = True
        threading.Thread(target=lambda: FakeWA.callbacks["connected"](), daemon=True).start()

    def disconnect(self):
        self.connected = False

    def is_connected(self):
        return self.connected

    def export_session(self):
        return b""

    def send(self, *args):
        if len(args) == 1:
            return "SELF"
        phone, text = args
        if not self.connected:
            raise RuntimeError("not connected")
        SENT.append((phone, text))
        return "ID-" + phone


fake = types.ModuleType("wars")
fake.WhatsApp = FakeWA
fake.__version__ = "fake"
fake.qr_to_data_url = lambda c: "data:,qr"
sys.modules["wars"] = fake

import http.cookiejar  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from app import db, sender  # noqa: E402
from app.models import Contact, FriendGroup, SendAttempt, SendJob  # noqa: E402
from app.whatsapp import WaSingleton  # noqa: E402

db.init_db()
import app.whatsapp as wmod  # noqa: E402

wmod.SEND_TIMEOUT_S = 2.0
sender.READY_WAIT_S = 4.0

results = []


def rec(cid, tier, desc, ok, actual):
    r = "PASS" if ok is True else ("PARTIAL" if ok == "partial" else "FAIL")
    results.append(dict(id=cid, tier=tier, desc=desc, result=r, actual=str(actual)[:200]))
    print(f"{cid:6s} {tier} {r:7s} {desc}  | {str(actual)[:120]}", flush=True)


def wait(cond, secs=8.0, step=0.1):
    t0 = time.time()
    while time.time() - t0 < secs:
        if cond():
            return True
        time.sleep(step)
    return False


def st():
    return WaSingleton.snapshot().state


def reset():
    """Bring the singleton and the fake to a clean 'connected' state."""
    FakeWA.connect_mode = "ok"
    WaSingleton._pref_set("wa_manual_disconnect", "0")
    if WaSingleton._worker is None or not WaSingleton._worker.is_alive():
        WaSingleton._ensure_worker()
        WaSingleton._ready_event.wait(10)
    if FakeWA.inst is None:
        WaSingleton.connect()
        wait(lambda: st() == "ready")
    FakeWA.inst.connected = True
    WaSingleton._set(state="ready", clear_qr=True, clear_error=True)
    with WaSingleton._state_lock:  # health state added by the fix; harmless on old code
        if hasattr(WaSingleton._state, "problem_code"):
            WaSingleton._state.problem_code = None
            WaSingleton._state.lost_at = None
    WaSingleton._recovering = False
    WaSingleton._reconnect_n = 0
    SENT.clear()


def drop(callback=True):
    FakeWA.inst.connected = False
    if callback:
        FakeWA.callbacks["disconnect"]()


# ---------------------------------------------------------------- boot
WaSingleton._ensure_worker()
WaSingleton._ready_event.wait(10)
WaSingleton.connect()
wait(lambda: st() == "ready")
reset()
import uvicorn  # noqa: E402

_app = __import__("app.main", fromlist=["app"]).app
_srv = uvicorn.Server(uvicorn.Config(_app, host="127.0.0.1", port=18880, log_level="warning", access_log=False))
threading.Thread(target=_srv.run, daemon=True).start()
wait(lambda: _srv.started, 15)


class _R:
    def __init__(self, code, raw, ctype):
        self.status_code, self.text, self.headers = code, raw, {"content-type": ctype}

    def json(self):
        return json.loads(self.text)


class _Client:
    def __init__(self):
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def _go(self, method, path, body=None):
        req = urllib.request.Request("http://127.0.0.1:18880" + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest"})
        try:
            with self.op.open(req, timeout=15) as r:
                return _R(r.status, r.read().decode(), r.headers.get("content-type", ""))
        except urllib.error.HTTPError as e:
            return _R(e.code, e.read().decode(), e.headers.get("content-type", ""))

    def get(self, path):
        return self._go("GET", path)

    def post(self, path, json=None):  # noqa: A002
        return self._go("POST", path, json)


client = _Client()
_pw = "Throwaway-" + "x9Qm2" + "-pass-77"
client.post("/api/auth/register", {"username": "wahealth", "password": _pw})
client.post("/api/auth/login", {"username": "wahealth", "password": _pw})


def state_json():
    r = client.get("/api/wa/state")
    return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else {})


# H-01 an unexpected disconnect is recorded as a LOST LINK, not a plain "disconnected"
reset()
drop()
FakeWA.connect_mode = "fail"      # keep it down so we can inspect
time.sleep(0.3)
code, js = state_json()
rec("H-01", "M", "an unexpected drop is reported as a lost link (flag + since time)",
    js.get("link_lost") is True and bool(js.get("lost_since")), f"{code} {js.get('state')} link_lost={js.get('link_lost')}")
rec("H-02", "M", "the state endpoint gives a human sentence for the problem",
    bool(js.get("problem")), js.get("problem"))

# H-03 the owner pressing Disconnect is NOT a lost link
reset()
WaSingleton.disconnect()
time.sleep(0.4)
code, js = state_json()
rec("H-03", "M", "a manual disconnect is not reported as a lost link", js.get("link_lost") is False and js.get("state") == "disconnected", f"{js.get('state')} link_lost={js.get('link_lost')}")

# H-04 automatic recovery after a drop
reset()
FakeWA.connect_mode = "ok"
n0 = FakeWA.inst.connects
drop()
ok = wait(lambda: st() == "ready", 8)
rec("H-04", "M", "after an unexpected drop Watify reconnects by itself", ok and FakeWA.inst.connects > n0, f"state={st()} reconnects={FakeWA.inst.connects - n0}")
code, js = state_json()
rec("H-05", "S", "once recovered the lost-link flag clears", js.get("link_lost") is False and not js.get("problem"), f"link_lost={js.get('link_lost')} problem={js.get('problem')}")

# H-06 a drop whose callback never fires (silent) is still found by a probe
reset()
FakeWA.connect_mode = "fail"
drop(callback=False)
found = wait(lambda: state_json()[1].get("link_lost") is True, 8)
rec("H-06", "M", "a silent drop (no callback) is noticed by a periodic check", found, f"state={st()} json={state_json()[1].get('link_lost')}")

# H-07 relink needed: reconnect asks for a fresh QR -> says so, stops retrying
reset()
FakeWA.connect_mode = "qr"
c0 = FakeWA.inst.connects
drop()
found = wait(lambda: state_json()[1].get("problem_code") == "relink_needed", 10)
time.sleep(4)   # past every backoff step
code, js = state_json()
rec("H-07", "M", "when WhatsApp wants a new QR the problem says 're-link needed'", found, f"problem_code={js.get('problem_code')} state={js.get('state')}")
rec("H-08", "S", "it does not keep reconnecting forever", FakeWA.inst.connects - c0 <= 4, f"{FakeWA.inst.connects - c0} connect attempts")

# H-09 a send while the link is lost and cannot recover fails fast with a clear reason
def make_job(n=3, delay=1):
    with Session(db.engine) as s:
        g = FriendGroup(name=f"hg{time.time_ns()}"); s.add(g); s.commit(); s.refresh(g)
        for i in range(n):
            s.add(Contact(group_id=g.id, name=f"P{i}", phone_e164=f"9197{time.time_ns() % 10**8:08d}{i}"))
        j = SendJob(group_id=g.id, message="hello", min_delay_s=delay, max_delay_s=delay); s.add(j); s.commit(); s.refresh(j)
        return j.id


def run_job(jid):
    t0 = time.time(); sender.run_send_job(jid)
    with Session(db.engine) as s:
        a = s.exec(select(SendAttempt).where(SendAttempt.job_id == jid).order_by(SendAttempt.id)).all()
        j = s.get(SendJob, jid)
        return time.time() - t0, j.status.value, [(x.status.value, x.error) for x in a]


reset()
FakeWA.connect_mode = "qr"
drop()
wait(lambda: state_json()[1].get("problem_code") == "relink_needed" or st() != "ready", 10)
time.sleep(0.5)
el, js_, att = run_job(make_job(3))
errs = [e for _, e in att]
rec("H-09", "M", "with the link gone for good, a send fails at once (not 30 s per run)", el < 4.0 and js_ == "failed" and all(s == "failed" for s, _ in att), f"{el:.1f}s {js_}")
rec("H-10", "M", "the recipients' error says WhatsApp needs re-linking, not just 'not ready'", all(e and "relink" in e for e in errs), errs[:1])

# H-11 a short blip during a job is survived (regression of DS-09)
reset()
FakeWA.connect_mode = "ok"
jid = make_job(3, delay=1)
threading.Timer(1.5, lambda: drop()).start()
el, js_, att = run_job(jid)
rec("H-11", "S", "a short drop mid-job is recovered and the remaining people are still sent", all(s == "sent" for s, _ in att) and js_ == "completed", f"{js_} {att}")

# H-12 health endpoint
reset()
r = client.get("/api/health")
rec("H-12", "S", "/api/health reports the WhatsApp state for monitoring", "whatsapp" in r.json(), list(r.json().keys()))

# H-13 key view of state: shows the problem, never a QR
reset()
FakeWA.connect_mode = "qr"
drop(); wait(lambda: state_json()[1].get("problem_code") == "relink_needed", 10)
js = state_json()[1]
rec("H-13", "S", "the problem is visible in the state answer when a QR is needed", js.get("problem_code") == "relink_needed" and "problem" in js, f"{js.get('problem_code')}")

# H-15 after "re-link needed" the owner scans the QR -> everything clears
reset()
FakeWA.connect_mode = "qr"
drop(); wait(lambda: state_json()[1].get("problem_code") == "relink_needed", 10)
FakeWA.inst.connected = True
FakeWA.callbacks["connected"]()          # the owner scanned the new QR
time.sleep(0.3)
js = state_json()[1]
rec("H-15", "M", "after the owner re-links, the problem clears and the state is ready", js.get("state") == "ready" and js.get("link_lost") is False, f"{js.get('state')} {js.get('problem_code')}")

# H-16 the owner's Disconnect during an outage cancels retrying and the problem
reset()
FakeWA.connect_mode = "fail"
drop(); wait(lambda: state_json()[1].get("link_lost") is True, 5)
c0 = FakeWA.inst.connects
WaSingleton.disconnect(); time.sleep(3.5)
js = state_json()[1]
rec("H-16", "S", "pressing Disconnect during an outage stops the retries and clears the problem", FakeWA.inst.connects == c0 and js.get("link_lost") is False, f"extra connects={FakeWA.inst.connects - c0} link_lost={js.get('link_lost')}")

# H-17 gives up politely after the last try, and Connect starts over
reset()
FakeWA.connect_mode = "fail"
drop(); time.sleep(6)
js = state_json()[1]
c1 = FakeWA.inst.connects
time.sleep(2)
rec("H-17", "S", "after the last retry it stops and still says the link is lost", FakeWA.inst.connects == c1 and js.get("problem_code") == "link_lost", f"{js.get('problem_code')} attempts={c1}")
FakeWA.connect_mode = "ok"
WaSingleton.connect(); ok = wait(lambda: st() == "ready", 6)
rec("H-18", "S", "pressing Connect afterwards reconnects and clears the problem", ok and state_json()[1].get("link_lost") is False, f"{st()}")

# W-01..W-03 error cases of the WhatsApp endpoints
reset()
code, js = state_json()
rec("W-01", "M", "GET /api/wa/state answers 200 with a state", code == 200 and "state" in js, f"{code}")
r = client.post("/api/wa/test/to", json={"phone": "not-a-number", "text": "x"})
rec("W-02", "S", "test/to with an invalid phone is 422", r.status_code == 422, f"{r.status_code} {str(r.text)[:80]}")
WaSingleton.disconnect(); time.sleep(0.3)
r = client.post("/api/wa/test/to", json={"phone": "9876543210", "text": "x"})
rec("W-03", "S", "test/to with a 10-digit number and no country code is 422, even while disconnected", r.status_code == 422, f"{r.status_code} {str(r.text)[:80]}")

# H-14 log lines for the operator
log_txt = Path(os.environ["WATIFY_LOG_FILE"]).read_text(encoding="utf-8", errors="ignore") if Path(os.environ["WATIFY_LOG_FILE"]).exists() else ""
rec("H-14", "C", "the log has a clear line when the link is lost and when it is restored", ("link lost" in log_txt.lower()) and ("link restored" in log_txt.lower()), f"lost={'link lost' in log_txt.lower()} restored={'link restored' in log_txt.lower()}")

W = {"M": 3, "S": 2, "C": 1}
val = {"PASS": 1, "PARTIAL": .5, "FAIL": 0}
got = sum(W[x["tier"]] * val[x["result"]] for x in results)
tot = sum(W[x["tier"]] for x in results)
mf = [x["id"] for x in results if x["tier"] == "M" and x["result"] != "PASS"]
print(f"\n{sum(x['result']=='PASS' for x in results)}/{len(results)} pass, weighted {round(100*got/tot)}%, must-fails {mf}")
if len(sys.argv) > 1:
    json.dump(results, open(sys.argv[1], "w"), indent=1)
sys.stdout.flush()
os._exit(1 if any(x["result"] != "PASS" for x in results) else 0)
