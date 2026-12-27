"""Invitations: the front door for an employee who does not have a membership yet.

Before this module the only way to put a person in a business was `POST /employees`, which
requires the person to have *already registered* — its 404 literally said "invitations are not
supported yet". Onboarding a trader's staff meant phoning them and reading a number over the
phone.

Six rules, and why each exists:

**An invitation is a claim on a contact, not on a person.** It stores a normalised email or
phone, and acceptance only works for a signed-in user whose *verified* contact matches. That is
the difference between "invite Tunde" and "hand whoever opens this link a till": a forwarded SMS,
a recycled phone number, or a guessed token cannot create a membership, because none of them can
pass the match.

**Owner only.** `require_business_access(owner_only=True)`. A manager holding `employees:manage`
can hire someone who already has an account; they cannot decide who may join. The brief's "or an
authorized administrator" was deliberately not implemented: this deployment has no admin surface
(`/admin/*` returns 404), so an authorisation path nobody can operate is only extra blast radius.

**One live invitation per contact per business, enforced by the database.** Two partial unique
indexes on `status = 'pending'`, rather than a select-then-insert check, so two tabs cannot
create two seats that both accept.

**The token is single-use and stored hashed** (SHA-256, like the reset token) and is returned
exactly once, in the create response. Listing invitations afterwards shows status and contact but
never a live link.

**Accept is one transaction, and safe to retry.** The membership insert and the status flip commit
together. `(business_id, user_id)` is already unique on `business_memberships`, so a double-tap
returns the same membership with `already_member: true` instead of a second row.

**Delivery failure never invents or destroys an invitation.** SMS is attempted *after* the commit
and reported as `delivered` / `delivery_error`. This deployment has no email provider at all, and a
production box with no SMS gateway must still be able to invite staff — the owner reads the code
out, or the invitee finds the invitation in `GET /me/invitations`.
"""

import hashlib
import secrets
from datetime import timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import throttle
from app.core.codes import CODE_LENGTH, generate_code, normalize_code
from app.core.config import get_settings
from app.core.deps import BusinessContext
from app.core.sms import SmsDeliveryError, send_sms
from app.core.time import as_utc, utc_now
from app.modules.auth.models import User
from app.modules.auth.schemas import normalize_phone
from app.modules.businesses.models import (
    Branch,
    Business,
    BusinessMembership,
    Invitation,
    InvitationStatus,
    Role,
)
from app.modules.businesses.staff import _resolve_branch
from app.modules.trade.common import write_audit

INVITATION_TTL = timedelta(days=7)
PENDING_INVITATION_LIMIT = 50


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# No 0/O or 1/I/L: the code is read aloud and typed by hand.
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_LENGTH = 12  # about 59 bits


def generate_code() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    return "-".join(raw[i : i + 4] for i in range(0, CODE_LENGTH, 4))


def normalize_code(code: str) -> str:
    return "".join(c for c in code.upper() if c.isalnum())


def mask_contact(channel: str, contact: str) -> str:
    """`tunde@shop.co` -> `tu…@shop.co`; `+2348031234567` -> `+2348031…4567`.

    The pre-auth landing page has to be able to say "this was sent to you" without printing a
    whole address to whoever holds the link.
    """
    if channel == "email":
        local, _, domain = contact.partition("@")
        head = local[:2] if len(local) > 4 else local[:1]
        return f"{head}…@{domain}" if domain else f"{head}…"
    if len(contact) <= 6:
        return contact[:2] + "…"
    return f"{contact[:7]}…{contact[-4:]}"


async def _pending_for_contact(
    db: AsyncSession, business_id: str, channel: str, contact: str
) -> Invitation | None:
    column = Invitation.invitee_email if channel == "email" else Invitation.invitee_phone
    return await db.scalar(
        select(Invitation).where(
            Invitation.business_id == business_id,
            column == contact,
            Invitation.status == InvitationStatus.PENDING.value,
        )
    )


