"""Customer replies that change who may be messaged.

A person who answers STOP (or says it plainly: "unsubscribe", "opt out", "please stop") is added to the
do-not-message list. START brings back someone who unsubscribed this way, never someone the owner added.

Only an exact short request counts, so "I will not stop buying" or "bus stop" does nothing. Only a
number Watify already knows (a contact, or someone it has messaged) is recorded, so strangers cannot
grow the list. Group chats, the owner's own messages and senders that are not a phone number are ignored.
"""

from __future__ import annotations

import logging
import re
import threading
from typing import Any

from sqlmodel import Session, select

from app.db import engine
from app.jid import InvalidPhoneError, jid_to_phone
from app.models import Contact, OptOut, SendAttempt
from app.settings import settings

log = logging.getLogger(__name__)

STOP_PHRASES = frozenset(
    {
        "stop", "stop all", "stop it", "stop messages", "stop messaging me", "stop sending", "stop sending messages",
        "please stop", "pls stop", "unsubscribe", "unsubscribe me", "please unsubscribe", "opt out", "optout",
        "opt me out", "remove me", "please remove me", "do not message me", "dont message me", "don t message me",
    }
)
START_PHRASES = frozenset({"start", "subscribe", "unstop", "resume", "start again", "please start"})

STOP_ACK = "You will not get any more messages from us. Reply START if you change your mind."
START_ACK = "You are subscribed again. Reply STOP at any time to stop."

_SOURCE = "stop_reply"


def classify(text: object) -> str | None:
    """'stop', 'start' or None for anything else."""
    if not isinstance(text, str):
        return None
    words = " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())
    if words in STOP_PHRASES:
        return "stop"
    if words in START_PHRASES:
        return "start"
    return None


def _known(s: Session, phone: str) -> bool:
    forms = [phone, "+" + phone]
    if s.exec(select(Contact.id).where(Contact.phone_e164.in_(forms)).limit(1)).first() is not None:
        return True
    return s.exec(select(SendAttempt.id).where(SendAttempt.phone_e164.in_(forms)).limit(1)).first() is not None


def _reply(phone: str, text: str) -> None:
    from app.whatsapp import WaSingleton  # late: whatsapp imports this module

    try:
        WaSingleton.send_to(phone, text)
    except Exception as e:  # noqa: BLE001
        log.info("could not send the confirmation to a customer (%s)", type(e).__name__)


def handle_inbound(msg: Any) -> None:
    """Called for every incoming WhatsApp message. Never raises."""
    try:
        if getattr(msg, "is_from_me", False) or getattr(msg, "is_group", False):
            return
        kind = classify(getattr(msg, "text", None))
        if kind is None:
            return
        try:
            phone = jid_to_phone(getattr(msg, "sender", "") or "")
        except InvalidPhoneError:
            return
        answer: str | None = None
        with Session(engine) as s:
            existing = s.get(OptOut, phone)
            if kind == "stop":
                if existing is None and _known(s, phone):
                    s.add(OptOut(phone_e164=phone, source=_SOURCE, note="replied STOP"))
                    s.commit()
                    log.info("a customer unsubscribed by reply (%s)", phone[:2] + "…" + phone[-2:])
                    answer = STOP_ACK
            elif existing is not None and existing.source == _SOURCE:
                s.delete(existing)
                s.commit()
                log.info("a customer subscribed again by reply (%s)", phone[:2] + "…" + phone[-2:])
                answer = START_ACK
        if answer and settings.optout_reply:
            threading.Thread(target=_reply, args=(phone, answer), name="watify-optout-reply", daemon=True).start()
    except Exception:  # noqa: BLE001
        log.exception("could not process an incoming message")
