"""Friend Groups CRUD endpoints under /api/groups.

Hard 20-contact cap enforced here; surfaced to clients as HTTP 409 with
body `{"error": "group_full", "max": 20}` so the frontend can disable
its Add Contact UI deterministically.
"""

import logging
import threading
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import case, update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, func, select

from app.constants import MAX_CONTACTS_PER_GROUP
from app.db import get_session
from app.jid import InvalidPhoneError, normalize_phone, redact_phone
from app.models import Contact, FriendGroup, JobStatus, SendJob
from app.scopes import scope
from app.schemas import (
    BulkContactsRequest,
    BulkContactsResponse,
    BulkRejectedReason,
    ContactCreate,
    ContactRead,
    ContactSyncRequest,
    ContactSyncResponse,
    ContactUpdate,
    FriendGroupCreate,
    FriendGroupDetail,
    FriendGroupRead,
    FriendGroupUpdate,
)

router = APIRouter(prefix="/api/groups", tags=["groups"])

# One process, one writer for the check-then-insert paths: without it two
# parallel adds can both see room in a full group.
log = logging.getLogger(__name__)

_contacts_lock = threading.Lock()


def _principal(request: Request):
    return getattr(request.state, "principal", None)


def _contact_read(c: Contact, request: Request) -> ContactRead:
    """A key without contacts:read sees a redacted phone number."""
    p = _principal(request)
    phone = c.phone_e164 if p is None or p.has("contacts:read") else redact_phone(c.phone_e164)
    return ContactRead(
        id=c.id, group_id=c.group_id, name=c.name, phone_e164=phone, created_at=c.created_at,
        consent_source=c.consent_source or "", consent_at=c.consent_at, consent_note=c.consent_note or "",
    )


def _consent_fields(body: ContactCreate) -> dict:
    """Consent columns for a new contact. A source with no date means 'agreed now'."""
    if not body.consent_source:
        return {"consent_source": "", "consent_at": None, "consent_note": body.consent_note.strip()}
    return {
        "consent_source": body.consent_source,
        "consent_at": body.consent_at or datetime.now(timezone.utc),
        "consent_note": body.consent_note.strip(),
    }


def _get_group_or_404(session: Session, group_id: int) -> FriendGroup:
    grp = session.get(FriendGroup, group_id)
    if grp is None:
        raise HTTPException(status_code=404, detail="group_not_found")
    return grp


def _contact_count(session: Session, group_id: int) -> int:
    stmt = select(func.count()).select_from(Contact).where(Contact.group_id == group_id)
    return int(session.exec(stmt).one())


@router.post("", response_model=FriendGroupRead, status_code=status.HTTP_201_CREATED, dependencies=[Depends(scope("groups:write"))])
def create_group(
    body: FriendGroupCreate,
    session: Session = Depends(get_session),
) -> FriendGroupRead:
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name_blank")
    if session.exec(select(FriendGroup).where(FriendGroup.name == name)).first():
        raise HTTPException(status_code=409, detail="group_name_taken")
    grp = FriendGroup(name=name)
    session.add(grp)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="group_name_taken")
    session.refresh(grp)
    return FriendGroupRead(
        id=grp.id,
        name=grp.name,
        created_at=grp.created_at,
        contact_count=0,
    )


@router.get("", response_model=list[FriendGroupRead], dependencies=[Depends(scope("groups:read"))])
def list_groups(
    name: str | None = Query(default=None, description="Only the group with this name (any capitals)"),
    session: Session = Depends(get_session),
) -> list[FriendGroupRead]:
    stmt = select(FriendGroup).order_by(FriendGroup.created_at)
    if name is not None:
        stmt = stmt.where(func.lower(FriendGroup.name) == name.strip().lower())
    groups = session.exec(stmt).all()
    # One query for every group's counts (not two per group).
    counts = {
        gid: (int(n), int(missing or 0))
        for gid, n, missing in session.exec(
            select(
                Contact.group_id,
                func.count(),
                func.sum(case((Contact.consent_source == "", 1), else_=0)),
            ).group_by(Contact.group_id)
        ).all()
    }
    return [
        FriendGroupRead(
            id=g.id,
            name=g.name,
            created_at=g.created_at,
            contact_count=counts.get(g.id, (0, 0))[0],
            consent_missing=counts.get(g.id, (0, 0))[1],
        )
        for g in groups
    ]