async def _user_by_contact(db: AsyncSession, channel: str, contact: str) -> User | None:
    if channel == "email":
        return await db.scalar(select(User).where(func.lower(User.email) == contact))
    return await db.scalar(select(User).where(User.phone == contact))


async def create_invitation(
    db: AsyncSession, ctx: BusinessContext, actor: User, payload: Any
) -> tuple[Invitation, str, str | None, bool, str | None]:
    """Returns (invitation, raw_token, role_name, delivered, delivery_error)."""
    business = ctx.business

    role = await db.scalar(
        select(Role).where(Role.id == payload.role_id, Role.business_id == business.id)
    )
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found.")

    branch = None
    if payload.branch_id:
        branch = await _resolve_branch(db, business.id, payload.branch_id)

    if payload.by_code:
        channel, contact = "code", ""
    elif payload.email:
        channel, contact = "email", payload.email.strip().lower()
    else:
        try:
            contact = normalize_phone(payload.phone, business.country_code or "NG")
        except ValueError as exc:
            # normalize_phone already phrases its complaints for a human typing into a form.
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
        channel = "phone"

    existing_user = (
        None if channel == "code" else await _user_by_contact(db, channel, contact)
    )
    if existing_user is not None:
        member = await db.scalar(
            select(BusinessMembership).where(
                BusinessMembership.business_id == business.id,
                BusinessMembership.user_id == existing_user.id,
                BusinessMembership.is_active.is_(True),
            )
        )
        if member is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"{existing_user.full_name} already works in this business.",
            )

    duplicate = (
        None if channel == "code" else await _pending_for_contact(db, business.id, channel, contact)
    )
    if duplicate is not None:
        remaining = max(0, int((as_utc(duplicate.expires_at) - utc_now()).total_seconds() // 3600))
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "That contact was already invited and has not answered yet "
                f"(expires in about {remaining} hour(s)). Revoke that invitation to send a new one."
            ),
        )

    # A row at offset LIMIT-1 means LIMIT are already outstanding — cheaper than COUNT(*) on a
    # business that has been inviting for a year. (This was `offset(LIMIT)` first, which let
    # LIMIT+1 through; tests/test_invitations.py::test_a_business_cannot_hoard_pending_invitations
    # is the test that caught it.)
    over_cap = await db.scalar(
        select(Invitation.id)
        .where(Invitation.business_id == business.id,
               Invitation.status == InvitationStatus.PENDING.value)
        .limit(1)
        .offset(max(PENDING_INVITATION_LIMIT, 1) - 1)
    )
    if over_cap is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"This business already has {PENDING_INVITATION_LIMIT} unanswered invitations. "
                "Revoke the ones nobody is using before sending more."
            ),
        )

    token = generate_code() if channel == "code" else secrets.token_urlsafe(32)
    invitation = Invitation(
        business_id=business.id,
        inviter_id=actor.id,
        role_id=role.id,
        branch_id=branch.id if branch else None,
        channel=channel,
        invitee_email=contact if channel == "email" else None,
        invitee_phone=contact if channel == "phone" else None,
        permissions=sorted(role.permissions or []),
        message=(payload.message or "").strip() or None,
        status=InvitationStatus.PENDING.value,
        token_hash=hash_token(normalize_code(token) if channel == "code" else token),
        expires_at=utc_now() + INVITATION_TTL,
    )
    db.add(invitation)
    try:
        await db.flush()
        await write_audit(
            db,
            business_id=business.id,
            entity_type="invitation",
            entity_id=invitation.id,
            action="invitation.create",
            actor=actor,
            detail={
                "channel": channel,
                # Masked in the trail too: audit_events is readable by anyone with
                # employees:read, and a stranger's full phone number is not theirs to see.
                "contact": mask_contact(channel, contact) if contact else "",
                "role_id": role.id,
                "role_name": role.name,
                "branch_id": branch.id if branch else None,
                "expires_at": invitation.expires_at.isoformat(),
            },
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That person was invited a moment ago by another request.",
        ) from exc
    await db.refresh(invitation)

    delivered, delivery_error = await _attempt_delivery(business, actor, invitation, role, contact, token)
    return invitation, token, role.name, delivered, delivery_error


