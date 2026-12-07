import logging
import smtplib
from email.message import EmailMessage
from sqlalchemy.orm import Session

from app.config import settings
from app.models import EmailLog

logger = logging.getLogger("mediagent.email")


def is_smtp_configured() -> bool:
    return bool(settings.SMTP_USER.strip() and settings.SMTP_APP_PASSWORD.strip())


def send_hospital_email(
    db: Session,
    recipient_email: str,
    recipient_name: str,
    subject: str,
    body: str,
    email_type: str,
) -> EmailLog:
    """Send email via Gmail SMTP when configured, otherwise record simulated dispatch audit log."""
    status_val = "simulated"
    error_msg = None

    if is_smtp_configured():
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_USER}>"
            msg["To"] = recipient_email
            msg.set_content(body)

            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.login(settings.SMTP_USER, settings.SMTP_APP_PASSWORD)
                server.send_message(msg)
            status_val = "sent"
            logger.info("Sent Gmail SMTP email to %s [%s]", recipient_email, email_type)
        except Exception as exc:
            status_val = "failed"
            error_msg = str(exc)
            logger.error("Failed SMTP send to %s: %s", recipient_email, exc)
    else:
        logger.info("SMTP not configured; logged simulated email to %s [%s]", recipient_email, email_type)

    log_entry = EmailLog(
        recipient_email=recipient_email,
        recipient_name=recipient_name,
        subject=subject,
        body=body,
        email_type=email_type,
        status=status_val,
        error_message=error_msg,
    )
    db.add(log_entry)
    db.commit()
    db.refresh(log_entry)
    return log_entry
