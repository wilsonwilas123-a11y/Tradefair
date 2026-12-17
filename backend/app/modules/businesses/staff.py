"""Employees and roles: the HTTP surface the permission system always assumed existed.

This lives in the businesses module rather than trade because `Role`, `BusinessMembership`
and their rows are that module's tables; it writes `audit_events` through
`app.modules.trade.common.write_audit`, which is the shared trail every module appends to.

Before this module a role could only come into existence two ways: `create_business()`
minting the two built-ins (Owner, Cashier), or a test writing rows straight through the
session factory. That is why `tests/trade_support.add_member()` had to *overwrite* the
permissions of the built-in Cashier role to stage a low-privilege clerk — `roles` is unique
on `(business_id, name)`, so "add a cashier who can't see the books" and "mutate the product
definition of Cashier" were the same statement. Reading a green test as proof that
permissions work was therefore wrong: the test was asserting against a role it had edited
itself. This module is the front door, and the tests that belong to it go through HTTP.

Four rules, and the reason each exists:

**Grant only what you hold.** A member with `roles:manage` could otherwise add
`financials:read` to their own role and read the P&L they were hired to be kept from, then
hand that role to a friend. `_assert_no_escalation` compares the wanted permission set with
the actor's own. Owners are exempt because there is no authority above them in a business;
treating them as "held permissions" would make the owner's access depend on a row that this
same API can edit.

**System roles are immutable.** `is_system` marks Owner and Cashier: the shape the product
guarantees on every new business. Renaming or re-permissioning them would silently change
what existing memberships mean, and would let a manager demote every cashier at once.
They can be listed and assigned, never edited or deleted.

**Ownership is a column on the membership, never a role.** `is_owner` lives on
`business_memberships`, and no function here writes it. So editing a role can never mint an
owner, and an owner cannot be demoted, deactivated, or removed through this API — the
refusal names the reason instead of pretending the route can do it.

**People are not deleted, only deactivated.** `sales`, `expenses` and `supplier_bills` record
the person in `created_by`, `stock_movements`, `sale_payments` and `bill_payments` in
`actor_id`, and `audit_events` additionally snapshots `actor_label`, because a name that
disappears with the account is not an audit trail. Deleting the membership would leave those
columns pointing at nobody, so `deactivate` flips `is_active` and the paperwork keeps its
author. Those columns were not in the API responses until this stage — "who sold this?" had no
answer over HTTP at all, which is what makes them worth exposing here rather than a name that
could go stale.
"""

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import BusinessContext
from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.auth.schemas import normalize_phone
from app.modules.businesses.models import (
    ALL_PERMISSIONS,
    Branch,
    BusinessMembership,
    Role,
)
from app.modules.trade.common import write_audit


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    trimmed = value.strip()
    return trimmed or None


def _grants(ctx: BusinessContext) -> set[str]:
    """The permissions this actor may hand to somebody else.

    An owner bypasses `require_business_access`' permission check, so their grant set has to
    be the whole registry here too — otherwise the owner could not create the very role that
    matches the access they already have.
    """
    if ctx.membership.is_owner:
        return set(ALL_PERMISSIONS)
    return set(ctx.permissions)


def _validate_permissions(permissions: list[str]) -> list[str]:
    """Reject unknown keys rather than store a permission that will never be checked.

    A typo here is a role that looks powerful in the app and does nothing at the gate — or
    the reverse — and nobody finds out until a trader cannot do the thing they paid for.
    """
    unknown = sorted({p for p in permissions if p not in ALL_PERMISSIONS})
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unknown permission(s): {', '.join(unknown)}. "
                f"Allowed: {', '.join(sorted(ALL_PERMISSIONS))}."
            ),
        )
    return sorted(set(permissions))


def _assert_no_escalation(grants: set[str], wanted: list[str]) -> None:
    """The subset rule: a manager may delegate only what they already hold."""
    extra = sorted(set(wanted) - grants)
    if extra:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "You cannot grant permissions you do not have: "
                + ", ".join(extra)
                + ". Ask the business owner."
            ),
        )


async def _resolve_branch(
    db: AsyncSession, business_id: str, branch_id: str | None
) -> Branch | None:
    if branch_id is None:
        return None
    branch = await db.scalar(
        select(Branch).where(Branch.id == branch_id, Branch.business_id == business_id)
    )
    if branch is None:
        # 404, not 403: another business's branch id must not be confirmable.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found.")
    return branch


