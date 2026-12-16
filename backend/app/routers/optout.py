"""Do-not-message list. A number on it is skipped by every send."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.db import get_session
from app.jid import InvalidPhoneError, normalize_phone, redact_phone
from app.models import OptOut
from app.scopes import scope

router = APIRouter(prefix="/api/optout", tags=["optout"])


class OptOutIn(BaseModel):
    phone: str = Field(min_length=3, max_length=40)
    note: str = Field(default="", max_length=200)


class OptOutRead(BaseModel):
    phone: str
    created_at: str
    source: str
    note: str


def _row(o: OptOut, request: Request) -> OptOutRead:
    p = getattr(request.state, "principal", None)
    full = p is None or "contacts:read" in p.scopes
    return OptOutRead(
        phone=o.phone_e164 if full else redact_phone(o.phone_e164),
        created_at=o.created_at.isoformat(),
        source=o.source,
        note=o.note,
    )


def _phone(raw: str) -> str:
    try:
        return normalize_phone(raw)
    except InvalidPhoneError as e:
        raise HTTPException(status_code=422, detail={"error": "invalid_phone", "detail": str(e)})


@router.get("", response_model=list[OptOutRead], dependencies=[Depends(scope("groups:read"))])
def list_optouts(request: Request, session: Session = Depends(get_session)):
    return [_row(o, request) for o in session.exec(select(OptOut).order_by(OptOut.created_at.desc())).all()]


@router.post("", response_model=OptOutRead, status_code=201, dependencies=[Depends(scope("optout:write"))])
def add_optout(body: OptOutIn, request: Request, response: Response, session: Session = Depends(get_session)):
    phone = _phone(body.phone)
    existing = session.get(OptOut, phone)
    if existing is not None:
        response.status_code = 200
        return _row(existing, request)
    p = getattr(request.state, "principal", None)
    o = OptOut(phone_e164=phone, source=p.name if p else "owner", note=body.note)
    session.add(o)
    session.commit()
    return _row(o, request)


# Removing a number from the list is the owner's call: browser only (no scope).
@router.delete("/{phone}", status_code=204)
def remove_optout(phone: str, session: Session = Depends(get_session)):
    o = session.get(OptOut, _phone(phone))
    if o is None:
        raise HTTPException(status_code=404, detail="not_on_list")
    session.delete(o)
    session.commit()
    return Response(status_code=204)
