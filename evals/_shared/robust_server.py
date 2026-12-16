"""Throwaway backend with a FAKE WhatsApp layer and switchable faults, for the robustness eval.
usage: python robust_server.py BACKEND_DIR PORT SENTLOG FLAGDIR
Flags are files in FLAGDIR (create/delete while running):
  slow         file holds seconds each send takes
  weird        numbers ending 7777 raise RuntimeError, 6666 raise KeyError (not SendFailed)
  snapshot_err WaSingleton.snapshot() raises
  caps_err     caps.room_for_one_more raises
  disk_full    every INSERT/UPDATE/DELETE fails like a full disk
  param_boom   INSERT INTO contact fails with an IntegrityError that carries its parameters
With REAL=1 the WhatsApp layer is NOT faked (used only for the corrupt-session start check; never connects).
Every accepted send is appended to SENTLOG as [phone, text]. Never talks to WhatsApp."""
import json, os, sqlite3, sys, time, uuid

backend, port, sentlog, flags = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
os.chdir(backend)
sys.path.insert(0, backend)
import uvicorn  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from app import whatsapp as W  # noqa: E402


def flag(n):
    return os.path.join(flags, n)


if os.environ.get("REAL") != "1":
    class _Snap:
        state = "ready"
        problem_code = None
        link_lost = False
        owner_phone = None
        qr_data_url = None
        pair_code = None
        last_error = None
        last_event_at = None
        lost_at = None

    def _fake(cls, phone, text):
        if os.path.exists(flag("slow")):
            time.sleep(float(open(flag("slow")).read().strip() or "1"))
        if os.path.exists(flag("weird")):
            if phone.endswith("7777"):
                raise RuntimeError("boom: unexpected internal error")
            if phone.endswith("6666"):
                raise KeyError("missing")
        with open(sentlog, "a", encoding="utf-8") as f:
            f.write(json.dumps([phone, text]) + "\n")
        return "3EB0" + uuid.uuid4().hex[:16].upper()

    def _snapshot(cls):
        if os.path.exists(flag("snapshot_err")):
            raise RuntimeError("snapshot exploded")
        return _Snap

    W.WaSingleton.send_to = classmethod(_fake)
    W.WaSingleton.snapshot = classmethod(_snapshot)

from app import caps  # noqa: E402
from app.db import engine  # noqa: E402

_orig_caps = caps.room_for_one_more


def _caps(*a, **k):
    if os.path.exists(flag("caps_err")):
        raise RuntimeError("caps exploded")
    return _orig_caps(*a, **k)


caps.room_for_one_more = _caps


@event.listens_for(engine, "before_cursor_execute")
def _disk(conn, cursor, statement, parameters, context, executemany):
    if os.path.exists(flag("disk_full")) and statement.lstrip().split(" ", 1)[0].upper() in ("INSERT", "UPDATE", "DELETE"):
        raise OperationalError(statement, parameters, sqlite3.OperationalError("database or disk is full"))


_real_do_execute = engine.dialect.do_execute


def _do_execute(cursor, statement, parameters, context=None):
    # raised where the real driver would raise, so SQLAlchemy wraps it like a genuine database error
    if os.path.exists(flag("param_boom")) and statement.lstrip().upper().startswith("INSERT INTO CONTACT"):
        raise sqlite3.IntegrityError("UNIQUE constraint failed: contact.phone_e164")
    return _real_do_execute(cursor, statement, parameters, context)


engine.dialect.do_execute = _do_execute


from app.main import app  # noqa: E402

uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
