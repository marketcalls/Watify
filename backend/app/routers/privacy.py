"""Website-only privacy tools: export all data, erase one person.

No scope is declared on purpose: a route without one is for the signed-in
website session only, never for an API key."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import privacy
from app.jid import InvalidPhoneError
from app.settings import settings

router = APIRouter(prefix="/api", tags=["privacy"])


class EraseRequest(BaseModel):
    phone: str = Field(min_length=3, max_length=40)
    confirm: bool = Field(default=False, description="Must be true: erasing cannot be undone.")


@router.get("/privacy/info")
def privacy_info() -> dict:
    """What the privacy page shows: how long history is kept and whether the WhatsApp session is encrypted."""
    return {"retention_days": settings.retention_days, "session_encrypted": bool(settings.session_encryption_key)}


@router.get("/export")
def export_all() -> StreamingResponse:
    """Everything Watify stores, as one JSON file: groups and contacts, every job with its
    recipients, the do-not-message list, key names and scopes (never secrets), the audit trail."""
    return StreamingResponse(
        privacy.export_chunks(),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="watify-export.json"'},
    )


@router.post("/privacy/erase")
def erase(body: EraseRequest) -> dict[str, int]:
    """Remove one person's number and name from contacts, from every job's recipient history and
    from the audit trail. Job counts stay correct. The do-not-message entry (if any) is kept, so
    they are still never messaged."""
    if not body.confirm:
        raise HTTPException(status_code=422, detail={"error": "confirm_required", "detail": "send confirm: true; erasing cannot be undone"})
    try:
        return privacy.erase_phone(body.phone)
    except InvalidPhoneError as e:
        raise HTTPException(status_code=422, detail=str(e))
