"""Send-job orchestrator endpoints under /api/send and /api/jobs."""

import hashlib
import json
from datetime import datetime, timezone

from apscheduler.triggers.date import DateTrigger
from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, func, select

from app.constants import DEFAULT_MAX_DELAY_S, DEFAULT_MIN_DELAY_S, MAX_DELAY_S
from app.settings import settings
from app.models import (
    ApiKey,
    AttemptStatus,
    Contact,
    JobStatus,
    SendAttempt,
    SendJob,
)
from app.scheduler import aps_job_id, get_scheduler
from app.timeutil import UtcDatetime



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


