import logging
from datetime import timedelta
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import DUMMY_HASH, access_token, digest, now, password_hasher, random_token
from app.db.session import get_session_factory
from app.modules.auth import mail_budget, repository
from app.modules.auth.dependencies import unauthorized
from app.modules.auth.models import AuthSession, PasswordResetToken, RefreshToken, User
from app.modules.auth.schemas import PublicUser, SessionOutput, TokenOutput
from app.services import email_service

logger = logging.getLogger("stayops.auth")
RESET_MESSAGE = "If an account exists with this email, a password reset link has been sent."


def public_session(user: User) -> SessionOutput:
    return SessionOutput(user=PublicUser(id=str(user.id), name=user.full_name, email=user.email,
        roleId=user.role_id, role=user.role_id, roleLabel=user.role.name,
        initials="".join(word[0].upper() for word in user.full_name.split()[:2]),
        status="ACTIVE" if user.is_active else "INACTIVE", avatar=user.avatar,
        propertyIds=[item.property_id for item in user.property_assignments]),
        role=user.role_id, permissions=sorted(permission.id for permission in user.role.permissions))


def tokens(user: User, session: AuthSession) -> TokenOutput:
    return TokenOutput(**public_session(user).model_dump(), access_token=access_token(user.id, session.id),
                       expires_in=get_settings().access_token_expire_minutes * 60)


def login(db: Session, email: str, password: str, remember: bool):
    # User lock serializes password changes and new sessions.
    user = repository.user_by_email(db, email, lock=True)
    valid, updated_hash = password_hasher.verify_and_update(password, user.password_hash if user else DUMMY_HASH)
    if not user or not valid or not user.is_active or user.password_setup_pending:
        raise HTTPException(401, "Incorrect email or password.")
    if updated_hash:
        user.password_hash = updated_hash
    session = AuthSession(user_id=user.id, expires_at=now() + timedelta(days=get_settings().refresh_token_expire_days), persistent=remember)
    db.add(session)
    db.flush()
    raw = random_token()
    db.add(RefreshToken(session_id=session.id, token_digest=digest(raw)))
    user.last_login_at = now()
    db.commit()
    return tokens(user, session), raw, session


def resolve_refresh(db: Session, raw: str):
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_digest == digest(raw)))
    if not token:
        raise unauthorized()
    initial_session = db.get(AuthSession, token.session_id)
    if not initial_session:
        raise unauthorized()
    # Uniform lock order throughout: user, then session. Re-read token after the locks.
    user = repository.lock_user(db, initial_session.user_id)
    session = db.scalar(select(AuthSession).where(AuthSession.id == token.session_id).with_for_update().execution_options(populate_existing=True))
    db.refresh(token)
    if not user or not user.is_active or user.password_setup_pending or not session or session.revoked_at or session.expires_at <= now():
        raise unauthorized()
    return user, session, token


def refresh(db: Session, raw: str):
    user, session, previous = resolve_refresh(db, raw)
    if previous.used_at:
        # Keep consumed digests until session cleanup so replay revokes the entire family.
        session.revoked_at = now()
        db.commit()
        raise unauthorized()
    previous.used_at = now()
    replacement = random_token()
    db.add(RefreshToken(session_id=session.id, token_digest=digest(replacement)))
    db.commit()
    return tokens(user, session), replacement, session


def logout(db: Session, raw: str) -> None:
    try:
        _, session, _ = resolve_refresh(db, raw)
    except HTTPException:
        db.rollback()
        return
    session.revoked_at = now()
    db.commit()


def deliver_reset(email: str) -> None:
    """Runs after the uniform HTTP response. Failures never expose credentials or tokens."""
    try:
        with get_session_factory()() as db:
            user = repository.user_by_email(db, email, lock=True)
            if not user or not user.is_active or user.password_setup_pending:
                return
            send_password_link(db, user, 'PASSWORD_RESET')
    except Exception:
        logger.warning("Password reset delivery failed")


def send_password_link(db: Session, user: User, purpose: str) -> str:
    setup = purpose == 'ACCOUNT_SETUP'
    if not user.is_active or user.password_setup_pending != setup:
        db.commit()
        return 'NOT_ELIGIBLE'
    email, user_id = user.email, user.id
    attempt = mail_budget.reserve(db, email, 'INVITATION' if setup else 'RESET')
    if not attempt:
        db.commit()
        return 'RATE_LIMITED'
    settings = get_settings()
    minutes = settings.account_setup_expire_minutes if setup else settings.reset_token_expire_minutes
    raw = random_token()
    token = PasswordResetToken(user_id=user_id, token_digest=digest(raw), purpose=purpose,
        expires_at=now() + timedelta(minutes=minutes))
    db.add(token)
    db.commit()
    path = '/create-password' if setup else '/reset-password'
    link = settings.frontend_url.rstrip('/') + path + '#token=' + quote(raw, safe='')
    sender = email_service.send_staff_setup_email if setup else email_service.send_reset_email
    result = mail_budget.send(db, attempt, sender, email, link)
    if result == 'FAILED':
        token.used_at = now()
    elif result == 'SENT':
        db.execute(update(PasswordResetToken).where(PasswordResetToken.user_id == user_id,
            PasswordResetToken.purpose == purpose, PasswordResetToken.created_at < token.created_at,
            PasswordResetToken.used_at.is_(None)).values(used_at=now()))
    db.commit()
    return result


def password_identity(db: Session, raw: str, purpose: str, *, lock=False):
    token = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_digest == digest(raw)))
    if not token:
        raise HTTPException(400, 'Password link is invalid or expired.')
    user = repository.lock_user(db, token.user_id) if lock else db.get(User, token.user_id)
    if lock:
        db.refresh(token)
    if (not user or not user.is_active or user.password_setup_pending != (purpose == 'ACCOUNT_SETUP')
            or token.purpose != purpose or token.used_at or token.expires_at <= now()):
        raise HTTPException(400, 'Password link is invalid or expired.')
    return user


def setup_invitation_status(db, user):
    usable = db.scalar(select(PasswordResetToken.id).where(PasswordResetToken.user_id == user.id,
        PasswordResetToken.purpose == 'ACCOUNT_SETUP', PasswordResetToken.used_at.is_(None),
        PasswordResetToken.expires_at > now()).limit(1))
    return 'SENT' if usable else 'EXPIRED'


def reset_password(db: Session, raw: str, password: str, purpose: str = 'PASSWORD_RESET') -> None:
    user = password_identity(db, raw, purpose, lock=True)
    user.password_hash = password_hasher.hash(password)
    user.password_setup_pending = False
    invalidate_credentials(db, user)
    db.commit()


def invalidate_credentials(db: Session, user: User) -> None:
    repository.revoke_sessions(db, user.id)
    db.execute(update(PasswordResetToken).where(PasswordResetToken.user_id == user.id,
        PasswordResetToken.used_at.is_(None)).values(used_at=now()))