# ----------------------------------------------------------- employees ----


async def _employee_view(
    db: AsyncSession,
    membership: BusinessMembership,
    *,
    user: User | None = None,
    role: Role | None = None,
    branch_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    if user is None:
        user = await db.scalar(select(User).where(User.id == membership.user_id))
    if role is None:
        role = await db.scalar(select(Role).where(Role.id == membership.role_id))
    branch_name = None
    if membership.branch_id:
        if branch_names is None:
            branch_name = await db.scalar(
                select(Branch.name).where(
                    Branch.id == membership.branch_id,
                    Branch.business_id == membership.business_id,
                )
            )
        else:
            branch_name = branch_names.get(membership.branch_id)
    return {
        "membership_id": membership.id,
        "user_id": membership.user_id,
        "full_name": user.full_name if user else None,
        "phone": user.phone if user else None,
        "email": user.email if user else None,
        "role_id": membership.role_id,
        "role_name": role.name if role else None,
        "role_is_system": bool(role.is_system) if role else False,
        "permissions": sorted(role.permissions or []) if role else [],
        "branch_id": membership.branch_id,
        "branch_name": branch_name,
        "is_owner": membership.is_owner,
        "is_active": membership.is_active,
        # Two separate flags on purpose. `is_active` is the employment; `account_active` is
        # whether that person's login still works at all (they closed their account, or we
        # suspended them). Deactivating one does not imply the other.
        "account_active": bool(user.is_active) if user else False,
        "phone_verified": bool(user.is_phone_verified) if user else False,
        "joined_at": membership.created_at,
    }


async def list_employees(
    db: AsyncSession, business_id: str, *, include_inactive: bool = True,
    branch_id: str | None = None,
) -> list[dict[str, Any]]:
    """The staff list, with each person's effective permissions inline.

    A single join instead of a per-row lookup: an owner with thirty shop assistants should
    not pay thirty round trips, and the UI needs the permission list to render the "what can
    Ada do?" screen without a second call per person.
    """
    branch_names = dict(
        (
            await db.execute(
                select(Branch.id, Branch.name).where(Branch.business_id == business_id)
            )
        ).all()
    )
    stmt = (
        select(BusinessMembership, User, Role)
        .join(User, User.id == BusinessMembership.user_id)
        .join(Role, Role.id == BusinessMembership.role_id)
        .where(BusinessMembership.business_id == business_id)
        .order_by(BusinessMembership.is_owner.desc(), User.full_name)
    )
    if not include_inactive:
        stmt = stmt.where(BusinessMembership.is_active.is_(True))
    # A branch manager's staff list is their stall's, not the company's. Note the owner
    # has branch_id NULL and is therefore not returned here: a pinned actor is being told
    # who works beside them, not who owns the business.
    if branch_id is not None:
        stmt = stmt.where(BusinessMembership.branch_id == branch_id)
    rows = (await db.execute(stmt)).all()
    return [
        await _employee_view(
            db, membership, user=user, role=role, branch_names=branch_names
        )
        for membership, user, role in rows
    ]


async def _find_user(db: AsyncSession, phone: str | None, email: str | None) -> User | None:
    if phone:
        # Match on the normalised form, so the owner can type "0803 123 4567" from their
        # contact list and hit the account that registered as "+2348031234567".
        return await db.scalar(select(User).where(User.phone == phone))
    return await db.scalar(select(User).where(func.lower(User.email) == (email or "").lower()))


async def add_employee(
    db: AsyncSession, ctx: BusinessContext, actor: User, payload: dict[str, Any]
) -> dict[str, Any]:
    """Attach an existing account to the business under a role."""
    business = ctx.business
    role = await db.scalar(
        select(Role).where(Role.id == payload["role_id"], Role.business_id == business.id)
    )
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found.")
    # The caller's own assignment wins over whatever branch the request names:
    # hiring "into stall 2" from stall 1 is the same overreach as selling there.
    branch = await _resolve_branch(
        db, business.id, ctx.scope_branch(_clean(payload.get("branch_id")))
    )

    phone = _clean(payload.get("phone"))
    email = _clean(payload.get("email"))
    if phone:
        try:
            phone = normalize_phone(phone, business.country_code or "NG")
        except ValueError as exc:
            # The message from normalize_phone is already phrased for a human typing a
            # number into a form, which is exactly who is reading this.
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not phone and not email:
        raise HTTPException(
            status_code=422,
            detail="Provide the employee's phone number or email address.",
        )

    user = await _find_user(db, phone, email)
    if user is None:
        # No invitation flow yet. Say what to do rather than leave "user not found" to
        # be decoded — from the owner's side the person simply "has the app".
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"No TradeFair account uses that {'phone number' if phone else 'email address'}. "
                "Ask them to register first, or send an invitation instead: "
                "POST /businesses/{business_id}/invitations, which works for a contact that has "
                "no account yet."
            ),
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="That account is deactivated."
        )

    existing = await db.scalar(
        select(BusinessMembership).where(
            BusinessMembership.business_id == business.id,
            BusinessMembership.user_id == user.id,
        )
    )
    if existing is not None and existing.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{user.full_name} already works in this business.",
        )

    # The role's permissions are what the employee will get, so the subset rule applies to
    # the role assignment itself, not only to role editing.
    _assert_no_escalation(_grants(ctx), list(role.permissions or []))

    if existing is not None:
        # A returning employee: keep the membership row so every invoice they ever rang up
        # still resolves to them, and change only what a rehire changes.
        existing.is_active = True
        existing.role_id = role.id
        if branch is not None:
            existing.branch_id = branch.id
        existing.updated_at = utc_now()
        membership = existing
        reinstated = True
    else:
        membership = BusinessMembership(
            business_id=business.id,
            user_id=user.id,
            role_id=role.id,
            branch_id=branch.id if branch else None,
            is_owner=False,
            is_active=True,
        )
        db.add(membership)
        reinstated = False

    # The survey answers "do you have staff?" become facts once staff exist; onboarding and
    # the plan gate both read these, and leaving them False after the first hire would keep
    # nagging the owner with a question they have already answered.
    if not business.has_employees:
        business.has_employees = True
    if user.phone and business.employees_have_phones is not True:
        business.employees_have_phones = True

    # A brand-new membership has no id until it is flushed, and `write_audit` reads its
    # entity_id argument before it runs — without this the trail row would record the string
    # "pending" as the id of the thing it is about, and the link from audit to person is gone.
    await db.flush()
    await write_audit(
        db,
        business_id=business.id,
        entity_type="membership",
        entity_id=membership.id,
        action="employee.add",
        actor=actor,
        detail={
            "user_id": user.id,
            "name": user.full_name,
            "role_id": role.id,
            "role_name": role.name,
            "permissions": sorted(role.permissions or []),
            "reinstated": reinstated,
        },
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        # Two owners tapping "add staff" at once: (business_id, user_id) is unique.
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That employee was added a moment ago by another request.",
        ) from exc
    await db.refresh(membership)
    return await _employee_view(db, membership)


