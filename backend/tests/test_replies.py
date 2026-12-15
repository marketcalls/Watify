"""STOP replies: what counts, what does not, and who is recorded."""
from types import SimpleNamespace

import pytest
from sqlmodel import Session

from app import db
from app.models import Contact, FriendGroup, OptOut
from app.replies import classify, handle_inbound
from app.settings import settings


@pytest.mark.parametrize("text", ["STOP", "stop", " Stop. ", "stop all", "UNSUBSCRIBE", "Unsubscribe me", "opt out", "please stop", "remove me", "stop!!"])
def test_a_plain_request_to_stop_is_recognised(text):
    assert classify(text) == "stop"


@pytest.mark.parametrize("text", ["I will not stop buying", "bus stop near me", "Stop by tomorrow?", "stopwatch sale?", "ok", "Hi", "", None, 5])
def test_an_ordinary_message_is_not_a_stop_request(text):
    assert classify(text) is None


@pytest.mark.parametrize("text", ["START", "subscribe", " Start. "])
def test_start_is_recognised(text):
    assert classify(text) == "start"


def _msg(text, sender="919800000001@s.whatsapp.net", group=False, mine=False):
    return SimpleNamespace(sender=sender, text=text, is_group=group, is_from_me=mine)


@pytest.fixture()
def known(app_client, monkeypatch):
    monkeypatch.setattr(settings, "optout_reply", False)
    import time

    phone = f"9198{time.time_ns() % 10**8:08d}"
    with Session(db.engine) as s:
        g = FriendGroup(name=f"rp-{time.time_ns()}")
        s.add(g)
        s.commit()
        s.refresh(g)
        s.add(Contact(group_id=g.id, name="Known", phone_e164=phone))
        s.commit()
    return phone


def _optout(phone):
    with Session(db.engine) as s:
        return s.get(OptOut, phone)


def test_stop_from_a_known_contact_goes_on_the_list_with_its_source(known):
    handle_inbound(_msg("STOP", sender=known + "@s.whatsapp.net"))
    row = _optout(known)
    assert row is not None and row.source == "stop_reply"


def test_stop_from_a_stranger_is_not_recorded(app_client, monkeypatch):
    monkeypatch.setattr(settings, "optout_reply", False)
    handle_inbound(_msg("STOP", sender="919811112222@s.whatsapp.net"))
    assert _optout("919811112222") is None


def test_group_chats_the_owners_own_messages_and_hidden_ids_are_ignored(known):
    handle_inbound(_msg("STOP", sender=known + "@s.whatsapp.net", group=True))
    handle_inbound(_msg("STOP", sender=known + "@s.whatsapp.net", mine=True))
    handle_inbound(_msg("STOP", sender="1234567@lid"))
    assert _optout(known) is None


def test_start_brings_back_a_reply_opt_out_but_not_one_the_owner_added(known):
    handle_inbound(_msg("stop", sender=known + "@s.whatsapp.net"))
    handle_inbound(_msg("start", sender=known + "@s.whatsapp.net"))
    assert _optout(known) is None
    with Session(db.engine) as s:
        s.add(OptOut(phone_e164=known, source="owner", note="asked by phone"))
        s.commit()
    handle_inbound(_msg("start", sender=known + "@s.whatsapp.net"))
    assert _optout(known) is not None


def test_a_broken_message_never_raises():
    handle_inbound(SimpleNamespace())
    handle_inbound(None)
    handle_inbound(SimpleNamespace(text="stop", sender=None, is_group=False, is_from_me=False))
