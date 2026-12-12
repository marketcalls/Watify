"""Send-job orchestrator endpoints under /api/send and /api/jobs."""

import hashlib
import json
import re
import threading
from datetime import datetime, timezone
from typing import Literal

from apscheduler.triggers.date import DateTrigger
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import update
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


def _job_counts(session: Session, job_id: int, job: SendJob | None = None) -> JobCounts:
    total = int(
        session.exec(
            select(func.count())
            .select_from(SendAttempt)
            .where(SendAttempt.job_id == job_id)
        ).one()
    )

    def by(s: AttemptStatus) -> int:
        return int(
            session.exec(
                select(func.count())
                .select_from(SendAttempt)
                .where(SendAttempt.job_id == job_id, SendAttempt.status == s)
            ).one()
        )

    if total == 0 and job is not None and job.status in (JobStatus.pending, JobStatus.scheduled):
        # Attempts are only created when the job starts. Until then, show how
        # many people it is going to, instead of a confusing 0 / 0.
        expected = int(
            session.exec(
                select(func.count()).select_from(Contact).where(Contact.group_id == job.group_id)
            ).one()
        )
        return JobCounts(total=expected, pending=expected, sent=0, failed=0)

    return JobCounts(
        total=total,
        pending=by(AttemptStatus.pending),
        sent=by(AttemptStatus.sent),
        failed=by(AttemptStatus.failed),
        skipped=by(AttemptStatus.skipped),
    )


def _job_to_read(
    session: Session, job: SendJob, *, group_name: str | None
) -> SendJobRead:
    deleted = job.group_id is None or job.group_id < 1 or group_name is None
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
        counts=_job_counts(session, job.id, job),
        api_key_name=(k.name if job.api_key_id and (k := session.get(ApiKey, job.api_key_id)) else None),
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
    return [_job_to_read(session, j, group_name=g.name if g else None) for j, g in rows]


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
    return SendJobDetail(
        **base.model_dump(),
        message=job.message,
        attempts=attempts,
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
