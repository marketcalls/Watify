"""Find a person across every group: GET /api/contacts?q=...

The Groups page lists one group at a time; this answers "which groups is this person in?" so they can be
removed (DELETE /api/groups/{id}/contacts/{contact_id}) without opening every group.
"""

import re

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, func, or_, select

from app.db import get_session
from app.models import Contact, FriendGroup
from app.schemas import ContactSearchHit
from app.scopes import scope

router = APIRouter(prefix="/api/contacts", tags=["contacts"])

MIN_PHONE_DIGITS = 3


@router.get("", response_model=list[ContactSearchHit], dependencies=[Depends(scope("contacts:read"))])
def search_contacts(
    q: str = Query(min_length=2, max_length=80, description="Part of a name, or at least 3 digits of a number"),
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_session),
) -> list[ContactSearchHit]:
    """Contacts whose name contains `q` (any capitals) or whose number contains its digits, with their group."""
    needle = q.strip().lower()
    digits = re.sub(r"\D", "", q)
    tests = [func.lower(Contact.name).contains(needle, autoescape=True)]
    if len(digits) >= MIN_PHONE_DIGITS:
        tests.append(Contact.phone_e164.contains(digits, autoescape=True))
    rows = session.exec(
        select(Contact, FriendGroup.name)
        .join(FriendGroup, FriendGroup.id == Contact.group_id)
        .where(or_(*tests))
        .order_by(FriendGroup.name, Contact.name, Contact.id)
        .limit(limit)
    ).all()
    return [
        ContactSearchHit(
            id=c.id, group_id=c.group_id, group_name=group_name, name=c.name, phone_e164=c.phone_e164,
            created_at=c.created_at, consent_source=c.consent_source or "", consent_at=c.consent_at,
            consent_note=c.consent_note or "",
        )
        for c, group_name in rows
    ]