async def get_employee(
    db: AsyncSession, business_id: str, membership_id: str
) -> dict[str, Any]:
    membership = await _get_membership(db, business_id, membership_id)
    return await _employee_view(db, membership)


async def _get_membership(
    db: AsyncSession, business_id: str, membership_id: str
) -> BusinessMembership:
    membership = await db.scalar(
        select(BusinessMembership).where(
            BusinessMembership.id == membership_id,
            BusinessMembership.business_id == business_id,
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found."
        )
    return membership


async def update_employee(
    db: AsyncSession,
    ctx: BusinessContext,
    membership_id: str,
    actor: User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Change an employee's role or branch. Ownership is not one of the fields."""
    business_id = ctx.business.id
    membership = await _get_membership(db, business_id, membership_id)
    if membership.is_owner:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "The owner's own membership cannot be changed here. "
                "Transferring ownership is not supported yet."
            ),
        )

    changed: dict[str, Any] = {}

    if _clean(payload.get("role_id")):
        role = await db.scalar(
            select(Role).where(Role.id == payload["role_id"], Role.business_id == business_id)
        )
        if role is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found.")
        if role.id != membership.role_id:
            _assert_no_escalation(_grants(ctx), list(role.permissions or []))
            changed["role_id"] = {
                "from": membership.role_id,
                "to": role.id,
                "to_name": role.name,
                "permissions": sorted(role.permissions or []),
            }
            membership.role_id = role.id

    if "branch_id" in payload:
        branch = await _resolve_branch(
            db, business_id, ctx.scope_branch(_clean(payload.get("branch_id")))
        )
        new_branch = branch.id if branch else None
        if new_branch != membership.branch_id:
            changed["branch_id"] = {"from": membership.branch_id, "to": new_branch}
            membership.branch_id = new_branch

    if payload.get("is_active") is not None and bool(payload["is_active"]) != membership.is_active:
        if payload["is_active"]:
            # Bringing someone back needs no explanation, so PATCH may do it.
            membership.is_active = True
            changed["is_active"] = {"to": True}
        else:
            # Taking someone off the till does: the route for it asks for a reason and writes
            # it into the trail, because the person may have invoices open. Allowing the same
            # change through a field that carries no reason would make the guard optional —
            # which endpoint the app happened to call would decide whether it applied.
            raise HTTPException(
                status_code=422,
                detail=(
                    "Deactivate an employee with POST .../deactivate, which records why. "
                    "The reason matters if they have invoices open."
                ),
            )

    if not changed:
        return await _employee_view(db, membership)

    membership.updated_at = utc_now()
    await write_audit(
        db,
        business_id=business_id,
        entity_type="membership",
        entity_id=membership.id,
        action="employee.update",
        actor=actor,
        detail=changed,
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another change to this employee was saved first; reload and try again.",
        ) from exc
    await db.refresh(membership)
    return await _employee_view(db, membership)