async def _attempt_delivery(
    business: Business,
    actor: User,
    invitation: Invitation,
    role: Role,
    contact: str,
    token: str,
) -> tuple[bool, str | None]:
    if invitation.channel == "code":
        return False, None
    if invitation.channel != "phone":
        return False, (
            "no email provider is configured on this deployment; share the invite link instead"
        )
    settings = get_settings()
    if not (settings.SMS_PROVIDER_URL or (
        settings.SMS_PROVIDER == "termii" and settings.SMS_PROVIDER_API_KEY
    )):
        # `send_sms` does not raise here: outside production it logs the message and returns
        # successfully. Trusting its silence would put `delivered: true` on a response for a
        # text that went nowhere, which is the exact failure this feature must not have.
        return False, "no SMS provider is configured; share the invite code with them instead"
    message = (
        f"{actor.full_name} invited you to join {business.name} on TradeFair as {role.name}. "
        f"Open the app to accept. Invite code: {token}"
    )
    try:
        await send_sms(contact, message[:480])
    except SmsDeliveryError as exc:
        return False, str(exc)
    except Exception as exc:  # noqa: BLE001 - a broken gateway must not break the invite
        return False, f"delivery failed: {type(exc).__name__}"
    return True, None


async def list_invitations(db: AsyncSession, business_id: str, status_filter: str | None = None):
    clauses = [Invitation.business_id == business_id]
    if status_filter:
        clauses.append(Invitation.status == status_filter)
    rows = (
        await db.execute(
            select(Invitation, Role.name, Branch.name)
            .outerjoin(Role, Role.id == Invitation.role_id)
            .outerjoin(Branch, Branch.id == Invitation.branch_id)
            .where(*clauses)
            .order_by(Invitation.created_at.desc())
        )
    ).all()
    return [(row[0], row[1], row[2]) for row in rows]


async def get_business_invitation(
    db: AsyncSession, business_id: str, invitation_id: str
) -> tuple[Invitation, str | None, str | None]:
    row = (
        await db.execute(
            select(Invitation, Role.name, Branch.name)
            .outerjoin(Role, Role.id == Invitation.role_id)
            .outerjoin(Branch, Branch.id == Invitation.branch_id)
            .where(Invitation.id == invitation_id, Invitation.business_id == business_id)
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found."
        )
    return row[0], row[1], row[2]


async def revoke_invitation(
    db: AsyncSession, ctx: BusinessContext, actor: User, invitation: Invitation
) -> Invitation:
    if invitation.status != InvitationStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"That invitation is already {invitation.status}.",
        )
    invitation.status = InvitationStatus.REVOKED.value
    invitation.revoked_at = utc_now()
    invitation.updated_at = utc_now()
    await write_audit(
        db,
        business_id=ctx.business.id,
        entity_type="invitation",
        entity_id=invitation.id,
        action="invitation.revoke",
        actor=actor,
        detail={"channel": invitation.channel, "role_id": invitation.role_id},
    )
    await db.commit()
    await db.refresh(invitation)
    return invitation


# --------------------------------------------------------------- invitee side ----


def matches_user(invitation: Invitation, user: User) -> bool:
    """The contact on the invitation must be a *verified* contact on this account."""
    if invitation.channel == "email":
        return bool(
            user.is_email_verified
            and user.email
            and invitation.invitee_email
            and user.email.strip().lower() == invitation.invitee_email
        )
    return bool(
        user.is_phone_verified
        and user.phone
        and invitation.invitee_phone
        and user.phone == invitation.invitee_phone
    )


def _addressed_to(invitation: Invitation, user: User) -> bool:
    """The invitation names this account's contact value (verified or
    not). The split between this and `matches_user` is the disclosure
    boundary: the addressee may be told what to verify (403); everyone
    else must see the same 404 as a nonexistent invitation."""
    if invitation.channel == "email":
        return bool(
            user.email
            and invitation.invitee_email
            and user.email.strip().lower() == invitation.invitee_email
        )
    return bool(user.phone and invitation.invitee_phone and user.phone == invitation.invitee_phone)


