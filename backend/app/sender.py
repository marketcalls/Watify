"""Job runner: walks a SendJob's contacts and dispatches one message at a time.

This is the function APScheduler calls. It owns its own DB session, picks
a random delay per recipient within [min_delay_s, max_delay_s], queues the
send into the wars worker, records a SendAttempt, and updates job status.

The function must be importable by string — APScheduler stores
`("app.sender:run_send_job", args=(job_id,))` in the SQLAlchemy jobstore
and re-imports it on next start, so do not move or rename without a
migration.
"""

import logging
import random
import threading
import time
from datetime import datetime, timezone

from sqlalchemy.exc import OperationalError
from sqlmodel import Session, select

from app import alerts, caps
from app.db import engine
from app.models import (
    AttemptStatus,
    Contact,
    JobStatus,
    OptOut,
    SendAttempt,
    SendJob,
)
from app.settings import settings
from app.whatsapp import SendTimeout, WaSingleton

log = logging.getLogger(__name__)


# A recipient is only failed for "WhatsApp not ready" after waiting this long
# for it to come back (reconnects usually take a few seconds).
READY_WAIT_S = 30.0


# One job at a time: two jobs sending together would interleave their messages
# and break the pause between them. Others wait here, still "pending".
_SEND_LOCK = threading.Lock()


def _commit_retry(s: Session, apply, what: str, tries: int = 8) -> None:
    """Save a result, riding out a short database fault (locked, or storage briefly
    full). `apply` sets the fields and adds the rows; after a failed commit the
    session is rolled back and `apply` runs again, so nothing is half saved. Gives
    up after about half a minute and raises (the start-up repair then closes the job)."""
    delay = 1.0
    for n in range(1, tries + 1):
        try:
            apply()
            s.commit()
            return
        except OperationalError as e:
            s.rollback()
            if n == tries:
                raise
            log.warning("send_job: could not save %s (%s); retrying in %.0fs", what, str(getattr(e, "orig", e))[:80], delay)
            time.sleep(delay)
            delay = min(delay * 1.6, 8.0)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _wait_until_ready(max_wait: float) -> str:
    """Return the client state, waiting up to max_wait seconds for 'ready'.

    Waiting is pointless, so it is skipped, when the link cannot come back by
    itself: WhatsApp wants a new QR ("relink_needed"), or the owner pressed
    Disconnect ("manual_disconnect"). Those come back as the reason instead of
    a state name."""
    deadline = time.monotonic() + max_wait
    while True:
        snap = WaSingleton.snapshot()
        if snap.state == "ready":
            return "ready"
        if snap.problem_code == "relink_needed":
            return "relink_needed"
        if snap.state == "disconnected" and snap.problem_code is None and WaSingleton.manual_disconnect():
            return "manual_disconnect"
        if time.monotonic() >= deadline:
            return snap.state
        time.sleep(0.25)


def run_send_job(job_id: int) -> None:
    log.info("send_job %s: started", job_id)
    with _SEND_LOCK:
        _run_send_job(job_id)


def _is_opted_out(s: Session, phone: str) -> bool:
    return s.get(OptOut, phone) is not None


def _announce_finish(s: Session, job_id: int) -> None:
    """Tell the owner outside the app how a send ended (needs WATIFY_ALERT_WEBHOOK_URL). Counts only: no
    names, numbers or message text."""
    try:
        job = s.get(SendJob, job_id)
        if job is None or job.status == JobStatus.cancelled:
            return
        counts: dict[str, int] = {}
        for st in s.exec(select(SendAttempt.status).where(SendAttempt.job_id == job_id)).all():
            counts[st.value] = counts.get(st.value, 0) + 1
        parts = [f"{counts[k]} {label}" for k, label in (("sent", "sent"), ("failed", "failed"), ("unconfirmed", "not confirmed"), ("skipped", "skipped")) if counts.get(k)]
        alerts.notify("job_finished", f"Watify: the send to '{job.group_name or 'a group'}' finished: {', '.join(parts) or 'nobody was messaged'}.")
    except Exception:  # noqa: BLE001
        log.debug("could not announce the end of send_job %s", job_id, exc_info=True)


def _has_consent(s: Session, attempt: SendAttempt) -> bool:
    """True when the contact behind this recipient has a consent record. A deleted contact has none."""
    c = s.get(Contact, attempt.contact_id) if attempt.contact_id is not None else None
    return c is not None and bool(c.consent_source)


