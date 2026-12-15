"""Compliance eval: STOP replies, consent records, and an alert outside the app when the WhatsApp link drops.

From backend/:   python ../evals/compliance/compliance_eval.py [results.json]
Runs the REAL app.whatsapp.WaSingleton, app.sender and the FastAPI app against a fake `wars` module, plus a local
receiver for the alert webhook (127.0.0.1:18881). Temp databases only, no network, nothing real is sent.
Weights M=3 S=2 C=1; PASS=1 PARTIAL=.5 FAIL=0.

CP  a customer's STOP reply is honoured (added to the do-not-message list, confirmed once, never mis-fired)
CN  consent is recorded per contact and its absence is visible
AL  the owner is told outside the app when the link drops and when it is back
"""
import json
import re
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
    WATIFY_ALERT_WEBHOOK_URL="http://127.0.0.1:18881/hook",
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
_srv = uvicorn.Server(uvicorn.Config(_app, host="127.0.0.1", port=18882, log_level="warning", access_log=False))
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
        req = urllib.request.Request("http://127.0.0.1:18882" + path, method=method,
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
client.post("/api/auth/register", {"username": "compliance", "password": _pw})
client.post("/api/auth/login", {"username": "compliance", "password": _pw})



import http.server  # noqa: E402
import socketserver  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from app.models import OptOut  # noqa: E402
from app.settings import settings  # noqa: E402

# ---- a local receiver for the alert webhook
HOOKS, HOOK_MODE = [], {"m": "ok"}


class _H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode("utf-8", "replace")
        if HOOK_MODE["m"] == "hang":
            time.sleep(12)
        HOOKS.append(body)
        self.send_response(500 if HOOK_MODE["m"] == "500" else 200)
        self.end_headers()

    def log_message(self, *a):
        pass


class _TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


threading.Thread(target=_TS(("127.0.0.1", 18881), _H).serve_forever, daemon=True).start()


def msg(text, sender="919876500001@s.whatsapp.net", group=False, mine=False, media="text"):
    chat = sender if not group else "120363000000@g.us"
    return SimpleNamespace(chat=chat, sender=sender, is_group=group, is_from_me=mine, id="M" + str(time.time_ns()),
                           push_name="x", timestamp=int(time.time()), text=text, media_type=media)


def inbound(m):
    FakeWA.callbacks["message"](m)


def optouts():
    with Session(db.engine) as s:
        return {o.phone_e164: (o.source, o.note) for o in s.exec(select(OptOut)).all()}


def clear_optouts():
    with Session(db.engine) as s:
        for o in s.exec(select(OptOut)).all():
            s.delete(o)
        s.commit()


def mkgroup(phones):
    with Session(db.engine) as s:
        g = FriendGroup(name=f"cg{time.time_ns()}"); s.add(g); s.commit(); s.refresh(g)
        for i, p in enumerate(phones):
            s.add(Contact(group_id=g.id, name=f"C{i}", phone_e164=p))
        s.commit()
        return g.id


reset()
KNOWN = "919876500001"
gid = mkgroup([KNOWN, "919876500002", "919876500003"])

# ================================================================= CP: STOP replies
SENT.clear(); clear_optouts()
inbound(msg("STOP"))
ok = wait(lambda: KNOWN in optouts(), 3)
rec("CP-01", "M", "a STOP reply from a contact puts that number on the do-not-message list", ok, optouts())
rec("CP-02", "M", "the list records that it came from the reply (so the owner can tell it from one they added)",
    ok and optouts().get(KNOWN, ("", ""))[0] == "stop_reply", optouts().get(KNOWN))

with Session(db.engine) as s:
    jid = SendJob(group_id=gid, message="hello", min_delay_s=1, max_delay_s=1); s.add(jid); s.commit(); s.refresh(jid); jid = jid.id
sender.run_send_job(jid)
with Session(db.engine) as s:
    att = {a.phone_e164 if hasattr(a, "phone_e164") else getattr(a, "phone", None): (a.status.value, a.error) for a in s.exec(select(SendAttempt).where(SendAttempt.job_id == jid)).all()}
sent_to = [p for p, t in SENT if t == "hello"]
rec("CP-03", "M", "the next send skips that person and still messages the others", KNOWN not in sent_to and len(sent_to) == 2, f"sent to {sent_to}")

variants = ["stop", " Stop. ", "UNSUBSCRIBE", "Unsubscribe me", "opt out", "STOP ALL", "stop!!", "Stop\n", "please stop", "unsubscribe."]
bad = []
for i, v in enumerate(variants):
    ph = f"9198765100{i:02d}"
    mkgroup([ph]); clear_optouts()
    inbound(msg(v, sender=ph + "@s.whatsapp.net"))
    if not wait(lambda: ph in optouts(), 1.5):
        bad.append(v)
rec("CP-04", "M", "the usual ways of saying it work (any capitals, punctuation, 'unsubscribe', 'opt out', 'stop all', 'please stop')", not bad, f"missed {bad}")

clear_optouts(); SENT.clear()
not_stop = ["I will not stop buying from you", "Stop by tomorrow?", "ok thanks", "Don't stop the offers", "bus stop near me", "Hi", "stopwatch sale?", "👍"]
for i, v in enumerate(not_stop):
    inbound(msg(v))
time.sleep(0.6)
rec("CP-05", "M", "an ordinary message that merely contains the word does not unsubscribe anyone", not optouts(), optouts())

clear_optouts()
inbound(msg("STOP", group=True)); inbound(msg("STOP", mine=True)); inbound(msg(None, media="image")); inbound(msg("STOP", sender="1234567@lid"))
time.sleep(0.6)
rec("CP-06", "S", "STOP in a group chat, an echo of the owner's own message, an image, or an unreadable sender is ignored", not optouts(), optouts())

clear_optouts()
inbound(msg("STOP", sender="919800000099@s.whatsapp.net"))
time.sleep(0.8)
rec("CP-07", "S", "a stranger we never messaged cannot fill the list (only known numbers are recorded)", "919800000099" not in optouts(), optouts())

clear_optouts(); SENT.clear()
inbound(msg("STOP"))
wait(lambda: any(p == KNOWN for p, _ in SENT), 4)
inbound(msg("stop")); time.sleep(0.8)
acks = [t for p, t in SENT if p == KNOWN]
rec("CP-08", "S", "the person gets one short confirmation that says how to come back, and a repeated STOP does not send another",
    len(acks) == 1 and "start" in acks[0].lower(), acks)

clear_optouts(); SENT.clear()
inbound(msg("STOP")); wait(lambda: KNOWN in optouts(), 2)
inbound(msg("START"))
back = wait(lambda: KNOWN not in optouts(), 3)
with Session(db.engine) as s:
    s.add(OptOut(phone_e164="919876500002", source="owner", note="asked by phone")); s.commit()
inbound(msg("START", sender="919876500002@s.whatsapp.net")); time.sleep(0.8)
rec("CP-09", "S", "START brings back a number that unsubscribed by reply, but never one the owner added", back and "919876500002" in optouts(), optouts())

# a broken message must not break the link
st0 = st()
for m_ in (SimpleNamespace(), SimpleNamespace(text=5, sender=None, is_group=False, is_from_me=False), None):
    try:
        inbound(m_)
    except Exception:
        pass
time.sleep(0.5)
rec("CP-10", "M", "an odd or broken incoming message never takes the connection down", st() == st0 == "ready", f"{st0} -> {st()}")

# ================================================================= CN: consent
r = client.post("/api/groups", {"name": "consent-grp"}); cgid = r.json().get("id")
r1 = client.post(f"/api/groups/{cgid}/contacts", {"name": "Asha", "phone": "+919811100001", "consent_source": "signup_form", "consent_note": "shop counter 2026-12-01"})
j1 = r1.json() if r1.status_code == 201 else {}
rec("CN-01", "M", "a contact can be saved with where and when they agreed, and it reads back",
    r1.status_code == 201 and j1.get("consent_source") == "signup_form" and bool(j1.get("consent_at")), f"{r1.status_code} {str(j1)[:120]}")
r2 = client.post(f"/api/groups/{cgid}/contacts", {"name": "Ben", "phone": "+919811100002"})
j2 = r2.json() if r2.status_code == 201 else {}
rec("CN-02", "S", "a contact with no consent record is still accepted but shows as 'not recorded'", r2.status_code == 201 and not j2.get("consent_source"), f"{r2.status_code} {str(j2)[:100]}")
gl = [g for g in client.get("/api/groups").json() if g.get("id") == cgid]
rec("CN-03", "S", "the group list says how many contacts have no consent record", bool(gl) and gl[0].get("consent_missing") == 1, str(gl)[:140])
bad_src = client.post(f"/api/groups/{cgid}/contacts", {"name": "Cy", "phone": "+919811100003", "consent_source": "x" * 80})
rec("CN-04", "C", "an over-long or unknown consent source is refused with a clear message (422)", bad_src.status_code == 422, bad_src.status_code)
ex = client.get("/api/export")
rec("CN-05", "S", "the data export includes each contact's consent record", ex.status_code == 200 and "signup_form" in ex.text, f"{ex.status_code}")
import sqlite3  # noqa: E402
try:
    _c = sqlite3.connect(os.environ["WATIFY_APP_DB"])
    _c.execute("INSERT INTO contact (group_id, name, phone_e164, created_at) VALUES (?, 'Raw', '919811100077', '2026-12-15 00:00:00')", (cgid,))
    _c.commit(); _row = _c.execute("SELECT consent_source, consent_note FROM contact WHERE phone_e164='919811100077'").fetchone(); _c.close()
    rec("CN-07", "S", "a contact written by a script or an older release (no consent columns) is accepted and reads as 'not recorded'", _row == ("", ""), _row)
except Exception as e:  # noqa: BLE001
    rec("CN-07", "S", "a contact written by a script or an older release (no consent columns) is accepted and reads as 'not recorded'", False, f"{type(e).__name__}: {str(e)[:100]}")
try:
    settings.require_consent = True
    mkc = mkgroup(["919876500010"])
    with Session(db.engine) as s:
        c = s.exec(select(Contact).where(Contact.group_id == mkc)).first()
        j = SendJob(group_id=mkc, message="consent-hello", min_delay_s=1, max_delay_s=1); s.add(j); s.commit(); s.refresh(j); jj = j.id
    SENT.clear(); sender.run_send_job(jj)
    skipped = not any(t == "consent-hello" for _, t in SENT)
    with Session(db.engine) as s:
        err = [a.error for a in s.exec(select(SendAttempt).where(SendAttempt.job_id == jj)).all()]
    rec("CN-06", "C", "an owner who switches on 'require consent' has contacts without a record skipped, with the reason shown", skipped and err == ["no_consent"], f"{err} sent={bool(SENT)}")
except Exception as e:  # noqa: BLE001
    rec("CN-06", "C", "an owner who switches on 'require consent' has contacts without a record skipped, with the reason shown", False, f"setting not available: {type(e).__name__}")
finally:
    try:
        settings.require_consent = False
    except Exception:
        pass

# ================================================================= AL: alert outside the app
def evs(name):
    out = []
    for h in list(HOOKS):
        try:
            d = json.loads(h)
        except Exception:
            continue
        if d.get("event") == name:
            out.append(d)
    return out


def hooks_now():
    return len(evs("link_lost"))


reset(); HOOKS.clear(); HOOK_MODE["m"] = "ok"
FakeWA.connect_mode = "fail"
drop()
got = wait(lambda: hooks_now() >= 1, 6)
body = evs("link_lost")[0] if evs("link_lost") else {}
rec("AL-01", "M", "when the link drops, the configured address is told (a JSON message with a text line)", got and "text" in body, HOOKS[:1])
rec("AL-02", "S", "the message says what happened in plain words and names the app, with no phone numbers",
    got and "watify" in (body.get("text", "")).lower() and "whatsapp" in body.get("text", "").lower() and not re.search(r"\d{8,}", body.get("text", "")), body.get("text"))
time.sleep(3.2)
rec("AL-03", "S", "while it stays down it is told once, not at every check", hooks_now() == 1, f"{hooks_now()} link-lost alerts")
FakeWA.connect_mode = "ok"
WaSingleton.connect()   # the short test ladder (1 s, 2 s) is used up by now, so the owner reconnects
back = wait(lambda: st() == "ready", 10) and wait(lambda: len(evs("link_restored")) >= 1, 6)
rec("AL-04", "S", "when the link is back, a second short message says so", back and "back" in evs("link_restored")[0].get("text", "").lower(), evs("link_restored")[:1])

reset(); HOOKS.clear(); HOOK_MODE["m"] = "hang"; FakeWA.connect_mode = "ok"
t0 = time.time(); drop(); wait(lambda: st() in ("disconnected", "connecting", "ready"), 2)
quick = time.time() - t0 < 2.5
rec_ok = wait(lambda: st() == "ready", 8)
rec("AL-05", "M", "an address that never answers cannot freeze the app or stop it reconnecting", quick and rec_ok, f"{time.time() - t0:.1f}s state={st()}")
reset(); HOOKS.clear(); HOOK_MODE["m"] = "500"
drop(); rec_ok = wait(lambda: st() == "ready", 8)
rec("AL-06", "S", "an address that answers with an error is tolerated (logged, no crash, link still recovers)", rec_ok, st())
HOOK_MODE["m"] = "ok"

reset(); HOOKS.clear()
try:
    old_url = settings.alert_webhook_url
    settings.alert_webhook_url = ""
except Exception:
    old_url = None
drop(); wait(lambda: st() == "ready", 8); time.sleep(1.0)
rec("AL-07", "S", "with no address configured nothing is sent anywhere", hooks_now() == 0 and old_url is not None, f"{hooks_now()} sent; setting present={old_url is not None}")
try:
    settings.alert_webhook_url = old_url
except Exception:
    pass

# ---- events for a bot's owner: a held send, and the end of a send
reset(); HOOKS.clear(); HOOK_MODE["m"] = "ok"
kr = client.post("/api/keys", {"name": "evalbot", "scopes": ["send:create", "groups:read"], "password": _pw})
_secret = kr.json().get("secret", "") if kr.status_code == 201 else ""
gk = mkgroup(["919876500021", "919876500022"])
req = urllib.request.Request("http://127.0.0.1:18882/api/send", method="POST",
                             data=json.dumps({"group_id": gk, "message": "Secret promo text 12345", "min_delay_s": 5, "max_delay_s": 5}).encode(),
                             headers={"Content-Type": "application/json", "X-API-Key": _secret, "Idempotency-Key": "alert-test-0001"})
try:
    with urllib.request.urlopen(req, timeout=15) as _r:
        held = json.loads(_r.read().decode())
except Exception as e:  # noqa: BLE001
    held = {"error": str(e)}
got_held = wait(lambda: any("job_awaiting_approval" in h for h in HOOKS), 5)
rec("AL-09", "S", "when a bot's send is held for approval, the owner is told outside the app (which key, which group, how many people)",
    got_held and any("evalbot" in h for h in HOOKS), [h[:140] for h in HOOKS][:1] or held)
HOOKS.clear()
r_ = client.post(f"/api/jobs/{held.get('id')}/approve") if held.get("id") else None
fin = wait(lambda: any("job_finished" in h for h in HOOKS), 40)
fin_txt = next((json.loads(h)["text"] for h in HOOKS if "job_finished" in h), "")
rec("AL-10", "S", "when a send ends, the owner is told how it went in counts (sent, failed, skipped)", fin and bool(re.search(r"\d+ sent|\d+ failed", fin_txt)), fin_txt)
alltxt = " ".join(HOOKS) + " " + json.dumps(held)[:0]
rec("AL-11", "M", "these messages never contain phone numbers or the message text", "Secret promo" not in " ".join(HOOKS) and not re.search(r"9198765000\d\d", " ".join(HOOKS)), "clean" if HOOKS else "no messages")

log_txt = Path(os.environ["WATIFY_LOG_FILE"]).read_text(encoding="utf-8", errors="ignore") if Path(os.environ["WATIFY_LOG_FILE"]).exists() else ""
rec("AL-08", "C", "the log has a line when an alert was sent or could not be sent", bool(re.search(r"alert (sent|failed)", log_txt, re.I)), "log line present" if re.search(r"alert (sent|failed)", log_txt, re.I) else "none")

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