async def list_for_user(db: AsyncSession, user: User):
    """Pending, unexpired invitations addressed to this account's verified contacts."""
    contact_clauses = []
    if user.is_email_verified and user.email:
        contact_clauses.append(Invitation.invitee_email == user.email.strip().lower())
    if user.is_phone_verified and user.phone:
        contact_clauses.append(Invitation.invitee_phone == user.phone)
    if not contact_clauses:
        return []

    rows = (
        await db.execute(
            select(Invitation, Role.name, Business, User.full_name, Branch.name)
            .outerjoin(Role, Role.id == Invitation.role_id)
            .outerjoin(Branch, Branch.id == Invitation.branch_id)
            .join(Business, Business.id == Invitation.business_id)
            .join(User, User.id == Invitation.inviter_id)
            .where(
                Invitation.status == InvitationStatus.PENDING.value,
                Invitation.expires_at > utc_now(),
                or_(*contact_clauses),
            )
            .order_by(Invitation.created_at.desc())
        )
    ).all()
    return rows


async def resolve_token(db: AsyncSession, token: str):
    row = (
        await db.execute(
            select(Invitation, Role.name, Business, User.full_name, Branch.name)
            .outerjoin(Role, Role.id == Invitation.role_id)
            .outerjoin(Branch, Branch.id == Invitation.branch_id)
            .join(Business, Business.id == Invitation.business_id)
            .join(User, User.id == Invitation.inviter_id)
            .where(
                Invitation.token_hash == hash_token(token.strip()),
                # Codes are only ever submitted in a POST body by a signed-in user.
                Invitation.channel != "code",
            )
        )
    ).first()
    return row


