"""Email delivery. SMTP credentials are read only from environment variables."""
import os
import smtplib
from email.message import EmailMessage

_DEV_OUTBOX = []


class MailError(Exception):
    pass


def send_email(to, subject, body):
    if os.getenv("NEURONOX_DEV_MAIL", "0") == "1":
        _DEV_OUTBOX.append({"to": to, "subject": subject, "body": body})
        return True
    host = os.getenv("NEURONOX_SMTP_HOST")
    sender = os.getenv("NEURONOX_SMTP_FROM")
    if not host or not sender:
        raise MailError("SMTP is not configured.")
    try:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = sender, to, subject
        msg.set_content(body)
        port = int(os.getenv("NEURONOX_SMTP_PORT", "587"))
        username = os.getenv("NEURONOX_SMTP_USER")
        password = os.getenv("NEURONOX_SMTP_PASSWORD")
        use_starttls = os.getenv("NEURONOX_SMTP_STARTTLS", "1") == "1"
        if bool(username) != bool(password):
            raise MailError("Configure both SMTP username and password, or neither.")
        if username and not use_starttls:
            raise MailError("SMTP credentials require STARTTLS.")
        with smtplib.SMTP(host, port, timeout=15) as smtp:
            smtp.ehlo()
            if use_starttls:
                smtp.starttls()
                smtp.ehlo()
            if username and password:
                smtp.login(username, password)
            smtp.send_message(msg)
        return True
    except Exception as exc:
        raise MailError("Email delivery failed.") from exc


def dev_outbox():
    if os.getenv("NEURONOX_DEV_MAIL", "0") != "1":
        raise MailError("Development outbox is disabled.")
    return list(_DEV_OUTBOX)


def clear_dev_outbox():
    _DEV_OUTBOX.clear()