@router.get("/{group_id}", response_model=FriendGroupDetail, dependencies=[Depends(scope("groups:read"))])
def get_group(
    group_id: int,
    request: Request,
    session: Session = Depends(get_session),
) -> FriendGroupDetail:
    grp = _get_group_or_404(session, group_id)
    contacts = session.exec(
        select(Contact).where(Contact.group_id == group_id).order_by(Contact.created_at)
    ).all()
    return FriendGroupDetail(
        id=grp.id,
        name=grp.name,
        created_at=grp.created_at,
        contacts=[_contact_read(c, request) for c in contacts],
    )


@router.patch("/{group_id}", response_model=FriendGroupRead, dependencies=[Depends(scope("groups:write"))])
def update_group(
    group_id: int,
    body: FriendGroupUpdate,
    session: Session = Depends(get_session),
) -> FriendGroupRead:
    grp = _get_group_or_404(session, group_id)
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name_blank")
    grp.name = name
    try:
        session.add(grp)
        session.execute(update(SendJob).where(SendJob.group_id == group_id).values(group_name=name))
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="group_name_taken")
    session.refresh(grp)
    return FriendGroupRead(
        id=grp.id,
        name=grp.name,
        created_at=grp.created_at,
        contact_count=_contact_count(session, grp.id),
    )


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(scope("groups:delete"))])
def delete_group(
    group_id: int,
    request: Request,
    session: Session = Depends(get_session),
) -> Response:
    grp = _get_group_or_404(session, group_id)
    # Website and keys alike: a group with a message still waiting, held or
    # being sent cannot go. Cancel or wait for those first.
    live = session.exec(
        select(SendJob.id).where(
            SendJob.group_id == group_id,
            SendJob.status.in_([JobStatus.awaiting_approval, JobStatus.pending, JobStatus.scheduled, JobStatus.running]),
        )
    ).all()
    if live:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "group_has_active_jobs",
                "detail": f"This group has {len(live)} message job(s) waiting, held or running. Cancel or wait for them first.",
                "jobs": list(live)[:20],
            },
        )

    # The send history stays. Name the group on its jobs, then detach them: a
    # negative group_id can never match a real group (ids are reused by SQLite
    # once the newest group is deleted, which would otherwise hand the old jobs
    # to the next new group).
    kept = session.exec(select(func.count()).select_from(SendJob).where(SendJob.group_id == group_id)).one()
    session.execute(
        update(SendJob).where(SendJob.group_id == group_id).values(group_name=grp.name, group_id=-group_id)
    )
    session.delete(grp)
    session.commit()
    log.info("group %r deleted; %d past job(s) kept in the history", grp.name, kept)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{group_id}/contacts",
    response_model=ContactRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(scope("contacts:write"))],
)
def add_contact(
    group_id: int,
    body: ContactCreate,
    request: Request,
    session: Session = Depends(get_session),
) -> ContactRead:
    with _contacts_lock:
        return _add_contact(group_id, body, request, session)


def _add_contact(
    group_id: int, body: ContactCreate, request: Request, session: Session
) -> ContactRead:
    _get_group_or_404(session, group_id)
    count = _contact_count(session, group_id)
    if count >= MAX_CONTACTS_PER_GROUP:
        raise HTTPException(
            status_code=409,
            detail={"error": "group_full", "max": MAX_CONTACTS_PER_GROUP},
        )
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name_blank")
    try:
        phone = normalize_phone(body.phone)
    except InvalidPhoneError as e:
        raise HTTPException(status_code=422, detail=str(e))
    existing = session.exec(
        select(Contact).where(
            Contact.group_id == group_id, Contact.phone_e164 == phone
        )
    ).first()
    if existing is not None:
        # The same person must not be messaged twice per send. (The bulk
        # route already skips duplicates; the single add now refuses them.)
        raise HTTPException(
            status_code=409,
            detail={
                "error": "duplicate_contact",
                "detail": f"{existing.name} already has this number in the group",
                "contact_id": existing.id,
            },
        )
    contact = Contact(group_id=group_id, name=name, phone_e164=phone, **_consent_fields(body))
    session.add(contact)
    session.commit()
    session.refresh(contact)
    return _contact_read(contact, request)