async def accept_invitation(db: AsyncSession, user: User, invitation_id: str) -> dict[str, Any]:
    invitation = await db.scalar(select(Invitation).where(Invitation.id == invitation_id))
    if invitation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found."
        )

    business = await db.scalar(
        select(Business).where(
            Business.id == invitation.business_id, Business.is_active.is_(True)
        )
    )
    if business is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="That business is no longer active."
        )

    if not matches_user(invitation, user):
        if not _addressed_to(invitation, user):
            # Not the addressee at all: indistinguishable from a nonexistent
            # invitation. (An invitation id is not a secret — it rides in
            # links — so existence must never turn on presenting one.)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found."
            )
        # 403, not 404: the invitee legitimately holds this id — it came from their own list or
        # their own link. What they lack is the verified contact, and telling them to verify it
        # is the only useful answer.
        needs_verification = (
            not user.is_email_verified
            if invitation.channel == "email"
            else not user.is_phone_verified
        )
        if invitation.channel == "email":
            # Named rather than generic, because the usual advice ("verify your email in
            # settings") cannot be followed: nothing in this app sets is_email_verified except a
            # Google/Apple sign-in that reports the address as verified
            # (auth/service.py:977-978). A password-registered account has no email verification
            # route at all, so a generic prompt would be a dead end.
            detail = (
                "This invitation was sent to an email address, and your account has no verified "
                "email. Email invitations can only be accepted by an account whose address was "
                "verified through Google or Apple sign-in; ask the owner for an invitation "
                "code, or to invite your phone number instead."
            )
        else:
            detail = (
                "Verify your phone number first — this invitation was sent to a specific number."
                if needs_verification
                else "This invitation was sent to a different phone number than the one "
                "verified on your account."
            )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)

    membership = await db.scalar(
        select(BusinessMembership).where(
            BusinessMembership.business_id == business.id,
            BusinessMembership.user_id == user.id,
        )
    )
    role = await db.scalar(select(Role).where(Role.id == invitation.role_id))

    def _result(m: BusinessMembership, *, already: bool, note: str | None) -> dict:
        return {
            "business_id": business.id,
            "business_name": business.name,
            "membership_id": m.id,
            "role_name": role.name if role else None,
            "permissions": sorted((role.permissions if role else invitation.permissions) or []),
            "branch_id": m.branch_id,
            "already_member": already,
            "note": note,
        }

    if invitation.status == InvitationStatus.ACCEPTED.value:
        # Retry, or a second person holding the same link. The seat already exists: say so with
        # the membership it points at rather than a 409 that looks like a lost invitation.
        if membership is not None and membership.is_active:
            return _result(membership, already=True, note="You are already a member of this business.")
        # A fired employee holding their old token lands here. The refusal itself is not what this
        # branch is for — the status check below already rejects a non-pending invitation, and
        # `users.phone` / `users.email` are unique, so no second person can ever satisfy
        # matches_user for a contact someone else has already used. What this branch fixes is the
        # sentence: without it the ex-employee is told the invite was "accepted by someone else",
        # which is not true and sends them to the wrong person.
        if invitation.accepted_user_id == user.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "That invitation was already used, and your access to this business has since "
                    "been removed. Ask the owner to add you again."
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That invitation has already been accepted by someone else.",
        )

    if membership is not None and membership.is_active:
        # The owner hired them directly after inviting them. Honour the invitation instead of
        # failing: the membership exists, and a 409 would read as "your invite was lost".
        invitation.status = InvitationStatus.ACCEPTED.value
        invitation.accepted_user_id = user.id
        invitation.accepted_at = utc_now()
        invitation.updated_at = utc_now()
        await write_audit(
            db,
            business_id=business.id,
            entity_type="invitation",
            entity_id=invitation.id,
            action="invitation.accept",
            actor=user,
            detail={"role_id": invitation.role_id, "already_member": True},
        )
        await db.commit()
        return _result(membership, already=True, note="You were already a member of this business.")

    if membership is not None and not membership.is_active:
        # A deactivated ex-employee is rehired by accepting: keep the original row so the
        # invoices they rang up still resolve to them, exactly as add_employee does.
        membership.is_active = True
        membership.role_id = invitation.role_id
        membership.branch_id = invitation.branch_id or membership.branch_id
        membership.updated_at = utc_now()
        reinstated = True
    else:
        membership = BusinessMembership(
            business_id=business.id,
            user_id=user.id,
            role_id=invitation.role_id,
            branch_id=invitation.branch_id,
            is_owner=False,
            is_active=True,
        )
        db.add(membership)
        reinstated = False

    if invitation.status != InvitationStatus.PENDING.value:
        # Rollback like the checks below it: the reinstate branch immediately above has already
        # set membership.is_active = True in this session, and a raise alone leaves that edit
        # unflushed rather than discarded. The message is built first — rollback expires the
        # instance, and reading `invitation.status` afterwards triggers IO outside a greenlet.
        was = invitation.status
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"That invitation is {was}, not pending.",
        )
    if as_utc(invitation.expires_at) <= utc_now():
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That invitation has expired. Ask the owner to send a new one.",
        )
    if invitation.role_id is None or role is None:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "The role this invitation offered no longer exists. "
                "Ask the owner to invite you again."
            ),
        )

    # One transaction: the membership and the invitation's fate land together or not at all.
    invitation.status = InvitationStatus.ACCEPTED.value
    invitation.accepted_user_id = user.id
    invitation.accepted_at = utc_now()
    invitation.updated_at = utc_now()

    if not business.has_employees:
        business.has_employees = True
    if user.phone and business.employees_have_phones is not True:
        business.employees_have_phones = True

    try:
        await db.flush()
        await write_audit(
            db,
            business_id=business.id,
            entity_type="invitation",
            entity_id=invitation.id,
            action="invitation.accept",
            actor=user,
            detail={
                "user_id": user.id,
                "name": user.full_name,
                "role_id": role.id,
                "role_name": role.name,
                "permissions": sorted(role.permissions or []),
                "reinstated": reinstated,
            },
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raced = await db.scalar(
            select(BusinessMembership).where(
                BusinessMembership.business_id == business.id,
                BusinessMembership.user_id == user.id,
            )
        )
        if raced is not None:
            return _result(raced, already=True, note="You already joined this business.")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Could not complete the invitation. Try again.",
        ) from exc

    await db.refresh(membership)
    return _result(membership, already=False, note=None)


