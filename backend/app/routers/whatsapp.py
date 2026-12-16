"""WhatsApp connection + test-send endpoints under /api/wa."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.jid import InvalidPhoneError, normalize_phone, redact_phone
from app.limiter import limiter
from app.scopes import scope
from app.settings import settings
from app.whatsapp import SendFailed, WaSingleton

router = APIRouter(prefix="/api/wa", tags=["whatsapp"])


class WaState(BaseModel):
    state: str
    qr_data_url: str | None = None
    # TKT-0014: pair-code mode -- 8-char code wars emits when the
    # operator opted in by passing a phone number to /api/wa/connect.
    pair_code: str | None = None
    owner_phone: str | None = None
    last_error: str | None = None
    last_event_at: str | None = None
    # True when a linked device is saved: Watify reconnects by itself after a
    # restart, with no QR or pair code.
    session_saved: bool = False
    # Connection health. link_lost is true while the link dropped when nobody
    # asked it to and has not come back. problem_code is "link_lost" or
    # "relink_needed" (the phone removed this device: scan a new QR);
    # problem is the sentence to show.
    link_lost: bool = False
    lost_since: str | None = None
    problem_code: str | None = None
    problem: str | None = None


class WaConnectRequest(BaseModel):
    """Optional body for POST /api/wa/connect (TKT-0014).

    Empty body keeps the legacy QR flow. ``phone`` set to an E.164
    string switches wars into pair-code mode: wars asks Meta for an
    8-character code that the operator types on the linked-devices
    screen.
    """
    phone: str | None = Field(default=None, min_length=1, max_length=40)


class WaTestSelfRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4096)


class WaTestToRequest(BaseModel):
    phone: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=4096)


class WaSendResult(BaseModel):
    queued: bool
    target: str  # "self" or "number"
    phone_redacted: str | None = None


PROBLEMS = {
    "link_lost": "WhatsApp disconnected unexpectedly. Watify is trying to reconnect; messages due now will fail until it is back.",
    "relink_needed": "WhatsApp unlinked this device (it was removed on the phone, or the session expired). Scan a new QR code on the Connect page; messages will fail until you do.",
}


def _snapshot_to_dto() -> WaState:
    snap = WaSingleton.snapshot()
    # TKT-0005: surface owner_phone in redacted form so it can be
    # displayed safely in the Ready panel (and in screenshots) without
    # exposing the full number. The full digits stay server-side.
    owner_display = redact_phone(snap.owner_phone) if snap.owner_phone else None
    return WaState(
        state=snap.state,
        qr_data_url=snap.qr_data_url,
        pair_code=snap.pair_code,
        owner_phone=owner_display,
        last_error=snap.last_error,
        last_event_at=snap.last_event_at,
        session_saved=WaSingleton.has_saved_session(),
        link_lost=snap.problem_code is not None,
        lost_since=snap.lost_at,
        problem_code=snap.problem_code,
        problem=PROBLEMS.get(snap.problem_code or ""),
    )


@router.get("/state", response_model=WaState, dependencies=[Depends(scope("wa:read"))])
def get_state(request: Request) -> WaState:
    dto = _snapshot_to_dto()
    if getattr(request.state, "principal", None) is not None:
        # A QR code or pair code would let whoever holds a key link a device.
        dto.qr_data_url = None
        dto.pair_code = None
    return dto


@router.post("/connect", response_model=WaState, dependencies=[Depends(scope("wa:control"))])
def connect(request: Request, body: WaConnectRequest | None = None) -> WaState:
    if getattr(request.state, "principal", None) is not None:
        # A key may only restore the saved session; linking a new phone is for
        # the owner on the website.
        if body is not None and body.phone:
            raise HTTPException(
                status_code=422,
                detail={"error": "phone_not_allowed", "detail": "a key cannot start pairing"},
            )
        if not WaSingleton.has_saved_session():
            raise HTTPException(
                status_code=409,
                detail={"error": "no_saved_session", "detail": "link the phone on the website first"},
            )
    # TKT-0014: when the operator supplies a phone, validate it as
    # E.164 and switch wars into pair-code mode. Empty body keeps the
    # QR flow exactly as before.
    phone: str | None = None
    if body is not None and body.phone:
        try:
            phone = normalize_phone(body.phone)
        except InvalidPhoneError as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"error": "invalid_phone", "detail": str(e)},
            )
    WaSingleton.connect(phone)
    return _snapshot_to_dto()


@router.post("/disconnect", response_model=WaState, dependencies=[Depends(scope("wa:control"))])
def disconnect() -> WaState:
    WaSingleton.disconnect()
    return _snapshot_to_dto()


@router.post("/unlink", response_model=WaState)
def unlink() -> WaState:
    """TKT-0053: full unlink. Disconnect runtime + wipe the encrypted
    session blob + sweep legacy whatsapp.db files. Next connect()
    starts fresh and requires re-scanning the QR / typing a new
    pair-code."""
    WaSingleton.unlink()
    return _snapshot_to_dto()


def _require_ready() -> None:
    snap = WaSingleton.snapshot()
    if snap.state != "ready":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "not_ready", "state": snap.state},
        )


@router.post("/test/self", response_model=WaSendResult, dependencies=[Depends(scope("wa:control"))])
@limiter.limit(settings.rate_limit_test_self)
def test_send_self(request: Request, body: WaTestSelfRequest) -> WaSendResult:
    _require_ready()
    WaSingleton.send_self(body.text)
    return WaSendResult(queued=True, target="self", phone_redacted=None)


@router.post("/test/to", response_model=WaSendResult)
@limiter.limit(settings.rate_limit_test_to)
def test_send_to(request: Request, body: WaTestToRequest) -> WaSendResult:
    # A bad number is the caller's mistake whatever the link is doing, so say
    # so first; only then talk about the connection.
    try:
        phone = normalize_phone(body.phone)
    except InvalidPhoneError as e:
        raise HTTPException(status_code=422, detail=str(e))
    _require_ready()
    try:
        WaSingleton.send_to(phone, body.text)
    except SendFailed as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"error": "send_failed", "detail": str(e)[:200]},
        )
    return WaSendResult(
        queued=True,
        target="number",
        phone_redacted=redact_phone(phone),
    )
