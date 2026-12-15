"""Owner-facing privacy tools: export everything, erase one person, purge old history.

All three work on the database directly so the website routes, the start-up purge,
the daily purge and `scripts/privacy.py` share one implementation.

Decisions (see docs/audit/loops/watify-privacy-at-rest-eval-loop-2026-12-14.md):
- Erase removes a number and its name from contacts, from every job's recipient rows
  and from the audit trail. It keeps the recipient rows themselves, so job counts and
  outcomes stay true. It does NOT remove the do-not-message entry: that list exists
  to keep messaging someone who asked not to be messaged, so it needs the number.
- Purge deletes only finished jobs (completed, failed, cancelled, missed) and old audit
  rows. Waiting, running and awaiting-approval jobs, groups, contacts and the
  do-not-message list are never purged.
- After either, the free pages are zeroed (PRAGMA secure_delete) and the write-ahead
  log is truncated, so deleted text is not left in the file.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlmodel import Session, select

from app.db import engine
from app.jid import normalize_phone
from app.models import (
    ApiAudit,
    ApiKey,
    Contact,
    FriendGroup,
    OptOut,
    SendAttempt,
    SendJob,
)

log = logging.getLogger(__name__)

FINISHED = ("completed", "failed", "cancelled", "missed")
ERASED = "(erased)"
_LONG_DIGITS = re.compile(r"\d{8,15}")


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


def _compact() -> None:
    """Fold the write-ahead log into the file and truncate it, so freed (zeroed) pages are final."""
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:  # noqa: BLE001
        log.warning("could not truncate the write-ahead log after a privacy operation", exc_info=True)


# ------------------------------------------------------------------ export
def export_chunks() -> Iterator[str]:
    """The whole data set as JSON text, in pieces (the history can be large)."""
    yield '{"exported_at": %s' % json.dumps(datetime.now(timezone.utc).isoformat())
    with Session(engine) as s:
        groups = []
        for g in s.exec(select(FriendGroup).order_by(FriendGroup.id)).all():
            contacts = s.exec(select(Contact).where(Contact.group_id == g.id).order_by(Contact.id)).all()
            groups.append({
                "id": g.id, "name": g.name, "created_at": _iso(g.created_at),
                "contacts": [{"id": c.id, "name": c.name, "phone": c.phone_e164, "created_at": _iso(c.created_at),
                              "consent_source": c.consent_source, "consent_at": _iso(c.consent_at), "consent_note": c.consent_note} for c in contacts],
            })
        yield ', "groups": ' + json.dumps(groups, ensure_ascii=False)
        yield ', "jobs": ['
        first = True
        last_id = 0
        while True:
            batch = s.exec(select(SendJob).where(SendJob.id > last_id).order_by(SendJob.id).limit(200)).all()
            if not batch:
                break
            for j in batch:
                atts = s.exec(select(SendAttempt).where(SendAttempt.job_id == j.id).order_by(SendAttempt.id)).all()
                item = {
                    "id": j.id, "group_id": j.group_id, "group_name": j.group_name, "message": j.message, "status": j.status.value,
                    "created_at": _iso(j.created_at), "scheduled_at": _iso(j.scheduled_at), "started_at": _iso(j.started_at),
                    "finished_at": _iso(j.finished_at), "api_key_id": j.api_key_id, "resend_of_job_id": j.resend_of_job_id,
                    "recipients": [{"id": a.id, "name": a.contact_name, "phone": a.phone_e164, "status": a.status.value, "error": a.error,
                                    "message_id": a.message_id, "sent_at": _iso(a.sent_at)} for a in atts],
                }
                yield ("" if first else ", ") + json.dumps(item, ensure_ascii=False)
                first = False
                last_id = j.id
        yield "]"
        opt = [{"phone": o.phone_e164, "created_at": _iso(o.created_at), "source": o.source, "note": o.note} for o in s.exec(select(OptOut)).all()]
        yield ', "opt_outs": ' + json.dumps(opt, ensure_ascii=False)
        # Keys without their secret or hash: the hash is a credential check value, not the owner's data.
        keys = [{"id": k.id, "name": k.name, "prefix": k.prefix, "scopes": k.scopes, "created_at": _iso(k.created_at),
                 "expires_at": _iso(k.expires_at), "revoked_at": _iso(k.revoked_at), "last_used_at": _iso(k.last_used_at)} for k in s.exec(select(ApiKey)).all()]
        yield ', "api_keys": ' + json.dumps(keys, ensure_ascii=False)
        yield ', "audit": ['
        first = True
        for a in s.exec(select(ApiAudit).order_by(ApiAudit.id)).all():
            yield ("" if first else ", ") + json.dumps({"ts": _iso(a.ts), "key": a.key_name, "method": a.method, "path": a.path,
                                                       "scope": a.scope, "status": a.status, "ip": a.ip})
            first = False
        yield "]}"


# ------------------------------------------------------------------ erase
def erase_phone(raw_phone: str) -> dict[str, int]:
    digits = normalize_phone(raw_phone)
    forms = [digits, "+" + digits]
    with Session(engine) as s:
        contacts = s.exec(select(Contact).where(Contact.phone_e164.in_(forms))).all()
        n_contacts = len(contacts)
        for c in contacts:
            s.delete(c)
        attempts = s.exec(select(SendAttempt).where(SendAttempt.phone_e164.in_(forms))).all()
        # Recipient rows that only know the person through the contact being deleted.
        ids = [c.id for c in contacts]
        extra = s.exec(select(SendAttempt).where(SendAttempt.contact_id.in_(ids))).all() if ids else []
        seen = set()
        for a in [*attempts, *extra]:
            if a.id in seen:
                continue
            seen.add(a.id)
            a.phone_e164 = None
            a.contact_name = ERASED
            s.add(a)
        n_audit = 0
        for row in s.exec(select(ApiAudit).where(ApiAudit.path.contains(digits[-8:]))).all():
            row.path = _LONG_DIGITS.sub("[erased]", row.path)
            s.add(row)
            n_audit += 1
        s.commit()
        out = {"contacts_deleted": n_contacts, "recipient_rows_erased": len(seen), "audit_rows_cleaned": n_audit}
    _compact()
    log.info("privacy: erased one person (%s)", out)
    return out


# ------------------------------------------------------------------ purge
def purge(days: int) -> dict[str, int]:
    """Delete finished jobs (with their recipients) and audit rows older than `days`."""
    if days <= 0:
        return {"jobs": 0, "recipients": 0, "audit": 0}
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    cutoff_s = cutoff.strftime("%Y-%m-%d %H:%M:%S.%f")
    with engine.begin() as conn:
        ids = "SELECT id FROM send_job WHERE status IN ('completed','failed','cancelled','missed') AND created_at < :c"
        # A resend points at the job it retries; a purged original must not leave a dangling link.
        conn.execute(text(f"UPDATE send_job SET resend_of_job_id = NULL WHERE resend_of_job_id IN ({ids})"), {"c": cutoff_s})
        rec = conn.execute(text(f"DELETE FROM send_attempt WHERE job_id IN ({ids})"), {"c": cutoff_s}).rowcount
        jobs = conn.execute(text("DELETE FROM send_job WHERE status IN ('completed','failed','cancelled','missed') AND created_at < :c"), {"c": cutoff_s}).rowcount
        aud = conn.execute(text("DELETE FROM api_audit WHERE ts < :c"), {"c": cutoff_s}).rowcount
    out = {"jobs": jobs, "recipients": rec, "audit": aud}
    if jobs or aud:
        _compact()
        log.info("privacy: retention purge (older than %d days): %s", days, out)
    return out