@router.post(
    "/{group_id}/contacts/bulk",
    response_model=BulkContactsResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(scope("contacts:write"))],
)
def bulk_add_contacts(
    group_id: int,
    body: BulkContactsRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> BulkContactsResponse:
    with _contacts_lock:
        return _bulk_add_contacts(group_id, body, request, session)


def _bulk_add_contacts(
    group_id: int, body: BulkContactsRequest, request: Request, session: Session
) -> BulkContactsResponse:
    _get_group_or_404(session, group_id)

    rejected: list[BulkRejectedReason] = []
    normalized: list[tuple[int, str, str]] = []
    for i, row in enumerate(body.contacts):
        name = row.name.strip()
        if not name:
            rejected.append(BulkRejectedReason(index=i, reason="name_blank"))
            continue
        try:
            phone = normalize_phone(row.phone)
        except InvalidPhoneError as e:
            rejected.append(BulkRejectedReason(index=i, reason=str(e)))
            continue
        normalized.append((i, name, phone))

    if rejected:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "bulk_rejected",
                "reasons": [r.model_dump() for r in rejected],
            },
        )

    existing_phones = {
        c.phone_e164
        for c in session.exec(
            select(Contact).where(Contact.group_id == group_id)
        ).all()
    }

    to_insert: list[tuple[int, str, str]] = []
    duplicates: list[tuple[int, str, str]] = []
    seen_in_batch: set[str] = set()
    for i, name, phone in normalized:
        if phone in existing_phones or phone in seen_in_batch:
            duplicates.append((i, name, phone))
            continue
        seen_in_batch.add(phone)
        to_insert.append((i, name, phone))

    existing_count = _contact_count(session, group_id)
    if existing_count + len(to_insert) > MAX_CONTACTS_PER_GROUP:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "group_full",
                "max": MAX_CONTACTS_PER_GROUP,
                "current": existing_count,
                "would_add": len(to_insert),
            },
        )

    inserted_models = [
        Contact(group_id=group_id, name=name, phone_e164=phone, **_consent_fields(body.contacts[i]))
        for i, name, phone in to_insert
    ]
    session.add_all(inserted_models)
    session.commit()
    for c in inserted_models:
        session.refresh(c)

    inserted = [_contact_read(c, request) for c in inserted_models]

    skipped: list[ContactRead] = []
    for _, name, phone in duplicates:
        existing = session.exec(
            select(Contact).where(
                Contact.group_id == group_id, Contact.phone_e164 == phone
            )
        ).first()
        if existing is not None:
            skipped.append(_contact_read(existing, request))

    return BulkContactsResponse(inserted=inserted, skipped=skipped)


