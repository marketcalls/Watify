"""Throwaway backend with a fake WhatsApp layer plus a query counter, for the performance eval.
usage: python perf_server.py BACKEND_DIR PORT
Adds GET /__perf/reset and GET /__perf/stats (outside /api, eval only): the number of SQL statements run since
the last reset and the distinct statements with their parameters. Never talks to WhatsApp."""
import os, sys

backend, port = sys.argv[1], int(sys.argv[2])
os.chdir(backend)
sys.path.insert(0, backend)
import uvicorn  # noqa: E402
from sqlalchemy import event  # noqa: E402
from app import whatsapp as W  # noqa: E402


class _Snap:
    state = "ready"
    problem_code = None
    link_lost = False


W.WaSingleton.snapshot = classmethod(lambda cls: _Snap)
W.WaSingleton.send_to = classmethod(lambda cls, p, t: "3EB0FAKE")
from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402

_state = {"n": 0, "stmts": {}}


@event.listens_for(engine, "before_cursor_execute")
def _count(conn, cursor, statement, parameters, context, executemany):
    _state["n"] += 1
    if len(_state["stmts"]) < 300 and not statement.lstrip().upper().startswith(("PRAGMA", "BEGIN")):
        _state["stmts"].setdefault(statement, [list(parameters) if isinstance(parameters, (list, tuple)) else []])


@app.get("/__perf/reset")
def _reset():
    _state["n"] = 0
    _state["stmts"] = {}
    return {"ok": True}


@app.get("/__perf/stats")
def _stats():
    return {"queries": _state["n"], "statements": [[k, v[0]] for k, v in _state["stmts"].items()]}


uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
