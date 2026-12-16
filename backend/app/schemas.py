"""Request and response schemas. Kept separate from SQLModel table classes
so the wire shapes can evolve independently of the ORM.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.timeutil import UtcDatetime


class FriendGroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class FriendGroupUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


ConsentSource = Literal[
    "signup_form", "in_person", "phone_call", "existing_customer", "whatsapp_inquiry", "imported_with_consent", "other"
]


class ContactCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    phone: str = Field(min_length=1, max_length=40)
    # Optional: where the person agreed to be messaged, and when (default: now).
    consent_source: ConsentSource | None = None
    consent_at: UtcDatetime | None = None
    consent_note: str = Field(default="", max_length=200)


class ContactRead(BaseModel):
    id: int
    group_id: int
    name: str
    phone_e164: str
    created_at: UtcDatetime
    consent_source: str = ""
    consent_at: UtcDatetime | None = None
    consent_note: str = ""


class ContactSearchHit(ContactRead):
    """A contact found by search, with the group it is in."""

    group_name: str


class FriendGroupRead(BaseModel):
    id: int
    name: str
    created_at: UtcDatetime
    contact_count: int
    consent_missing: int = 0  # contacts with no consent record


class FriendGroupDetail(BaseModel):
    id: int
    name: str
    created_at: UtcDatetime
    contacts: list[ContactRead]


class ApiError(BaseModel):
    error: str
    detail: str | None = None
    max: int | None = None


class BulkContactsRequest(BaseModel):
    contacts: list[ContactCreate] = Field(min_length=1, max_length=20)


class BulkRejectedReason(BaseModel):
    index: int
    reason: str


class BulkContactsResponse(BaseModel):
    inserted: list[ContactRead]
    skipped: list[ContactRead]


class ContactUpdate(BaseModel):
    """Change a contact. Send only the fields you want to change."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    phone: str | None = Field(default=None, min_length=1, max_length=40)
    consent_source: ConsentSource | None = None
    consent_at: UtcDatetime | None = None
    consent_note: str | None = Field(default=None, max_length=200)


class ContactSyncRequest(BaseModel):
    """Make a group's contacts match this list.

    People are matched by phone number after normalising, so `+91 98765 43210`
    and `919876543210` are the same person. New numbers are added and a changed
    name is updated. With `remove_missing`, anyone not listed is removed.
    Sending the same list twice changes nothing the second time.
    With `dry_run`, nothing is written and the response says what would change.
    """

    contacts: list[ContactCreate] = Field(max_length=1000)
    remove_missing: bool = False
    dry_run: bool = False


class ContactSyncResponse(BaseModel):
    created: int
    updated: int
    unchanged: int
    removed: int
    dry_run: bool
    contacts: list[ContactRead]