@router.delete(
    "/{group_id}/contacts/{contact_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(scope("contacts:write"))],
)
def delete_contact(
    group_id: int,
    contact_id: int,
    session: Session = Depends(get_session),
) -> Response:
    _get_group_or_404(session, group_id)
    contact = session.get(Contact, contact_id)
    if contact is None or contact.group_id != group_id:
        raise HTTPException(status_code=404, detail="contact_not_found")
    session.delete(contact)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch(
    "/{group_id}/contacts/{contact_id}",
    response_model=ContactRead,
    dependencies=[Depends(scope("contacts:write"))],
)
def update_contact(
    group_id: int,
    contact_id: int,
    body: ContactUpdate,
    request: Request,
    session: Session = Depends(get_session),
) -> ContactRead:
    """Change a contact's name and/or phone."""
    with _contacts_lock:
        _get_group_or_404(session, group_id)
        contact = session.get(Contact, contact_id)
        if contact is None or contact.group_id != group_id:
            raise HTTPException(status_code=404, detail="contact_not_found")
        if all(v is None for v in (body.name, body.phone, body.consent_source, body.consent_at, body.consent_note)):
            raise HTTPException(status_code=422, detail="nothing_to_update")
        if body.consent_source is not None:
            contact.consent_source = body.consent_source
            contact.consent_at = body.consent_at or contact.consent_at or datetime.now(timezone.utc)
        elif body.consent_at is not None:
            contact.consent_at = body.consent_at
        if body.consent_note is not None:
            contact.consent_note = body.consent_note.strip()
        if body.name is not None:
            name = body.name.strip()
            if not name:
                raise HTTPException(status_code=422, detail="name_blank")
            contact.name = name
        if body.phone is not None:
            try:
                phone = normalize_phone(body.phone)
            except InvalidPhoneError as e:
                raise HTTPException(status_code=422, detail=str(e))
            clash = session.exec(
                select(Contact).where(
                    Contact.group_id == group_id,
                    Contact.phone_e164 == phone,
                    Contact.id != contact_id,
                )
            ).first()
            if clash is not None:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "duplicate_contact",
                        "detail": f"{clash.name} already has this number in the group",
                        "contact_id": clash.id,
                    },
                )
            contact.phone_e164 = phone
        session.add(contact)
        session.commit()
        session.refresh(contact)
        return _contact_read(contact, request)


@router.put(
    "/{group_id}/contacts",
    response_model=ContactSyncResponse,
    dependencies=[Depends(scope("contacts:write"))],
)
def sync_contacts(
    group_id: int,
    body: ContactSyncRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> ContactSyncResponse:
    """Make the group match the list you send. Safe to repeat.

    Every row is checked first; if any row is bad nothing changes and the
    response names the rows. With `remove_missing` the group ends up exactly
    equal to the list. With `dry_run` nothing is written.
    """
    with _contacts_lock:
        _get_group_or_404(session, group_id)

        wanted: dict[str, str] = {}  # normalised phone -> name (the last one wins)
        rejected: list[dict] = []
        for i, row in enumerate(body.contacts):
            name = row.name.strip()
            if not name:
                rejected.append({"index": i, "reason": "name_blank"})
                continue
            try:
                phone = normalize_phone(row.phone)
            except InvalidPhoneError as e:
                rejected.append({"index": i, "reason": str(e)})
                continue
            wanted[phone] = name
        if rejected:
            raise HTTPException(
                status_code=422, detail={"error": "sync_rejected", "reasons": rejected}
            )

        existing = {
            c.phone_e164: c
            for c in session.exec(select(Contact).where(Contact.group_id == group_id)).all()
        }
        kept_others = 0 if body.remove_missing else len([p for p in existing if p not in wanted])
        final_count = len(wanted) + kept_others
        if final_count > MAX_CONTACTS_PER_GROUP:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "group_full",
                    "max": MAX_CONTACTS_PER_GROUP,
                    "would_have": final_count,
                },
            )

        created = updated = unchanged = removed = 0
        for phone, name in wanted.items():
            cur = existing.get(phone)
            if cur is None:
                created += 1
                if not body.dry_run:
                    session.add(Contact(group_id=group_id, name=name, phone_e164=phone))
            elif cur.name != name:
                updated += 1
                if not body.dry_run:
                    cur.name = name
                    session.add(cur)
            else:
                unchanged += 1
        if body.remove_missing:
            for phone, cur in existing.items():
                if phone not in wanted:
                    removed += 1
                    if not body.dry_run:
                        session.delete(cur)
        if body.dry_run:
            session.rollback()
        else:
            session.commit()

        contacts = session.exec(
            select(Contact)
            .where(Contact.group_id == group_id)
            .order_by(Contact.created_at, Contact.id)
        ).all()
        return ContactSyncResponse(
            created=created,
            updated=updated,
            unchanged=unchanged,
            removed=removed,
            dry_run=body.dry_run,
            contacts=[_contact_read(c, request) for c in contacts],
        )
