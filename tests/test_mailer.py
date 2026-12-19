import smtplib

import pytest

from offer_checker import config, mailer


class FakeSmtp:
    log: list = []

    def __init__(self, host, port, **_):
        FakeSmtp.log.append((type(self).__name__, host, port))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        FakeSmtp.log.append("closed")

    def starttls(self, context):
        FakeSmtp.log.append("starttls")

    def login(self, user, password):
        FakeSmtp.log.append(("login", user, password))

    def send_message(self, message):
        FakeSmtp.log.append(("sent", message["To"]))


class FakeSmtpSsl(FakeSmtp):
    pass


@pytest.fixture
def smtp(monkeypatch):
    log: list = []
    monkeypatch.setattr(FakeSmtp, "log", log)
    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtpSsl)
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(config, "SMTP_USER", "me@example.com")
    monkeypatch.setattr(config, "SMTP_PASSWORD", "test")
    return log


@pytest.fixture
def message(tmp_path, smtp):
    resume = tmp_path / "Name_CV_EN.pdf"
    resume.write_bytes(b"%PDF-1.4")
    return mailer.build_message("Əli Ad", "hr@acme.az", "Müraciət: C#", "Salam!\nMətn", resume)


def test_message_has_letter_and_resume(message):
    assert message["To"] == "hr@acme.az"
    assert message["From"].addresses[0].display_name == "Əli Ad"
    assert message["From"].addresses[0].addr_spec == "me@example.com"
    assert message["Subject"] == "Müraciət: C#"
    assert message["Message-ID"].endswith("@example.com>")
    assert message.get_body(("plain",)).get_content() == "Salam!\nMətn\n"
    attachment = next(message.iter_attachments())
    assert (attachment.get_filename(), attachment.get_content()) == ("Name_CV_EN.pdf", b"%PDF-1.4")


def test_send_over_ssl(message, smtp, monkeypatch):
    monkeypatch.setattr(config, "SMTP_PORT", 465)
    mailer.send(message)
    assert smtp == [
        ("FakeSmtpSsl", "smtp.example.com", 465), ("login", "me@example.com", "test"), ("sent", "hr@acme.az"), "closed",
    ]


def test_password_is_sent_only_after_starttls(message, smtp, monkeypatch):
    monkeypatch.setattr(config, "SMTP_PORT", 587)
    mailer.send(message)
    assert smtp[0] == ("FakeSmtp", "smtp.example.com", 587)
    assert smtp.index("starttls") < smtp.index(("login", "me@example.com", "test"))


def test_send_without_settings(message, smtp, monkeypatch):
    monkeypatch.setattr(config, "SMTP_PASSWORD", "")
    with pytest.raises(mailer.MailNotConfigured):
        mailer.send(message)
    assert smtp == []
