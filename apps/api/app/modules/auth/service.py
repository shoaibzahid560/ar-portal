"""Sign-in rules: who may sign in, how long a session lasts, and what gets audited."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.passwords import hash_password, problem_with, verify_password
from app.core.security import hash_token, new_token
from app.modules.auth import repository
from app.modules.auth.google import GoogleIdentity
from app.modules.auth.models import UserSession
from app.modules.notifications import service as notify
from app.modules.users.models import User


def idle_timeout() -> timedelta:
    """HIPAA: 30 minutes in HIPAA mode, otherwise 8 hours (see Settings.session_idle)."""
    return get_settings().session_idle


def session_lifetime() -> timedelta:
    """HIPAA: 12 hours in HIPAA mode, otherwise 24 hours (see Settings.session_lifetime)."""
    return get_settings().session_lifetime


LAST_SEEN_WRITE_INTERVAL = timedelta(minutes=1)
MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=15)
WRONG_PASSWORD = "The email or password is incorrect."


class DenialReason(StrEnum):
    """Shown to the person on the login page as ?error=<value>."""

    DOMAIN = "domain"
    NOT_REGISTERED = "not_registered"


@dataclass(frozen=True)
class ActiveSession:
    session: UserSession
    user: User


def now() -> datetime:
    return datetime.now(UTC)


async def sign_in(
    db: AsyncSession, identity: GoogleIdentity, *, ip: str | None, user_agent: str | None
) -> tuple[str | None, DenialReason | None]:
    """
    Returns (session token, None) when the person may sign in, or (None, reason) when not.
    Both outcomes are audited. Inactive and unknown accounts get the same answer on purpose.
    """
    settings = get_settings()
    reason: DenialReason | None = None
    user = None
    if not identity.email_verified:
        reason = DenialReason.DOMAIN
    else:
        user = await repository.get_user_by_email(db, identity.email)
        # Client accounts sign in with their own Google accounts (invitation only): the company-domain
        # rule applies to everyone else.
        is_client = user is not None and user.client_org_id is not None
        if not is_client and settings.company_domain and identity.hosted_domain != settings.company_domain:
            reason, user = DenialReason.DOMAIN, None
        elif is_client and not await _client_org_active(db, user.client_org_id):
            reason = DenialReason.NOT_REGISTERED

    if reason is None and (user is None or user.status != "active"):
        reason = DenialReason.NOT_REGISTERED

    if reason is not None or user is None:
        audit.record(
            db,
            action="auth.login_denied",
            entity_type="auth",
            entity_id=identity.email,
            actor_user_id=user.id if user else None,
            after={"reason": str(reason)},
        )
        notify.send(
            db,
            await notify.oversight(db),
            kind="auth.login_denied",
            title=f"Sign-in refused for {identity.email}",
            body="Not a registered, active account."
            if reason == DenialReason.NOT_REGISTERED
            else "Not a company account.",
            link="/audit?view=access",
        )
        await db.commit()
        return None, reason

    token = _start_session(db, user, ip=ip, user_agent=user_agent, method="google")
    await db.commit()
    return token, None


def _start_session(
    db: AsyncSession, user: User, *, ip: str | None, user_agent: str | None, method: str
) -> str:
    token = new_token()
    started = now()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            last_seen_at=started,
            expires_at=started + session_lifetime(),
            ip=ip,
            user_agent=(user_agent or "")[:300] or None,
        )
    )
    user.last_login_at = started
    audit.record(
        db,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        actor_user_id=user.id,
        after={"method": method},
    )
    return token


class PasswordSignInError(Exception):
    """Shown to the person as-is. Wrong email, wrong password and inactive accounts get the same message."""


async def password_sign_in(
    db: AsyncSession, email: str, password: str, *, ip: str | None, user_agent: str | None
) -> tuple[str, User]:
    """
    Returns (session token, user), or raises PasswordSignInError. Every refusal is audited. Five wrong
    passwords in a row lock the account for 15 minutes; an administrator's password reset unlocks it.
    """
    email = email.strip().lower()
    user = await repository.get_user_by_email(db, email)
    current = now()
    if user is not None and user.locked_until is not None and user.locked_until > current:
        minutes = max(1, round((user.locked_until - current).total_seconds() / 60))
        _refused(db, email, user, "locked")
        await db.commit()
        raise PasswordSignInError(
            f"Too many wrong passwords. Try again in {minutes} minute{'s' if minutes != 1 else ''}, "
            "or ask an administrator to reset your password."
        )

    matches = verify_password(password, user.password_hash if user else None)
    allowed = (
        matches
        and user is not None
        and user.status == "active"
        and (user.client_org_id is None or await _client_org_active(db, user.client_org_id))
    )
    if not allowed or user is None:
        reason = "password" if user is None or not matches else "inactive"
        if user is not None and not matches:
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILED_LOGINS:
                user.failed_logins, user.locked_until = 0, current + LOCKOUT
                reason = "locked_now"
                notify.send(
                    db,
                    await notify.oversight(db),
                    kind="auth.locked",
                    title=f"{user.full_name}'s account was locked after {MAX_FAILED_LOGINS} wrong passwords",
                    body="It unlocks by itself in 15 minutes, or when an administrator resets the password.",
                    link="/audit?view=access",
                )
        _refused(db, email, user, reason)
        await db.commit()
        raise PasswordSignInError(WRONG_PASSWORD)

    user.failed_logins, user.locked_until = 0, None
    token = _start_session(db, user, ip=ip, user_agent=user_agent, method="password")
    await db.commit()
    return token, user


def _refused(db: AsyncSession, email: str, user: User | None, reason: str) -> None:
    audit.record(
        db,
        action="auth.login_denied",
        entity_type="auth",
        entity_id=email,
        actor_user_id=user.id if user else None,
        after={"reason": reason, "method": "password"},
    )


async def change_password(db: AsyncSession, active: ActiveSession, current: str, new: str) -> None:
    """The person replaces their password (a temporary one, or their own). Other sessions are signed out."""
    user = active.user
    if not verify_password(current, user.password_hash):
        raise PasswordSignInError("Your current password is incorrect.")
    problem = problem_with(new, user.email)
    if problem is None and verify_password(new, user.password_hash):
        problem = "Choose a password different from the current one."
    if problem:
        raise PasswordSignInError(problem)
    set_password(user, new, temporary=False)
    await db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.id != active.session.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now())
    )
    audit.record(
        db, action="auth.password_changed", entity_type="user", entity_id=user.id, actor_user_id=user.id
    )
    await db.commit()


def set_password(user: User, password: str, *, temporary: bool) -> None:
    """Stores the password's hash. A temporary one (given by an administrator) must be changed at sign-in.
    Also unlocks the account."""
    user.password_hash = hash_password(password)
    user.password_must_change = temporary
    user.password_changed_at = now()
    user.failed_logins, user.locked_until = 0, None


async def resume(db: AsyncSession, token: str) -> ActiveSession | None:
    """Checks a session cookie on every request. Returns None if the person must sign in again."""
    found = await repository.get_session_with_user(db, hash_token(token))
    if found is None:
        return None
    session, user = found
    current = now()
    if (
        session.revoked_at is not None
        or session.expires_at <= current
        or session.last_seen_at <= current - idle_timeout()
        or user.status != "active"
    ):
        return None
    if current - session.last_seen_at >= LAST_SEEN_WRITE_INTERVAL:
        session.last_seen_at = current
        await db.commit()
    return ActiveSession(session=session, user=user)


async def sign_out(db: AsyncSession, active: ActiveSession) -> None:
    active.session.revoked_at = now()
    audit.record(
        db, action="auth.logout", entity_type="user", entity_id=active.user.id, actor_user_id=active.user.id
    )
    await db.commit()


async def _client_org_active(db: AsyncSession, org_id: object) -> bool:
    from app.modules.clients.models import ClientOrganisation

    org = await db.get(ClientOrganisation, org_id)
    return org is not None and org.status == "active"
