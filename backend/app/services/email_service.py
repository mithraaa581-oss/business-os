"""Sends one approved message through the mailbox set in backend/.env.

Only approval_service calls send, after a person has approved the message and chosen to send it.
inbox_service uses transmit to answer the owner, from its own mailbox.
"""

import logging
import smtplib
import ssl
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.database.models import AuditLog, Organisation, User

log = logging.getLogger("business_os.email")

TIMEOUT_SECONDS = 20
DAILY_LIMIT = 100  # per organisation, so a mistake or a stolen account can't flood people
SENT, TESTED = "approval.emailed", "approval.test_emailed"
# Reserved for examples, so nobody can receive mail there.
NOT_REAL = (".example", ".test", ".invalid", ".localhost", "@example.com", "@example.org", "@example.net")


@dataclass(frozen=True)
class Emailing:
    """How email works for one organisation. In a test, everything goes to test_to instead."""

    mode: Literal["off", "test", "live"]
    test_to: str | None = None


def emailing(organisation: Organisation) -> Emailing:
    settings = Settings()  # read afresh, so a change to backend/.env works without a restart
    if not settings.smtp_host or not settings.email_from:
        return Emailing("off")
    if settings.email_test_to:
        return Emailing("test", settings.email_test_to)
    # Demo records are made up, so a demo can only ever send tests.
    if organisation.is_demo or not settings.may_email(organisation.id):
        return Emailing("off")
    return Emailing("live")


def one_line(text: str) -> str:
    return " ".join(text.split())


def compose(organisation: Organisation, user: User, to: str, subject: str, body: str,
            test_to: str | None) -> EmailMessage:
    settings = Settings()
    message = EmailMessage()
    message["From"] = formataddr((one_line(organisation.name), settings.email_from))
    message["To"] = test_to or to
    if not test_to:
        message["Reply-To"] = formataddr((one_line(user.full_name), user.email))
    message["Subject"] = one_line(f"[Test] {subject}" if test_to else subject)
    message["Message-ID"] = make_msgid(domain=settings.email_from.rsplit("@", 1)[-1])
    message.set_content(f"This is a test. It was written for {to}, who has not received it.\n\n"
                        f"{'-' * 40}\n\n{body}" if test_to else body)
    return message


@dataclass(frozen=True)
class Mailbox:
    host: str
    port: int
    user: str
    password: str = field(repr=False)


def _approved_mailbox() -> Mailbox:
    settings = Settings()
    # App passwords are often shown in groups, with spaces that aren't part of them.
    password = settings.smtp_password.get_secret_value().replace(" ", "") if settings.smtp_password else ""
    return Mailbox(settings.smtp_host, settings.smtp_port, settings.smtp_user, password)


def _connect(box: Mailbox) -> smtplib.SMTP:
    """An encrypted, signed-in connection. The password never travels unencrypted."""
    context = ssl.create_default_context()
    if box.port == 465:
        server = smtplib.SMTP_SSL(box.host, 465, timeout=TIMEOUT_SECONDS, context=context)
    else:
        server = smtplib.SMTP(box.host, box.port, timeout=TIMEOUT_SECONDS)
    try:
        if box.port != 465:
            server.starttls(context=context)
        if box.user:
            server.login(box.user, box.password)
    except BaseException:
        server.close()
        raise
    return server


def transmit(message: EmailMessage, box: Mailbox | None = None) -> None:
    try:
        server = _connect(box or _approved_mailbox())
    except smtplib.SMTPAuthenticationError:
        raise AppError(502, "email_failed", "The mailbox refused the sign-in, so nothing was sent. Check "
                       "SMTP_USER and SMTP_PASSWORD in backend/.env. Gmail needs an app password.") from None
    except (OSError, smtplib.SMTPException) as exc:
        log.warning("mail server connection failed: %s: %s", type(exc).__name__, exc)
        raise AppError(502, "email_failed", "The mail server couldn't be reached, so nothing was sent. "
                       "Try again shortly.") from None
    try:
        server.send_message(message)
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as exc:
        log.warning("message refused: %s", type(exc).__name__)
        raise AppError(502, "email_failed", "The mail server refused this message, so it wasn't sent. "
                       "Check the address.") from None
    except (OSError, smtplib.SMTPException) as exc:
        # The connection broke part-way, so the server may already have accepted it.
        log.warning("sending was interrupted: %s: %s", type(exc).__name__, exc)
        raise AppError(502, "email_unsure", "The connection broke while sending, so this may or may not "
                       "have gone. Look in the mailbox's Sent folder before you try again.") from None
    finally:
        try:
            server.quit()
        except (OSError, smtplib.SMTPException):
            pass


def send(db: Session, organisation: Organisation, user: User, to: str, subject: str, body: str) -> Emailing:
    how = emailing(organisation)
    if how.mode == "off":
        raise AppError(409, "email_off", "Email isn't set up for this organisation. Send it yourself, "
                       "then mark it as sent.")
    if how.mode == "live" and to.lower().endswith(NOT_REAL):
        raise AppError(422, "invalid_input", "That is a made-up address, so nobody would receive it.")
    recent = db.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.organisation_id == organisation.id, AuditLog.action.in_((SENT, TESTED)),
        AuditLog.created_at > datetime.now(UTC) - timedelta(days=1)))
    if recent >= DAILY_LIMIT:
        raise AppError(429, "email_limit", f"The limit of {DAILY_LIMIT} emails in 24 hours is reached. "
                       "Send this one yourself, or try tomorrow.")
    transmit(compose(organisation, user, to, subject, body, how.test_to))
    return how
