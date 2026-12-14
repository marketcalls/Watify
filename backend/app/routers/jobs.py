"""Send-job orchestrator endpoints under /api/send and /api/jobs."""

import hashlib
import json
import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Literal

from apscheduler.triggers.date import DateTrigger
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, or_, update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, func, select

from app import caps
from app.constants import DEFAULT_MAX_DELAY_S, DEFAULT_MIN_DELAY_S, MAX_DELAY_S
from app.db import get_session
from app.jid import redact_phone
from app.limiter import limiter
from app.settings import settings
from app.models import (
    ApiKey,
    AttemptStatus,
    Contact,
    FriendGroup,
    JobStatus,
    SendAttempt,
    SendJob,
)
from app.scheduler import aps_job_id, get_scheduler
from app.scopes import scope
from app.timeutil import ScheduleError, UtcDatetime, as_utc, parse_schedule

router = APIRouter(tags=["send"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


class SendRequest(BaseModel):
    group_id: int = Field(ge=1)
    message: str = Field(min_length=1, max_length=4096)
    schedule: str = Field(default="now")  # "now" or ISO 8601
    min_delay_s: int = Field(default=DEFAULT_MIN_DELAY_S, ge=1, le=MAX_DELAY_S)
    max_delay_s: int = Field(default=DEFAULT_MAX_DELAY_S, ge=1, le=MAX_DELAY_S)

    @field_validator("max_delay_s")
    @classmethod
    def _max_ge_min(cls, v, info):
        mn = info.data.get("min_delay_s", DEFAULT_MIN_DELAY_S)
        if v < mn:
            raise ValueError("max_delay_s must be >= min_delay_s")
        return v


class JobCounts(BaseModel):
    total: int
    pending: int
    sent: int
    failed: int
    skipped: int = 0
    # No answer from WhatsApp / backend stopped mid-send: may or may not have arrived.
    unconfirmed: int = 0


class SendJobRead(BaseModel):
    id: int
    group_id: int
    group_name: str
    # True when the group has since been deleted; group_name is then the name it had.
    group_deleted: bool = False
    message_preview: str
    status: JobStatus
    scheduled_at: UtcDatetime | None
    started_at: UtcDatetime | None
    finished_at: UtcDatetime | None
    min_delay_s: int
    max_delay_s: int
    created_at: UtcDatetime
    counts: JobCounts
    # Name of the API key that asked for this job; None when made on the website.
    api_key_name: str | None = None
    approved_at: UtcDatetime | None = None
    # How it ended, once it has ended (None while waiting or running):
    #   all_accepted     every message was accepted by WhatsApp (delivery is not confirmed)
    #   partly_accepted  some were accepted, some failed or are unconfirmed
    #   none_accepted    nothing was accepted and at least one failed
    #   unconfirmed      nothing was accepted, but some may have gone out (no answer)
    #   nothing_sent     nothing was attempted (cancelled, missed, all skipped)
    outcome: str | None = None
    # For a resend: the job whose failed recipients this one retries.
    resend_of: int | None = None


class ResendCounts(BaseModel):
    failed: int
    unconfirmed: int


class SendAttemptRead(BaseModel):
    id: int
    contact_id: int
    contact_name: str
    contact_phone_redacted: str
    status: AttemptStatus
    sent_at: UtcDatetime | None
    error: str | None
    message_id: str | None = None


class SendJobDetail(SendJobRead):
    message: str
    attempts: list[SendAttemptRead]
    # Recipients a resend would pick up now (already-resent ones are left out).
    resendable: ResendCounts = ResendCounts(failed=0, unconfirmed=0)


class ResendRequest(BaseModel):
    # Also resend to recipients whose send got no answer. They may already have
    # received the message, so this is off unless the owner says so.
    include_unconfirmed: bool = False


_TERMINAL = (JobStatus.completed, JobStatus.failed, JobStatus.cancelled, JobStatus.missed)


def _outcome(job: SendJob, c: "JobCounts") -> str | None:
    if job.status not in _TERMINAL:
        return None
    if c.sent > 0:
        return "all_accepted" if (c.failed + c.unconfirmed + c.pending) == 0 else "partly_accepted"
    if c.failed > 0:
        return "none_accepted"
    if c.unconfirmed > 0:
        return "unconfirmed"
    return "nothing_sent"


def _job_counts_many(session: Session, jobs: list[SendJob]) -> dict[int, JobCounts]:
    """Counts for many jobs with two queries in all, not six per job."""
    out: dict[int, JobCounts] = {}
    if not jobs:
        return out
    ids = [j.id for j in jobs]
    by_job: dict[int, dict[str, int]] = {i: {} for i in ids}
    for job_id, st, n in session.exec(
        select(SendAttempt.job_id, SendAttempt.status, func.count())
        .where(SendAttempt.job_id.in_(ids))
        .group_by(SendAttempt.job_id, SendAttempt.status)
    ).all():
        by_job[job_id][st.value if hasattr(st, "value") else st] = int(n)
    # Attempts are only created when a job starts. Until then show how many
    # people it is going to, instead of a confusing 0 / 0.
    waiting = [j for j in jobs if not by_job[j.id] and j.status in (JobStatus.pending, JobStatus.scheduled)]
    expected: dict[int, int] = {}
    if waiting:
        gids = {j.group_id for j in waiting}
        for gid, n in session.exec(
            select(Contact.group_id, func.count()).where(Contact.group_id.in_(gids)).group_by(Contact.group_id)
        ).all():
            expected[gid] = int(n)
    for j in jobs:
        c = by_job[j.id]
        total = sum(c.values())
        if total == 0 and j in waiting:
            e = expected.get(j.group_id, 0)
            out[j.id] = JobCounts(total=e, pending=e, sent=0, failed=0)
            continue
        out[j.id] = JobCounts(
            total=total,
            pending=c.get("pending", 0),
            sent=c.get("sent", 0),
            failed=c.get("failed", 0),
            skipped=c.get("skipped", 0),
            unconfirmed=c.get("unconfirmed", 0),
        )
    return out


def _job_counts(session: Session, job_id: int, job: SendJob | None = None) -> JobCounts:
    if job is None:
        job = session.get(SendJob, job_id)
    return _job_counts_many(session, [job])[job.id]


def _key_names(session: Session, jobs: list[SendJob]) -> dict[int, str]:
    ids = {j.api_key_id for j in jobs if j.api_key_id}
    if not ids:
        return {}
    return {k.id: k.name for k in session.exec(select(ApiKey).where(ApiKey.id.in_(ids))).all()}


def _job_to_read(
    session: Session,
    job: SendJob,
    *,
    group_name: str | None,
    counts: JobCounts | None = None,
    key_names: dict[int, str] | None = None,
) -> SendJobRead:
    deleted = job.group_id is None or job.group_id < 1 or group_name is None
    if counts is None:
        counts = _job_counts(session, job.id, job)
    if key_names is None:
        key_names = _key_names(session, [job])
    return SendJobRead(
        id=job.id,
        group_id=job.group_id,
        group_name=group_name or job.group_name or "(deleted group)",
        group_deleted=deleted,
        message_preview=(job.message[:80] + "...") if len(job.message) > 80 else job.message,
        status=job.status,
        scheduled_at=job.scheduled_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        min_delay_s=job.min_delay_s,
        max_delay_s=job.max_delay_s,
        created_at=job.created_at,
        counts=counts,
        outcome=_outcome(job, counts),
        resend_of=job.resend_of_job_id,
        api_key_name=key_names.get(job.api_key_id) if job.api_key_id else None,
        approved_at=job.approved_at,
    )


_create_lock = threading.Lock()
_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


def _body_hash(body: "SendRequest", min_d: int, max_d: int) -> str:
    canon = json.dumps(
        [body.group_id, body.message, body.schedule, min_d, max_d], sort_keys=True, ensure_ascii=False
    )
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _schedule_job(session: Session, job: SendJob, run_at: datetime) -> None:
    try:
        get_scheduler().add_job(
            "app.sender:run_send_job",
            trigger=DateTrigger(run_date=run_at),
            args=[job.id],
            id=aps_job_id(job.id),
            replace_existing=True,
            misfire_grace_time=settings.missed_job_grace_s,
        )
    except Exception:  # noqa: BLE001
        job.status = JobStatus.failed
        job.finished_at = _now()
        session.add(job)
        session.commit()
        raise HTTPException(
            status_code=503,
            detail={"error": "scheduler_unavailable", "detail": "the job could not be scheduled and was not sent"},
        )


@router.post(
    "/api/send",
    response_model=SendJobRead,
    status_code=201,
    dependencies=[Depends(scope("send:create"))],
)
@limiter.limit(settings.rate_limit_send)
def create_send(
    request: Request,
    response: Response,
    body: SendRequest,
    idempotency_key: str | None = Header(default=None),
    session: Session = Depends(get_session),
) -> SendJobRead:
    """Send or schedule a message to a group.

    From the website the job is queued at once. With an API key the job is
    created as `awaiting_approval` and nothing is sent until the owner approves
    it on the website; a key must also send an `Idempotency-Key` header, so a
    retry returns the same job instead of making a second one.
    """
    principal = getattr(request.state, "principal", None)
    key_id = principal.id if principal is not None else None

    group = session.get(FriendGroup, body.group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="group_not_found")

    contacts = list(
        session.exec(
            select(Contact).where(Contact.group_id == body.group_id).order_by(Contact.created_at, Contact.id)
        ).all()
    )
    if not contacts:
        raise HTTPException(status_code=422, detail="group_has_no_contacts")

    min_d, max_d = body.min_delay_s, body.max_delay_s
    idem: str | None = None
    if principal is not None:
        floor = settings.key_min_delay_s
        given = body.model_fields_set
        min_d = body.min_delay_s if "min_delay_s" in given else max(DEFAULT_MIN_DELAY_S, floor)
        if min_d < floor:
            raise HTTPException(
                status_code=422,
                detail={"error": "delay_too_short", "min": floor,
                        "detail": f"a key must leave at least {floor} seconds between messages"},
            )
        max_d = body.max_delay_s if "max_delay_s" in given else max(DEFAULT_MAX_DELAY_S, min_d)
        if max_d < min_d:
            raise HTTPException(status_code=422, detail="max_delay_s must be >= min_delay_s")
        idem = (idempotency_key or "").strip()
        if not idem:
            raise HTTPException(
                status_code=400,
                detail={"error": "idempotency_key_required",
                        "detail": "send an Idempotency-Key header (8-128 letters, digits . _ : -) so a retry cannot message everyone twice"},
            )
        if not _IDEMPOTENCY_KEY.match(idem):
            raise HTTPException(
                status_code=400,
                detail={"error": "idempotency_key_invalid",
                        "detail": "the Idempotency-Key must be 8-128 letters, digits or . _ : -"},
            )

    if body.schedule == "now":
        run_at = _now()
        status_val = JobStatus.pending
        scheduled_at = None
    else:
        try:
            # Aware UTC. A time with no zone is refused, never guessed.
            run_at = parse_schedule(body.schedule)
        except ScheduleError as e:
            raise HTTPException(
                status_code=422,
                detail={"error": e.code, "detail": e.message},
            )
        if run_at <= _now():
            raise HTTPException(status_code=422, detail="schedule_in_past")
        status_val = JobStatus.scheduled
        scheduled_at = run_at

    digest = _body_hash(body, min_d, max_d)

    def replay(existing: SendJob) -> SendJobRead:
        if existing.body_hash != digest:
            raise HTTPException(
                status_code=409,
                detail={"error": "idempotency_conflict",
                        "detail": "this Idempotency-Key was already used for a different message",
                        "job_id": existing.id},
            )
        response.status_code = 200
        response.headers["Idempotent-Replay"] = "true"
        return _job_to_read(session, existing, group_name=group.name)

    # One at a time, so two parallel requests cannot both pass the cap or both
    # create the same idempotent job.
    with _create_lock:
        if principal is not None:
            existing = session.exec(
                select(SendJob).where(SendJob.api_key_id == key_id, SendJob.idempotency_key == idem)
            ).first()
            if existing is not None:
                return replay(existing)

        over = caps.check_new_job(session, len(contacts), key_id)
        if over is not None:
            raise HTTPException(status_code=429, detail=over)

        job = SendJob(
            group_id=body.group_id,
            group_name=group.name,
            message=body.message,
            status=JobStatus.awaiting_approval if principal is not None else status_val,
            scheduled_at=scheduled_at,
            min_delay_s=min_d,
            max_delay_s=max_d,
            api_key_id=key_id,
            idempotency_key=idem,
            body_hash=digest if principal is not None else None,
        )
        session.add(job)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            existing = session.exec(
                select(SendJob).where(SendJob.api_key_id == key_id, SendJob.idempotency_key == idem)
            ).first()
            if existing is None:
                raise
            return replay(existing)
        session.refresh(job)

        if principal is not None:
            # The audience is fixed now, so a later change to the group cannot
            # change what the owner approves.
            for c in contacts:
                session.add(
                    SendAttempt(
                        job_id=job.id,
                        contact_id=c.id,
                        status=AttemptStatus.pending,
                        phone_e164=c.phone_e164,
                        contact_name=c.name,
                    )
                )
            session.commit()
            return _job_to_read(session, job, group_name=group.name)

    _schedule_job(session, job, run_at)
    return _job_to_read(session, job, group_name=group.name)


def _resend_candidates(session: Session, job: SendJob) -> tuple[list[SendAttempt], list[SendAttempt]]:
    """(failed, unconfirmed) attempts of this job that a resend could retry now.

    One that already has a resend underway, delivered, unconfirmed or refused
    because the person opted out is left out, so the same failure is never
    resent twice. A resend that itself failed, or was cancelled or rejected,
    frees it again."""
    rows = list(
        session.exec(
            select(SendAttempt)
            .where(
                SendAttempt.job_id == job.id,
                SendAttempt.status.in_([AttemptStatus.failed, AttemptStatus.unconfirmed]),
            )
            .order_by(SendAttempt.id)
        ).all()
    )
    if not rows:
        return [], []
    blocked = set(
        session.exec(
            select(SendAttempt.source_attempt_id).where(
                SendAttempt.source_attempt_id.in_([a.id for a in rows]),
                or_(
                    SendAttempt.status.in_(
                        [AttemptStatus.pending, AttemptStatus.sent, AttemptStatus.unconfirmed]
                    ),
                    and_(SendAttempt.status == AttemptStatus.skipped, SendAttempt.error == "opted_out"),
                ),
            )
        ).all()
    )
    rows = [a for a in rows if a.id not in blocked]
    return (
        [a for a in rows if a.status == AttemptStatus.failed],
        [a for a in rows if a.status == AttemptStatus.unconfirmed],
    )


@router.post(
    "/api/jobs/{job_id}/resend",
    response_model=SendJobRead,
    status_code=201,
    dependencies=[Depends(scope("send:create"))],
)
@limiter.limit(settings.rate_limit_send)
def resend_job(
    request: Request,
    response: Response,
    job_id: int,
    body: ResendRequest = ResendRequest(),
    idempotency_key: str | None = Header(default=None),
    session: Session = Depends(get_session),
) -> SendJobRead:
    """Send again to the recipients of a finished job whose send failed.

    Recipients who were accepted, skipped or opted out are never included, and
    those with no answer from WhatsApp (they may already have the message) only
    when `include_unconfirmed` is true. People come from the saved copy of who
    each message went to, so it works after the group or a contact was deleted
    or edited. From the website it starts at once; with an API key it is held
    for the owner's approval and needs an Idempotency-Key, exactly like /api/send.
    """
    principal = getattr(request.state, "principal", None)
    key_id = principal.id if principal is not None else None
    src = session.get(SendJob, job_id)
    if src is None:
        raise HTTPException(status_code=404, detail="job_not_found")
    if src.status not in _TERMINAL:
        raise HTTPException(
            status_code=409,
            detail={"error": "job_not_finished", "detail": "wait until this job has finished before resending its failures"},
        )

    idem: str | None = None
    if principal is not None:
        idem = (idempotency_key or "").strip()
        if not idem:
            raise HTTPException(
                status_code=400,
                detail={"error": "idempotency_key_required",
                        "detail": "send an Idempotency-Key header (8-128 letters, digits . _ : -) so a retry cannot message the same people twice"},
            )
        if not _IDEMPOTENCY_KEY.match(idem):
            raise HTTPException(
                status_code=400,
                detail={"error": "idempotency_key_invalid",
                        "detail": "the Idempotency-Key must be 8-128 letters, digits or . _ : -"},
            )
    digest = hashlib.sha256(
        json.dumps(["resend", job_id, bool(body.include_unconfirmed)]).encode()
    ).hexdigest()
    group = session.get(FriendGroup, src.group_id) if src.group_id and src.group_id > 0 else None
    gname = group.name if group else None

    with _create_lock:
        if principal is not None:
            existing = session.exec(
                select(SendJob).where(SendJob.api_key_id == key_id, SendJob.idempotency_key == idem)
            ).first()
            if existing is not None:
                if existing.body_hash != digest:
                    raise HTTPException(
                        status_code=409,
                        detail={"error": "idempotency_conflict",
                                "detail": "this Idempotency-Key was already used for a different request",
                                "job_id": existing.id},
                    )
                response.status_code = 200
                response.headers["Idempotent-Replay"] = "true"
                return _job_to_read(session, existing, group_name=gname)

        failed_c, unconf_c = _resend_candidates(session, src)
        picked = failed_c + (unconf_c if body.include_unconfirmed else [])
        targets: list[tuple[SendAttempt, str, str]] = []
        for a in picked:
            phone, name = a.phone_e164, a.contact_name
            if not phone or not name:  # an older row: fall back to the contact
                c = session.get(Contact, a.contact_id)
                phone = phone or (c.phone_e164 if c else None)
                name = name or (c.name if c else None)
            if phone:
                targets.append((a, phone, name or ""))
        if not targets:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "nothing_to_resend",
                    "detail": "no failed recipient is left to resend (already resent, delivered, or opted out)",
                    "unconfirmed_not_included": 0 if body.include_unconfirmed else len(unconf_c),
                },
            )
        over = caps.check_new_job(session, len(targets), key_id)
        if over is not None:
            raise HTTPException(status_code=429, detail=over)

        min_d, max_d = src.min_delay_s, src.max_delay_s
        if principal is not None:
            min_d = max(min_d, settings.key_min_delay_s)
            max_d = max(max_d, min_d)
        job = SendJob(
            group_id=src.group_id,
            group_name=src.group_name or gname,
            message=src.message,
            status=JobStatus.awaiting_approval if principal is not None else JobStatus.pending,
            min_delay_s=min_d,
            max_delay_s=max_d,
            api_key_id=key_id,
            idempotency_key=idem,
            body_hash=digest if principal is not None else None,
            resend_of_job_id=src.id,
        )
        session.add(job)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(status_code=409, detail="idempotency_conflict")
        session.refresh(job)
        for a, phone, name in targets:
            session.add(
                SendAttempt(
                    job_id=job.id,
                    contact_id=a.contact_id,
                    status=AttemptStatus.pending,
                    phone_e164=phone,
                    contact_name=name,
                    source_attempt_id=a.id,
                )
            )
        session.commit()

    if principal is None:
        _schedule_job(session, job, _now())
    return _job_to_read(session, job, group_name=gname)


