"""Payloads for the invitation flow.

Three views of one row, because three different people read it:

* the **owner** who sent it (needs the contact, the role, the status, and how long it lives);
* the **invitee** deciding whether to join (needs the business's name, logo and who invited
  them, and nothing else about that business — not its currency, not its staff list);
* the **pre-auth landing page** reached from an SMS link, which is the same shape as the
  invitee's view but resolved by token instead of by id.

`token` appears on exactly one response: the create call. After that the server holds only its
SHA-256, so a later read of the same invitation cannot leak the live invite link to someone who
merely has permission to list invitations.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.businesses.models import InvitationStatus


class InvitationCreate(BaseModel):
    """Invite one person into one role: by email, by phone, or with `by_code` set,
    by a code the owner shares directly.

    `branch_id` is accepted because the business model already pins a membership to a branch,
    and an invitation that ignored it would quietly enrol every invited employee as
    business-wide — undoing the confinement that the rest of the API enforces.
    """

    role_id: str = Field(..., min_length=8, max_length=36)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, min_length=7, max_length=20)
    branch_id: str | None = Field(default=None, max_length=36)
    # `is_owner` and `permissions` are the two things an invite payload must never be able to
    # say: ownership is set only by create_business(), and the permissions come from the role row
    # rather than from the request. Unknown keys are refused, not dropped.
    model_config = ConfigDict(extra="forbid")

    message: str | None = Field(default=None, max_length=200)
    by_code: bool = False

    @model_validator(mode="after")
    def _one_channel(self) -> "InvitationCreate":
        has_email = bool((self.email or "").strip())
        has_phone = bool((self.phone or "").strip())
        if has_email + has_phone + self.by_code != 1:
            raise ValueError("Choose exactly one of email, phone or an invitation code.")
        return self


class InvitationOut(BaseModel):
    """The owner's view of an invitation."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    business_id: str
    channel: Literal["email", "phone", "code"]
    contact: str
    role_id: str | None
    role_name: str | None
    permissions: list[str]
    branch_id: str | None
    branch_name: str | None
    status: InvitationStatus
    message: str | None
    expires_at: datetime
    is_expired: bool
    created_at: datetime
    accepted_at: datetime | None
    declined_at: datetime | None
    revoked_at: datetime | None


class InvitationCreated(InvitationOut):
    token: str
    invite_url: str | None
    delivered: bool
    delivery_error: str | None = None


class InviteeBusinessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    logo_url: str | None = None
    city: str | None = None
    country_code: str


class InviteeInvitationOut(BaseModel):
    """What the person being invited is asked to agree to."""

    id: str
    business: InviteeBusinessOut
    inviter_name: str
    role_name: str | None
    permissions: list[str]
    branch_name: str | None
    message: str | None
    channel: Literal["email", "phone"]
    expires_at: datetime
    status: InvitationStatus


class InvitationAcceptResult(BaseModel):
    business_id: str
    business_name: str
    membership_id: str
    role_name: str | None
    permissions: list[str]
    branch_id: str | None
    already_member: bool = False
    note: str | None = None


class PublicInvitationOut(BaseModel):
    """Resolved from an invite token, before anyone has signed in."""

    business: InviteeBusinessOut
    inviter_name: str
    role_name: str | None
    permissions: list[str]
    branch_name: str | None
    message: str | None
    expires_at: datetime
    status: InvitationStatus
    # Which contact the invitee must have verified on their account to accept. Masked: the
    # pre-auth page has to say "this was sent to you", not print a stranger's full address.
    contact_hint: str


class InvitationCodeSubmit(BaseModel):
    # No length constraints here: a 422 would echo the input back.
    code: str
    model_config = ConfigDict(extra="forbid")


class InvitationCodePreview(BaseModel):
    business: InviteeBusinessOut
    inviter_name: str
    role_name: str
    permissions: list[str]
    branch_name: str | None
    message: str | None
    expires_at: datetime
