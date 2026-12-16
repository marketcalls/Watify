"""Throwaway backend with a FAKE WhatsApp layer, for the status/resend eval.
usage: python status_resend_server.py BACKEND_DIR PORT LOGFILE HEALFILE
Numbers ending 9999 are refused, ending 8888 time out (may still arrive), others are accepted.
If HEALFILE exists every number is accepted. Every call is appended to LOGFILE as [phone, text, outcome].
Never talks to WhatsApp."""
import json, os, sys, uuid

backend, port, logfile, healfile = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
os.chdir(backend)
sys.path.insert(0, backend)
import uvicorn  # noqa: E402
from app import whatsapp as W  # noqa: E402


class _Snap:
    state = "ready"
    problem_code = None
    link_lost = False


def _fake(cls, phone, text):
    healed = os.path.exists(healfile)
    if not healed and phone.endswith("9999"):
        out = "refused"
    elif not healed and phone.endswith("8888"):
        out = "timeout"
    else:
        out = "accepted"
    with open(logfile, "a", encoding="utf-8") as f:
        f.write(json.dumps([phone, text, out]) + "\n")
    if out == "refused":
        raise W.SendFailed("rejected by WhatsApp: not a registered user")
    if out == "timeout":
        raise W.SendTimeout("send_timeout: no answer from WhatsApp in 30s (it may still be delivered)")
    return "3EB0" + uuid.uuid4().hex[:16].upper()


W.WaSingleton.send_to = classmethod(_fake)
W.WaSingleton.snapshot = classmethod(lambda cls: _Snap)
from app.main import app  # noqa: E402

uvicorn.run(app, host="127.0.0.1", port=port, log_level=os.environ.get("EVAL_LOG_LEVEL", "warning"))