def _skip_pending(session: Session, job_id: int, reason: str) -> None:
    for a in session.exec(
        select(SendAttempt).where(SendAttempt.job_id == job_id, SendAttempt.status == AttemptStatus.pending)
    ).all():
        a.status = AttemptStatus.skipped
        a.error = reason
        session.add(a)


@router.post("/api/jobs/{job_id}/approve", response_model=SendJobRead)
def approve_job(job_id: int, session: Session = Depends(get_session)) -> SendJobRead:
    """Browser only. Release a job an API key asked for. A race with a reject or
    a cancel has exactly one winner; the loser gets 409."""
    job = session.get(SendJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job_not_found")
    if job.status != JobStatus.awaiting_approval:
        raise HTTPException(status_code=409, detail="not_awaiting_approval")
    now = _now()
    if job.scheduled_at is None:
        new_status, run_at = JobStatus.pending, now
    else:
        run_at = as_utc(job.scheduled_at)
        if run_at <= now:
            session.execute(
                update(SendJob)
                .where(SendJob.id == job_id, SendJob.status == JobStatus.awaiting_approval)
                .values(status=JobStatus.missed, finished_at=now)
            )
            _skip_pending(session, job_id, "schedule_passed")
            session.commit()
            raise HTTPException(
                status_code=409,
                detail={"error": "schedule_passed",
                        "detail": "the time this was to be sent has passed, so it was not sent; ask for it again"},
            )
        new_status = JobStatus.scheduled
    won = session.execute(
        update(SendJob)
        .where(SendJob.id == job_id, SendJob.status == JobStatus.awaiting_approval)
        .values(status=new_status, approved_at=now)
    ).rowcount
    session.commit()
    if not won:
        raise HTTPException(status_code=409, detail="not_awaiting_approval")
    session.refresh(job)
    _schedule_job(session, job, run_at)
    group = session.get(FriendGroup, job.group_id)
    return _job_to_read(session, job, group_name=group.name if group else None)


@router.post("/api/jobs/{job_id}/reject", response_model=SendJobRead)
def reject_job(job_id: int, session: Session = Depends(get_session)) -> SendJobRead:
    """Browser only. Refuse a job an API key asked for; nothing is sent."""
    job = session.get(SendJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job_not_found")
    won = session.execute(
        update(SendJob)
        .where(SendJob.id == job_id, SendJob.status == JobStatus.awaiting_approval)
        .values(status=JobStatus.cancelled, finished_at=_now())
    ).rowcount
    if not won:
        session.rollback()
        raise HTTPException(status_code=409, detail="not_awaiting_approval")
    _skip_pending(session, job_id, "rejected")
    session.commit()
    session.refresh(job)
    group = session.get(FriendGroup, job.group_id)
    return _job_to_read(session, job, group_name=group.name if group else None)


@router.get("/api/jobs", response_model=list[SendJobRead], dependencies=[Depends(scope("jobs:read"))])
def list_jobs(
    job_status: JobStatus | None = Query(default=None, alias="status", description="Only jobs in this status"),
    group_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=200, ge=1, le=500),
    before: int | None = Query(default=None, ge=1, description="Only jobs with an id below this (paging)"),
    session: Session = Depends(get_session),
) -> list[SendJobRead]:
    stmt = (
        select(SendJob, FriendGroup)
        .join(FriendGroup, FriendGroup.id == SendJob.group_id, isouter=True)
        .order_by(SendJob.created_at.desc(), SendJob.id.desc())
        .limit(limit)
    )
    if job_status is not None:
        stmt = stmt.where(SendJob.status == job_status)
    if group_id is not None:
        stmt = stmt.where(SendJob.group_id == group_id)
    if before is not None:
        stmt = stmt.where(SendJob.id < before)
    rows = session.exec(stmt).all()
    jobs_ = [j for j, _ in rows]
    counts = _job_counts_many(session, jobs_)
    names = _key_names(session, jobs_)
    return [
        _job_to_read(session, j, group_name=g.name if g else None, counts=counts[j.id], key_names=names)
        for j, g in rows
    ]


class JobsSummary(BaseModel):
    sent_24h: int = Field(description="Messages WhatsApp accepted in the last 24 hours (the number the daily cap counts)")
    jobs_24h: int = Field(description="Jobs created in the last 24 hours")
    jobs_since: int | None = Field(default=None, description="Jobs created since `since`; null when `since` is not given")


@router.get("/api/jobs/summary", response_model=JobsSummary, dependencies=[Depends(scope("jobs:read"))])
def jobs_summary(
    since: datetime | None = Query(default=None, description="Also count jobs created since this time (a zone-aware timestamp, for example the start of the user's day)"),
    session: Session = Depends(get_session),
) -> JobsSummary:
    """Exact counts for dashboards, from the database, however many jobs there are. (The jobs list
    is capped, so adding up its pages undercounts on a busy day.)"""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    sent = session.exec(
        select(func.count()).select_from(SendAttempt).where(
            SendAttempt.status == AttemptStatus.sent, SendAttempt.sent_at >= cutoff
        )
    ).one()
    day = session.exec(select(func.count()).select_from(SendJob).where(SendJob.created_at >= cutoff)).one()
    since_n = None
    if since is not None:
        since_n = session.exec(
            select(func.count()).select_from(SendJob).where(SendJob.created_at >= as_utc(since))
        ).one()
    return JobsSummary(sent_24h=int(sent), jobs_24h=int(day), jobs_since=None if since_n is None else int(since_n))


@router.get(
    "/api/jobs/{job_id}", response_model=SendJobDetail, dependencies=[Depends(scope("jobs:read"))]
)
def get_job(
    job_id: int,
    session: Session = Depends(get_session),
) -> SendJobDetail:
    job = session.get(SendJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job_not_found")
    group = session.get(FriendGroup, job.group_id)
    group_name = group.name if group else None

    attempts_rows = session.exec(
        select(SendAttempt, Contact)
        .join(Contact, Contact.id == SendAttempt.contact_id, isouter=True)
        .where(SendAttempt.job_id == job_id)
        .order_by(SendAttempt.id)
    ).all()

    attempts = [
        SendAttemptRead(
            id=a.id,
            contact_id=a.contact_id,
            contact_name=a.contact_name or (c.name if c else ""),
            contact_phone_redacted=redact_phone(a.phone_e164 or (c.phone_e164 if c else "")),
            status=a.status,
            sent_at=a.sent_at,
            error=a.error,
            message_id=a.message_id,
        )
        for a, c in attempts_rows
    ]

    base = _job_to_read(session, job, group_name=group_name)
    failed_c, unconf_c = _resend_candidates(session, job)
    return SendJobDetail(
        **base.model_dump(),
        message=job.message,
        attempts=attempts,
        resendable=ResendCounts(failed=len(failed_c), unconfirmed=len(unconf_c)),
    )


@router.delete(
    "/api/jobs/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(scope("jobs:cancel"))],
)
def cancel_job(
    job_id: int,
    request: Request,
    session: Session = Depends(get_session),
) -> Response:
    job = session.get(SendJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job_not_found")
    principal = getattr(request.state, "principal", None)
    if principal is not None and job.api_key_id != principal.id:
        # A key may only cancel what it created itself.
        raise HTTPException(
            status_code=403,
            detail={"error": "not_your_job", "detail": "this key can only cancel jobs it created"},
        )
    if job.status in (
        JobStatus.completed,
        JobStatus.failed,
        JobStatus.cancelled,
        JobStatus.missed,
    ):
        raise HTTPException(status_code=409, detail="job_already_terminal")

    not_started = job.status != JobStatus.running
    job.status = JobStatus.cancelled
    job.finished_at = _now()
    session.add(job)
    if not_started:
        _skip_pending(session, job_id, "cancelled")
    session.commit()

    try:
        get_scheduler().remove_job(aps_job_id(job_id))
    except Exception:  # noqa: BLE001 - job may have already fired
        pass

    return Response(status_code=status.HTTP_204_NO_CONTENT)
