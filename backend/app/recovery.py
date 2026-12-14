"""Startup repair of job bookkeeping after a crash, kill or long outage.

Runs once at boot, with the scheduler paused, before any job can fire.

- A job left `running` was cut off mid-send. It is marked `failed`, and its
  recipients that never got an answer are marked `failed` ("interrupted").
  It is NOT resumed: the message in flight may already have gone out, and
  resending a half-finished campaign could message people twice.
- A `pending`/`scheduled` job that is later than `missed_job_grace_s` is
  marked `missed` and never sent.
- A job still inside the grace period whose scheduler entry is gone (for
  example the process died between saving the job and scheduling it) is
  queued again.
"""

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.triggers.date import DateTrigger
from sqlmodel import Session, select

from app.db import engine
from app.models import AttemptStatus, JobStatus, SendAttempt, SendJob
from app.scheduler import aps_job_id, get_scheduler
from app.settings import settings
from app.timeutil import as_utc

log = logging.getLogger(__name__)

# The sender works through recipients in order and saves each answer, so only
# the first one still waiting can have been in flight when the backend stopped.
INTERRUPTED = "interrupted: the backend stopped while this message was being sent; it may have arrived"
NOT_ATTEMPTED = "interrupted: the backend stopped before this message was attempted; nothing was sent"


def reconcile_jobs() -> dict[str, int]:
    now = datetime.now(timezone.utc)
    grace = timedelta(seconds=settings.missed_job_grace_s)
    sched = get_scheduler()
    out = {"interrupted": 0, "missed": 0, "requeued": 0}

    with Session(engine) as s:
        for job in s.exec(select(SendJob).where(SendJob.status == JobStatus.running)).all():
            for i, a in enumerate(
                s.exec(
                    select(SendAttempt)
                    .where(SendAttempt.job_id == job.id, SendAttempt.status == AttemptStatus.pending)
                    .order_by(SendAttempt.id)
                ).all()
            ):
                a.status = AttemptStatus.unconfirmed if i == 0 else AttemptStatus.failed
                a.error = INTERRUPTED if i == 0 else NOT_ATTEMPTED
                s.add(a)
            job.status = JobStatus.failed
            job.finished_at = now
            s.add(job)
            out["interrupted"] += 1
            log.warning("job %s was running when the backend stopped; marked failed", job.id)

        # A job an API key asked for and nobody approved in time can no longer be
        # sent on schedule: it is marked missed, never released late by accident.
        for job in s.exec(select(SendJob).where(SendJob.status == JobStatus.awaiting_approval)).all():
            if job.scheduled_at is not None and now - as_utc(job.scheduled_at) > grace:
                job.status = JobStatus.missed
                job.finished_at = now
                s.add(job)
                for a in s.exec(
                    select(SendAttempt).where(
                        SendAttempt.job_id == job.id, SendAttempt.status == AttemptStatus.pending
                    )
                ).all():
                    a.status = AttemptStatus.skipped
                    a.error = "schedule_passed"
                    s.add(a)
                out["missed"] += 1

        waiting = s.exec(
            select(SendJob).where(SendJob.status.in_([JobStatus.pending, JobStatus.scheduled]))
        ).all()
        for job in waiting:
            due = as_utc(job.scheduled_at if job.status == JobStatus.scheduled and job.scheduled_at else job.created_at)
            entry = sched.get_job(aps_job_id(job.id))
            if now - due > grace:
                if entry is not None:
                    sched.remove_job(aps_job_id(job.id))
                job.status = JobStatus.missed
                job.finished_at = now
                s.add(job)
                out["missed"] += 1
                log.warning("job %s was due %s and is past the %ss grace; marked missed",
                            job.id, due.isoformat(), settings.missed_job_grace_s)
            elif entry is None:
                sched.add_job(
                    "app.sender:run_send_job",
                    trigger=DateTrigger(run_date=max(due, now)),
                    args=[job.id],
                    id=aps_job_id(job.id),
                    replace_existing=True,
                    misfire_grace_time=settings.missed_job_grace_s,
                )
                out["requeued"] += 1
                log.warning("job %s had no scheduler entry; queued again", job.id)
        s.commit()

    log.info("startup job check: %s", out)
    return out