async def decline_invitation(db: AsyncSession, user: User, invitation_id: str) -> Invitation:
    invitation = await db.scalar(select(Invitation).where(Invitation.id == invitation_id))
    if invitation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found."
        )
    if not matches_user(invitation, user):
        if not _addressed_to(invitation, user):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found."
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This invitation was not sent to your verified contact.",
        )
    if invitation.status != InvitationStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"That invitation is already {invitation.status}.",
        )
    invitation.status = InvitationStatus.DECLINED.value
    invitation.declined_at = utc_now()
    invitation.updated_at = utc_now()
    await db.commit()
    await db.refresh(invitation)
    return invitation


# ------------------------------------------------------------ invitation code ----

CODE_MAX_FAILURES = 5
CODE_WINDOW_SECONDS = 900


async def _redeemable(
    db: AsyncSession, user: User, code: str, ip: str | None, *, allow_self_replay: bool = False
):
    """Look up a usable code, charging every miss to the account and the address."""
    keys = [(f"code-user:{user.id}", CODE_MAX_FAILURES)]
    if ip:
        # Wider: many people share one carrier-grade NAT address.
        keys.append((f"code-ip:{ip}", CODE_MAX_FAILURES * 4))
    for key, _ in keys:
        wait = await throttle.retry_after(db, key)
        if wait:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many incorrect codes. Please try again later.",
                headers={"Retry-After": str(wait)},
            )

    normalized = normalize_code(code)
    row = None
    if len(normalized) == CODE_LENGTH:
        row = (
            await db.execute(
                select(Invitation, Role, Business, User.full_name, Branch.name)
                .outerjoin(Role, Role.id == Invitation.role_id)
                .outerjoin(Branch, Branch.id == Invitation.branch_id)
                .join(Business, Business.id == Invitation.business_id)
                .join(User, User.id == Invitation.inviter_id)
                .where(
                    Invitation.token_hash == hash_token(normalized),
                    Invitation.channel == "code",
                )
            )
        ).first()

    error = None
    if row is None or not row[2].is_active:
        error = "That invitation code is not valid."
    elif row[0].status == InvitationStatus.REVOKED.value:
        error = "That invitation code was revoked. Ask the owner for a new one."
    elif (
        allow_self_replay
        and row[0].status == InvitationStatus.ACCEPTED.value
        and row[0].accepted_user_id == user.id
    ):
        # The same person submitting the code they already used. That is a client retry, not a
        # guess: answering 400 here both reads like a failed join and charges the attempt to the
        # guessing throttle, so five retries of a request that worked lock the user out of their
        # own invitation for 15 minutes. accept_invitation returns the membership instead, and the
        # two routes grant the same seat, so they have to agree.
        return row
    elif row[0].status != InvitationStatus.PENDING.value:
        error = "That invitation code has already been used."
    elif as_utc(row[0].expires_at) <= utc_now():
        error = "That invitation code has expired. Ask the owner for a new one."
    elif row[1] is None:
        error = "The role for this code no longer exists. Ask the owner for a new one."
    if error:
        for key, limit in keys:
            await throttle.record_failure(
                db, key, limit=limit, window=CODE_WINDOW_SECONDS, block=CODE_WINDOW_SECONDS
            )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=error)
    return row


async def preview_code(db: AsyncSession, user: User, code: str, ip: str | None):
    return await _redeemable(db, user, code, ip)


async def _claim(db: AsyncSession, invitation_id: str, **values: Any) -> None:
    """Move a pending invitation on, exactly once even under concurrent requests."""
    result = await db.execute(
        update(Invitation)
        .where(
            Invitation.id == invitation_id,
            Invitation.status == InvitationStatus.PENDING.value,
            Invitation.expires_at > utc_now(),
        )
        .values(updated_at=utc_now(), **values)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="That invitation code has already been used.",
        )