async def set_employee_active(
    db: AsyncSession,
    ctx: BusinessContext,
    membership_id: str,
    actor: User,
    *,
    active: bool,
    reason: str | None,
) -> dict[str, Any]:
    """Off the till, or back on it. Never a deletion."""
    membership = await _get_membership(db, ctx.business.id, membership_id)
    if membership.is_owner:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The business owner cannot be deactivated from their own business.",
        )
    if membership.is_active == active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "This employee is already active." if active else "This employee is already deactivated."
            ),
        )
    reason = _clean(reason)
    if not active and (not reason or len(reason) < 3):
        # A cashier walking away from an open invoice is the case where "who closed it?"
        # has to be answerable months later. The reason lands in audit_events.reason.
        raise HTTPException(
            status_code=422,
            detail="Deactivating an employee needs a reason — they may have invoices open.",
        )

    membership.is_active = active
    membership.updated_at = utc_now()
    await write_audit(
        db,
        business_id=ctx.business.id,
        entity_type="membership",
        entity_id=membership.id,
        action="employee.restore" if active else "employee.deactivate",
        actor=actor,
        reason=reason,
        detail={"user_id": membership.user_id, "is_active": active},
    )
    await db.commit()
    await db.refresh(membership)
    return await _employee_view(db, membership)


# ---------------------------------------------------------------- roles ----


async def list_roles(db: AsyncSession, business_id: str) -> list[dict[str, Any]]:
    """Roles with the two counts that decide what may be done with each.

    `employee_count` is who holds it now; `ever_held_by` counts deactivated memberships too,
    because that is the number that makes deletion unsafe — the history still points here.

    Both counts are correlated scalar subqueries rather than a LEFT JOIN with GROUP BY. The
    join form looks cheaper but has to name every selected column in GROUP BY, and Postgres
    rejects `GROUP BY roles.permissions` outright: the `json` type has no equality operator,
    so it cannot be a grouping key. That is a 500 on the roles screen the first time it runs
    against the real engine, which is exactly the kind of bug a SQLite-only suite cannot see.
    """
    held_now = (
        select(
            func.coalesce(
                func.sum(case((BusinessMembership.is_active.is_(True), 1), else_=0)), 0
            )
        )
        .where(BusinessMembership.role_id == Role.id)
        .scalar_subquery()
    )
    held_ever = (
        select(func.count())
        .select_from(BusinessMembership)
        .where(BusinessMembership.role_id == Role.id)
        .scalar_subquery()
    )
    rows = (
        await db.execute(
            select(Role, held_now.label("held_now"), held_ever.label("held_ever"))
            .where(Role.business_id == business_id)
            .order_by(Role.is_system.desc(), Role.name)
        )
    ).all()
    return [
        {
            "id": role.id,
            "name": role.name,
            "permissions": sorted(role.permissions or []),
            "is_system": role.is_system,
            "employee_count": int(held_now_ or 0),
            "ever_held_by": int(held_ever_ or 0),
            # Tells the app to grey out the edit control instead of letting an owner fill in
            # a form and then hit a 409.
            "editable": not role.is_system,
            "created_at": role.created_at,
        }
        for role, held_now_, held_ever_ in rows
    ]


