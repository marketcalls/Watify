"""APScheduler singleton.

Backed by a SQLAlchemyJobStore on `app.db` so scheduled jobs survive a
backend restart. One scheduler per process — matches the wars
single-process constraint (see wars.md §7).
"""

import logging
from typing import Optional

from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler

from app.db import engine

log = logging.getLogger(__name__)

_scheduler: Optional[BackgroundScheduler] = None


def get_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = BackgroundScheduler(
            jobstores={
                "default": SQLAlchemyJobStore(
                    engine=engine, tablename="apscheduler_jobs"
                )
            },
            timezone="UTC",
        )
    return _scheduler


def start(paused: bool = False) -> None:
    """Start the scheduler. paused=True loads the job store but fires nothing
    until resume(), so startup recovery can run first."""
    s = get_scheduler()
    if not s.running:
        s.start(paused=paused)
        log.info("scheduler started%s", " (paused)" if paused else "")


def resume() -> None:
    s = get_scheduler()
    if s.running and s.state == 2:  # STATE_PAUSED
        s.resume()
        log.info("scheduler resumed")


def shutdown() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        log.info("scheduler shut down")


def aps_job_id(send_job_id: int) -> str:
    return f"send_job_{send_job_id}"