def _run_send_job(job_id: int) -> None:
    with Session(engine) as s:
        job = s.get(SendJob, job_id)
        if job is None:
            log.warning("send_job %s: not found", job_id)
            return
        if job.status not in (JobStatus.pending, JobStatus.scheduled):
            # cancelled, still waiting for approval, or already finished
            log.info("send_job %s: not started (status %s)", job_id, job.status)
            return

        def _mark_running() -> None:
            job.status = JobStatus.running
            job.started_at = _now()
            s.add(job)

        _commit_retry(s, _mark_running, "job start")
        s.refresh(job)

        # A job made with an API key already holds its recipients, fixed when it
        # was asked for and approved. A website job takes the group as it is now.
        pending: list[SendAttempt] = list(
            s.exec(
                select(SendAttempt)
                .where(SendAttempt.job_id == job.id, SendAttempt.status == AttemptStatus.pending)
                .order_by(SendAttempt.id)
            ).all()
        )
        if not pending and not s.exec(select(SendAttempt.id).where(SendAttempt.job_id == job.id)).first():
            contacts = list(
                s.exec(
                    select(Contact)
                    .where(Contact.group_id == job.group_id)
                    .order_by(Contact.created_at)
                ).all()
            )
            # Persist all attempts as pending up front so the UI can see them.
            for c in contacts:
                a = SendAttempt(
                    job_id=job.id,
                    contact_id=c.id,
                    status=AttemptStatus.pending,
                    phone_e164=c.phone_e164,
                    contact_name=c.name,
                )
                s.add(a)
                pending.append(a)
            s.commit()
            for a in pending:
                s.refresh(a)

        any_failed = False
        outage = False  # a full wait already ended with WhatsApp still down
        crashed: str | None = None
        try:
            for attempt in pending:
                # Honor cancellation between attempts.
                current = s.get(SendJob, job_id)
                if current is None or current.status == JobStatus.cancelled:
                    log.info("send_job %s: cancelled mid-flight", job_id)
                    break
                phone = attempt.phone_e164
                if not phone:  # an older row: fall back to the contact
                    c = s.get(Contact, attempt.contact_id)
                    phone = c.phone_e164 if c else None
                if not phone:
                    any_failed = True

                    def _no_contact() -> None:
                        attempt.status = AttemptStatus.failed
                        attempt.error = "contact_missing"
                        s.add(attempt)

                    _commit_retry(s, _no_contact, "recipient result")
                    continue

                lo = max(1, job.min_delay_s)
                hi = max(lo, job.max_delay_s)
                delay = random.uniform(lo, hi)
                log.info(
                    "send_job %s: attempt %s delay=%.1fs",
                    job_id,
                    attempt.id,
                    delay,
                )
                time.sleep(delay)

                # Checked at the last moment, after the pause: the owner may have
                # cancelled, or added this number to the do-not-message list.
                current = s.get(SendJob, job_id)
                s.refresh(current)
                if current.status == JobStatus.cancelled:
                    break
                if _is_opted_out(s, phone):
                    def _opted_out() -> None:
                        attempt.status = AttemptStatus.skipped
                        attempt.error = "opted_out"
                        s.add(attempt)

                    _commit_retry(s, _opted_out, "recipient result")
                    continue
                if settings.require_consent and not _has_consent(s, attempt):
                    def _no_consent() -> None:
                        attempt.status = AttemptStatus.skipped
                        attempt.error = "no_consent"
                        s.add(attempt)

                    _commit_retry(s, _no_consent, "recipient result")
                    continue
                over = caps.room_for_one_more(s, job.api_key_id, job_id)
                if over:
                    for rest in pending:
                        s.refresh(rest)
                        if rest.status == AttemptStatus.pending:
                            rest.status = AttemptStatus.failed
                            rest.error = over
                            s.add(rest)
                    s.commit()
                    any_failed = True
                    log.warning("send_job %s: stopped, %s", job_id, over)
                    break

                # After one full wait with no recovery, don't make every
                # remaining recipient wait again: fail them fast, but keep
                # checking so a recovery mid-job is still picked up.
                # What happened to this recipient, held in plain variables so a
                # failed save can be repeated without sending again.
                state = _wait_until_ready(0 if outage else READY_WAIT_S)
                outage = state != "ready"
                result: dict = {}
                if state != "ready":
                    result = {"status": AttemptStatus.failed, "error": f"wa_not_ready:{state}"}
                    any_failed = True
                else:
                    try:
                        # Blocks until WhatsApp accepts or refuses this one
                        # message; "sent" below means accepted, with its id.
                        mid = WaSingleton.send_to(phone, job.message)
                        result = {"status": AttemptStatus.sent, "message_id": mid, "sent_at": _now()}
                    except SendTimeout as e:
                        # No answer: it may still arrive. Not the same as refused.
                        result = {"status": AttemptStatus.unconfirmed, "error": str(e)[:512]}
                        any_failed = True
                    except Exception as e:  # noqa: BLE001
                        result = {"status": AttemptStatus.failed, "error": (str(e) or type(e).__name__)[:512]}
                        any_failed = True

                def _save_result() -> None:
                    for k, v in result.items():
                        setattr(attempt, k, v)
                    s.add(attempt)

                _commit_retry(s, _save_result, "recipient result")
        except Exception as e:  # noqa: BLE001
            # Never leave the job "running": record what happened and fall
            # through to the final status below.
            log.exception("send_job %s: crashed", job_id)
            crashed = f"{type(e).__name__}: {e}"[:480]
            any_failed = True
            s.rollback()

        if crashed:
            def _abort_rest() -> None:
                for a in pending:
                    s.refresh(a)
                    if a.status == AttemptStatus.pending:
                        a.status = AttemptStatus.failed
                        a.error = f"job_aborted: {crashed}"[:512]
                        s.add(a)

            _commit_retry(s, _abort_rest, "aborted recipients")

        # Final status
        job = s.get(SendJob, job_id)
        if job is None:
            return
        def _finish() -> None:
            if job.status == JobStatus.cancelled:
                # Whatever was never sent is not "pending" any more.
                for a in pending:
                    s.refresh(a)
                    if a.status == AttemptStatus.pending:
                        a.status = AttemptStatus.skipped
                        a.error = "cancelled"
                        s.add(a)
            else:
                job.status = JobStatus.failed if any_failed else JobStatus.completed
            job.finished_at = _now()
            s.add(job)

        _commit_retry(s, _finish, "job result")
        _announce_finish(s, job_id)
    log.info("send_job %s: finished", job_id)
