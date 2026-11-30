import smtplib
import ssl
from email.message import EmailMessage

from flask import current_app


def send(recipient, subject, content):
    cfg = current_app.config
    if cfg["DEMO"]:
        current_app.logger.warning("Demo mail to %s | %s | %s", recipient, subject, content)
        return
    message = EmailMessage()
    message["From"] = cfg["SMTP_FROM"]
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(content)
    smtp_class = smtplib.SMTP_SSL if cfg["SMTP_SSL"] else smtplib.SMTP
    tls = ssl.create_default_context()
    options = {"context": tls} if cfg["SMTP_SSL"] else {}
    with smtp_class(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=8, **options) as smtp:
        if not cfg["SMTP_SSL"]:
            smtp.starttls(context=tls)
        if cfg["SMTP_USER"]:
            smtp.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
        smtp.send_message(message)

