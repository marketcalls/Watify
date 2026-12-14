"""Rolling 24-hour sending limits.

"Used" is what was already sent in the last 24 hours plus what is waiting to be
sent (held for approval, scheduled, or running), so a cap cannot be dodged by
queueing many jobs. The sender checks again before every message.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_
from sqlmodel import Session, func, select

from app.models import AttemptStatus, Contact, JobStatus, SendAttempt, SendJob
from app.settings import settings

_LIVE = (JobStatus.awaiting_approval, JobStatus.pending, JobStatus.scheduled, JobStatus.running)


def _since() -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=24)


def used(db: Session, key_id: int | None = None, *, exclude_job: int | None = None) -> int:
    """Messages sent in the last 24 hours plus recipients still waiting.
    With key_id, only that key's jobs are counted."""
    sent_q = (
        select(func.count())
        .select_from(SendAttempt)
        .join(SendJob, SendJob.id == SendAttempt.job_id)
        .where(
            or_(
                and_(SendAttempt.status == AttemptStatus.sent, SendAttempt.sent_at >= _since()),
                # no answer from WhatsApp: it may have gone out, so it counts
                and_(SendAttempt.status == AttemptStatus.unconfirmed, SendJob.started_at >= _since()),
            )
        )
    )
    if key_id is not None:
        sent_q = sent_q.where(SendJob.api_key_id == key_id)
    total = int(db.exec(sent_q).one())

    live_q = select(SendJob).where(SendJob.status.in_(_LIVE))
    if key_id is not None:
        live_q = live_q.where(SendJob.api_key_id == key_id)
    for job in db.exec(live_q).all():
        if exclude_job is not None and job.id == exclude_job:
            continue
        waiting = int(
            db.exec(
                select(func.count())
                .select_from(SendAttempt)
                .where(SendAttempt.job_id == job.id, SendAttempt.status == AttemptStatus.pending)
            ).one()
        )
        has_attempts = int(
            db.exec(select(func.count()).select_from(SendAttempt).where(SendAttempt.job_id == job.id)).one()
        )
        if has_attempts == 0:  # a website job not started yet: its recipients are the group
            waiting = int(
                db.exec(
                    select(func.count()).select_from(Contact).where(Contact.group_id == job.group_id)
                ).one()
            )
        total += waiting
    return total


def check_new_job(db: Session, recipients: int, key_id: int | None) -> dict | None:
    """None if a job of `recipients` messages fits; otherwise the 429 detail."""
    g = used(db)
    if g + recipients > settings.daily_cap_global:
        return {
            "error": "daily_cap",
            "scope": "all messages",
            "limit": settings.daily_cap_global,
            "used": g,
            "requested": recipients,
            "detail": f"Watify sends at most {settings.daily_cap_global} messages in 24 hours; "
            f"{g} are already sent or waiting.",
        }
    if key_id is not None:
        k = used(db, key_id)
        if k + recipients > settings.daily_cap_per_key:
            return {
                "error": "daily_cap",
                "scope": "this key",
                "limit": settings.daily_cap_per_key,
                "used": k,
                "requested": recipients,
                "detail": f"This key may send at most {settings.daily_cap_per_key} messages in 24 hours; "
                f"{k} are already sent or waiting.",
            }
    return None


def room_for_one_more(db: Session, key_id: int | None, job_id: int) -> str | None:
    """Sender check before each message. The message about to go is itself a
    waiting one, so the test is 'used (counting it) <= cap'. Returns a reason
    string when the cap is already reached, else None."""
    if used(db) > settings.daily_cap_global:
        return "daily_cap:all messages"
    if key_id is not None and used(db, key_id) > settings.daily_cap_per_key:
        return "daily_cap:this key"
    return None
