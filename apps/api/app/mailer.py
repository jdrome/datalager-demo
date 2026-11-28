"""Sending email (used only for scheduled reports).

Plain SMTP from Python's standard library, so it works with any mail service the organisation already has
(Microsoft 365, a relay, SendGrid's SMTP endpoint and so on) and adds no dependency. Nothing is sent unless
SMTP_HOST and SMTP_FROM are set; callers check enabled() first and tell the person when email is not connected.
"""
import smtplib
import ssl
from email.message import EmailMessage

from .config import settings

TIMEOUT_SECONDS = 20


def enabled() -> bool:
    return bool(settings.smtp_host and settings.smtp_from)


def send(to: str, subject: str, body: str, attachment_name: str | None = None, attachment: bytes | None = None):
    """Send one message. Raises on any failure; the caller records what happened."""
    if not enabled():
        raise RuntimeError("email is not configured")
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    if attachment is not None:
        message.add_attachment(attachment, maintype="text", subtype="csv", filename=attachment_name or "report.csv")

    context = ssl.create_default_context()
    if settings.smtp_port == 465:
        server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS, context=context)
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS)
    with server:
        if settings.smtp_port != 465 and settings.smtp_starttls:
            server.starttls(context=context)
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(message)
