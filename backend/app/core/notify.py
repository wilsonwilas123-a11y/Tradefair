"""One call fans a notification out to every channel a user actually has:
SMS to the verified phone, email to the account address, push to registered
devices. Each leg is independently fail-soft — a dead channel logs a warning
and never fails the money/security operation that triggered the notice.

One-time codes are NEVER sent through here: notify carries notices only, and
codes stay on the SMS-only paths that mint them.

Transaction note: the push leg may prune dead tokens and commits that small
update itself. Callers invoke notify after their main commit (or before any
further writes they still own), so the early commit cannot strand their work.
"""

import logging
from collections.abc import Awaitable, Callable

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.push import send_push
from app.core.sms import send_sms
from app.core.email import send_email
from app.core.time import utc_now
from app.modules.auth.models import PushToken, User

logger = logging.getLogger(__name__)

SmsSender = Callable[[str, str], Awaitable[None]]


async def notify_user(
    db: AsyncSession,
    user: User,
    *,
    sms_text: str | None = None,
    sms_sender: SmsSender | None = None,
    email_subject: str | None = None,
    email_text: str | None = None,
    push_title: str | None = None,
    push_body: str | None = None,
    data: dict | None = None,
) -> None:
    if sms_text and user.phone:
        try:
            await (sms_sender or send_sms)(user.phone, sms_text)
        except Exception:
            logger.warning("notification SMS failed for user %s", user.id, exc_info=True)

    if email_text and user.email:
        try:
            await send_email(user.email, email_subject or "TradeFair notification", email_text)
        except Exception:
            logger.warning("notification email failed for user %s", user.id, exc_info=True)

    if push_body:
        tokens = (await db.scalars(
            select(PushToken.token).where(PushToken.user_id == user.id, PushToken.revoked_at.is_(None))
        )).all()
        if tokens:
            try:
                dead = await send_push(list(tokens), push_title or "TradeFair", push_body, data)
            except Exception:
                logger.warning("notification push failed for user %s", user.id, exc_info=True)
                return
            if dead:
                await db.execute(
                    update(PushToken)
                    .where(PushToken.user_id == user.id, PushToken.token.in_(dead))
                    .values(revoked_at=utc_now())
                )
                await db.commit()