async def accept_code(db: AsyncSession, user: User, code: str, ip: str | None) -> dict[str, Any]:
    normalized = normalize_code(code)
    if len(normalized) == CODE_LENGTH:
        accepted = (
            await db.execute(
                select(Invitation, Business)
                .join(Business, Business.id == Invitation.business_id)
                .where(
                    Invitation.token_hash == hash_token(normalized),
                    Invitation.channel == "code",
                    Invitation.status == InvitationStatus.ACCEPTED.value,
                    Invitation.accepted_user_id == user.id,
                )
            )
        ).first()
        if accepted is not None:
            invitation, business = accepted
            if not business.is_active:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="That business is no longer active.",
                )
            membership = await db.scalar(
                select(BusinessMembership).where(
                    BusinessMembership.business_id == business.id,
                    BusinessMembership.user_id == user.id,
                )
            )
            if membership is None or not membership.is_active:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Your access to this business has been removed. Ask the owner for a new invitation.",
                )
            current_role = (
                await db.scalar(select(Role).where(Role.id == membership.role_id))
                if membership.role_id
                else None
            )
            return {
                "business_id": business.id,
                "business_name": business.name,
                "membership_id": membership.id,
                "role_name": current_role.name if current_role else None,
                "permissions": sorted((current_role.permissions if current_role else []) or []),
                "branch_id": membership.branch_id,
                "already_member": True,
                "note": "You already joined this business.",
            }

    invitation, role, business, _inviter, _branch = await _redeemable(db, user, code, ip)
    membership = await db.scalar(
        select(BusinessMembership).where(
            BusinessMembership.business_id == business.id,
            BusinessMembership.user_id == user.id,
        )
    )
    if membership is not None and membership.is_active:
        # Describe the seat the person actually holds, not the one the code offered: an owner may
        # have changed their role since, and reporting the invitation's role here would be a lie.
        held = await db.scalar(select(Role).where(Role.id == membership.role_id))
        return {
            "business_id": business.id,
            "business_name": business.name,
            "membership_id": membership.id,
            "role_name": held.name if held else None,
            "permissions": sorted((held.permissions if held else role.permissions) or []),
            "branch_id": membership.branch_id,
            "already_member": True,
            "note": "You are already a member of this business.",
        }
    if invitation.status == InvitationStatus.ACCEPTED.value:
        # Replaying a code you used, into a seat that has since been closed: the owner removed it,
        # so the old code must not put it back. Same answer accept_invitation gives.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "That invitation code was already used, and your access to this business has since "
                "been removed. Ask the owner to add you again."
            ),
        )

    await _claim(
        db,
        invitation.id,
        status=InvitationStatus.ACCEPTED.value,
        accepted_user_id=user.id,
        accepted_at=utc_now(),
    )
    reinstated = membership is not None
    if membership is None:
        membership = BusinessMembership(business_id=business.id, user_id=user.id, is_owner=False)
        db.add(membership)
    membership.role_id = role.id
    membership.branch_id = invitation.branch_id or membership.branch_id
    membership.is_active = True
    business.has_employees = True
    if user.phone:
        business.employees_have_phones = True

    try:
        await db.flush()
        await write_audit(
            db,
            business_id=business.id,
            entity_type="invitation",
            entity_id=invitation.id,
            action="invitation.accept",
            actor=user,
            detail={"user_id": user.id, "role_id": role.id, "reinstated": reinstated},
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Could not complete the invitation. Try again.",
        ) from exc

    return {
        "business_id": business.id,
        "business_name": business.name,
        "membership_id": membership.id,
        "role_name": role.name,
        "permissions": sorted(role.permissions or []),
        "branch_id": membership.branch_id,
        "already_member": False,
        "note": None,
    }


async def decline_code(db: AsyncSession, user: User, code: str, ip: str | None) -> None:
    invitation = (await _redeemable(db, user, code, ip))[0]
    await _claim(
        db, invitation.id, status=InvitationStatus.DECLINED.value, declined_at=utc_now()
    )
    await db.commit()