async def _role_view(db: AsyncSession, role: Role) -> dict[str, Any]:
    active_count, total_count = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(case((BusinessMembership.is_active.is_(True), 1), else_=0)), 0
                ),
                func.count(BusinessMembership.id),
            ).where(BusinessMembership.role_id == role.id)
        )
    ).one()
    return {
        "id": role.id,
        "name": role.name,
        "permissions": sorted(role.permissions or []),
        "is_system": role.is_system,
        "employee_count": int(active_count or 0),
        "ever_held_by": int(total_count or 0),
        "editable": not role.is_system,
        "created_at": role.created_at,
    }


async def create_role(
    db: AsyncSession, ctx: BusinessContext, actor: User, payload: dict[str, Any]
) -> dict[str, Any]:
    name = _clean(payload["name"])
    if not name:
        raise HTTPException(status_code=422, detail="A role needs a name.")
    permissions = _validate_permissions(list(payload.get("permissions") or []))
    _assert_no_escalation(_grants(ctx), permissions)

    role = Role(
        business_id=ctx.business.id,
        name=name,
        permissions=permissions,
        is_system=False,
    )
    db.add(role)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A role called \u201c{name}\u201d already exists in this business.",
        ) from exc
    await write_audit(
        db,
        business_id=ctx.business.id,
        entity_type="role",
        entity_id=role.id,
        action="role.create",
        actor=actor,
        detail={"name": name, "permissions": permissions},
    )
    await db.commit()
    await db.refresh(role)
    return await _role_view(db, role)


async def update_role(
    db: AsyncSession,
    ctx: BusinessContext,
    role_id: str,
    actor: User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Rename or re-permission a custom role.

    Editing permissions takes effect immediately for everyone holding the role, with no new
    write on their membership — which is why the subset rule applies here, and why the two
    built-in roles cannot be edited at all: Cashier is what a cashier means.
    """
    role = await db.scalar(
        select(Role).where(Role.id == role_id, Role.business_id == ctx.business.id)
    )
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found.")
    if role.is_system:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{role.name} is a built-in role. Its permissions are fixed — create your "
                "own role instead, or move the employees holding it."
            ),
        )

    changed: dict[str, Any] = {}
    if payload.get("name") is not None:
        new_name = _clean(payload["name"])
        if not new_name:
            raise HTTPException(status_code=422, detail="A role needs a name.")
        if new_name != role.name:
            changed["name"] = {"from": role.name, "to": new_name}
            role.name = new_name

    if payload.get("permissions") is not None:
        permissions = _validate_permissions(list(payload["permissions"]))
        if permissions != sorted(role.permissions or []):
            _assert_no_escalation(_grants(ctx), permissions)
            changed["permissions"] = {
                "from": sorted(role.permissions or []),
                "to": permissions,
            }
            role.permissions = permissions

    if not changed:
        return await _role_view(db, role)

    role.updated_at = utc_now()
    await write_audit(
        db,
        business_id=ctx.business.id,
        entity_type="role",
        entity_id=role.id,
        action="role.update",
        actor=actor,
        detail=changed,
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A role with that name already exists.",
        ) from exc
    await db.refresh(role)
    return await _role_view(db, role)


async def delete_role(
    db: AsyncSession, ctx: BusinessContext, role_id: str, actor: User
) -> dict[str, Any]:
    role = await db.scalar(
        select(Role).where(Role.id == role_id, Role.business_id == ctx.business.id)
    )
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found.")
    if role.is_system:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{role.name} is a built-in role and cannot be deleted.",
        )
    held_by, ever_by = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(case((BusinessMembership.is_active.is_(True), 1), else_=0)), 0
                ),
                func.count(BusinessMembership.id),
            ).where(BusinessMembership.role_id == role.id)
        )
    ).one()
    if int(ever_by or 0):
        # The FK is RESTRICT, so a hard delete would raise IntegrityError from underneath a
        # user who was only tidying up. Explain the requirement instead, and offer the move.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{int(ever_by or 0)} employee record(s) have held this role"
                + (
                    " and some still do"
                    if int(held_by or 0)
                    else ""
                )
                + ". Move them to another role first — the role must stay so their "
                "past invoices and stock movements still resolve."
            ),
        )
    name = role.name
    permissions = sorted(role.permissions or [])
    await db.delete(role)
    await write_audit(
        db,
        business_id=ctx.business.id,
        entity_type="role",
        entity_id=role_id,
        action="role.delete",
        actor=actor,
        detail={"name": name, "permissions": permissions},
    )
    await db.commit()
    return {"deleted": True, "id": role_id, "name": name}


