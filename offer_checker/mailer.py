import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import Path

from . import config


class MailNotConfigured(RuntimeError):
    pass


def build_message(sender_name: str, to_email: str, subject: str, body: str, resume: Path) -> EmailMessage:
    message = EmailMessage()
    message["From"] = formataddr((sender_name, config.SMTP_USER))
    message["To"] = to_email
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain=config.SMTP_USER.split("@")[-1] or "localhost")
    message.set_content(body)
    message.add_attachment(resume.read_bytes(), maintype="application", subtype="pdf", filename=resume.name)
    return message


def send(message: EmailMessage) -> None:
    if not config.mail_ready():
        raise MailNotConfigured("Почта не настроена: заполните SMTP_USER и SMTP_PASSWORD в файле .env")
    context = ssl.create_default_context()
    if config.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, context=context, timeout=60) as server:
            server.login(config.SMTP_USER, config.SMTP_PASSWORD)
            server.send_message(message)
        return
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=60) as server:
        server.starttls(context=context)
        server.login(config.SMTP_USER, config.SMTP_PASSWORD)
        server.send_message(message)
