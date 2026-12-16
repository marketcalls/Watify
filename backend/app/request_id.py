"""One id per request, so a failing request can be found in the logs.

Every reply carries `X-Request-ID`. A client may send its own (letters, digits,
`.`, `_`, `-`, 8 to 64 characters); anything else is replaced, so a hostile
value never reaches the logs. Error replies (status 400 and up, JSON) also carry
the same id as `request_id` in the body, whichever layer produced them, and log
lines written while the request runs include `rid=<id>`.

Pure ASGI and outermost (see main.py): it sees the 401 from the auth layer, the
403 from the CSRF layer and the 500 from the error handler alike.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
import secrets

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_MAX_BODY = 64 * 1024

_current: contextvars.ContextVar[str | None] = contextvars.ContextVar("watify_request_id", default=None)


def current_request_id() -> str | None:
    return _current.get()


class RequestIdLogFilter(logging.Filter):
    """Adds `rid=<id>` to the record while a request is being handled."""

    def filter(self, record: logging.LogRecord) -> bool:
        rid = _current.get()
        record.rid = f" rid={rid}" if rid else ""
        return True


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        sent = None
        for k, v in scope.get("headers", []):
            if k == b"x-request-id":
                sent = v.decode("latin-1")
                break
        rid = sent if sent and _ID_RE.match(sent) else secrets.token_hex(8)
        token = _current.set(rid)
        held: list[Message] = []
        state = {"inject": False}

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = rid
                ctype = headers.get("content-type", "")
                state["inject"] = message["status"] >= 400 and ctype.startswith("application/json")
                if state["inject"]:
                    held.append(message)  # wait for the body so its length can be fixed
                    return
            elif message["type"] == "http.response.body" and state["inject"]:
                held.append(message)
                if message.get("more_body"):
                    if sum(len(m.get("body", b"")) for m in held[1:]) > _MAX_BODY:
                        state["inject"] = False
                        for m in held:
                            await send(m)
                        held.clear()
                    return
                start, body = held[0], b"".join(m.get("body", b"") for m in held[1:])
                held.clear()
                try:
                    data = json.loads(body)
                    if isinstance(data, dict):
                        data.setdefault("request_id", rid)
                        body = json.dumps(data, separators=(",", ":")).encode("utf-8")
                except Exception:  # noqa: BLE001 - leave an odd body untouched
                    pass
                h = MutableHeaders(scope=start)
                h["content-length"] = str(len(body))
                await send(start)
                await send({"type": "http.response.body", "body": body})
                return
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            _current.reset(token)
