"""Durable reservations for outbound authentication email."""
from datetime import timedelta
import logging
import smtplib

from sqlalchemy import func, select, text

from app.core.config import get_settings
from app.core.security import digest, now
from app.modules.auth.models import AuthEmailAttempt

logger = logging.getLogger('stayops.auth')


def reserve(db, email, category):
    settings = get_settings()
    recipient = digest(email.strip().lower())
    # Serialize budget reservations across every process, then release before SMTP.
    db.execute(text("SELECT pg_advisory_xact_lock(7102026)"))
    timestamp = now()
    daily = db.scalar(select(func.count()).select_from(AuthEmailAttempt).where(
        AuthEmailAttempt.created_at > timestamp - timedelta(hours=24)))
    if daily >= settings.smtp_daily_send_limit:
        return None
    hourly, latest = db.execute(select(func.count(), func.max(AuthEmailAttempt.created_at)).where(
        AuthEmailAttempt.recipient_digest == recipient, AuthEmailAttempt.category == category,
        AuthEmailAttempt.created_at > timestamp - timedelta(hours=1))).one()
    maximum = (settings.invitation_resend_max_per_hour if category == 'INVITATION'
               else settings.password_reset_max_per_account_per_hour)
    if hourly >= maximum or (category == 'INVITATION' and latest and
            timestamp - latest < timedelta(seconds=settings.invitation_resend_cooldown_seconds)):
        return None
    attempt = AuthEmailAttempt(recipient_digest=recipient, category=category, created_at=timestamp)
    db.add(attempt)
    db.flush()
    return attempt.id


def send(db, attempt_id, sender, email, link):
    try:
        sender(email, link)
        status = 'SENT'
    except (smtplib.SMTPServerDisconnected, TimeoutError):
        status = 'UNCERTAIN'
    except Exception:
        logger.warning('Authentication email delivery failed')
        status = 'FAILED'
    db.get(AuthEmailAttempt, attempt_id).status = status
    return status


def invitation_status(db, email):
    attempt = db.scalar(select(AuthEmailAttempt).where(AuthEmailAttempt.recipient_digest == digest(email),
        AuthEmailAttempt.category == 'INVITATION').order_by(AuthEmailAttempt.created_at.desc()).limit(1))
    if not attempt:
        return 'NOT_SENT'
    if attempt.status == 'SENDING' and attempt.created_at < now() - timedelta(minutes=5):
        return 'UNCERTAIN'
    return attempt.status
