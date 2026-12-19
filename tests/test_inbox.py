import imaplib
import re
import socketserver
import threading
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime

import pytest
from fastapi.testclient import TestClient

from offer_checker import applications, config, db, inbox, mailer, main, pipeline
from offer_checker.inbox import classify, company_key, full_text, match_application, read_letter, without_quote

HEADERS = {"X-Offer-Checker": "1"}


@pytest.mark.parametrize("text, kind", [
    ("Unfortunately, we have decided to move forward with other candidates.", "rejected"),
    ("Thank you for applying. We regret to inform you that the position has been filled.", "rejected"),
    ("Təəssüf ki, namizədliyiniz uyğun görülmədi.", "rejected"),
    ("К сожалению, мы выбрали другого кандидата.", "rejected"),
    ("We would like to invite you to an interview on Monday.", "interview"),
    ("Sizi sabah saat 11:00-da müsahibəyə dəvət edirik.", "interview"),
    ("Здравствуйте! Приглашаем вас на собеседование.", "interview"),
    ("We are pleased to offer you the internship.", "offer"),
    ("We have received your application. If your profile fits, we would like to invite you to an interview.", "auto"),
    ("Thank you for applying. Unfortunately, we cannot answer every candidate personally.", "auto"),
    ("Müraciətiniz qəbul olundu, təşəkkür edirik.", "auto"),
    ("Could you tell us which university you study at?", "replied"),
])
def test_classify(text, kind):
    assert classify("Re: C# Intern", text, False) == kind


def test_own_letter_in_quote_is_ignored():
    text = "Hello, which city are you in?\n\nOn Sat, Dec 19, 2026 at 10:00 Me <me@example.com> wrote:\n> happy to schedule an interview"
    assert without_quote(text) == "Hello, which city are you in?"
    azeri = "Salam, hansı universitetdə oxuyursunuz?\n\nAd Soyad <me@example.com>, 19 dek 2026 tarixində yazdı:\nmüsahibəyə dəvət"
    assert without_quote(azeri) == "Salam, hansı universitetdə oxuyursunuz?"


def test_html_reply_without_quote():
    message = EmailMessage()
    message.set_content('<p>Hello</p><script>bad()</script><div class="gmail_quote">old letter</div>', subtype="html")
    assert full_text(message.as_bytes()) == "Hello"


def application(**changes):
    values = {
        "Id": 1, "Method": "email", "ToEmail": "hr@acme.az", "MessageId": "<sent-1@example.com>",
        "SentAt": datetime.now() - timedelta(days=2), "Company": "Acme MMC", "Title": "C# Intern",
    }
    return {**values, **changes}


def letter(sender="Someone <someone@other.com>", subject="Hello", **headers):
    message = EmailMessage()
    message["From"], message["Subject"] = sender, subject
    message["Date"], message["Message-ID"] = format_datetime(datetime.now().astimezone()), "<reply@other.com>"
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    return read_letter(message.as_bytes())


def test_matching():
    items = [application()]
    assert match_application(letter(In_Reply_To="<sent-1@example.com>"), items)[1] == "thread"
    assert match_application(letter("Leyla <leyla@acme.az>"), items)[1] == "address"
    assert match_application(letter("Leyla <leyla@mail.acme.az>"), items)[1] == "address"
    assert match_application(letter("Acme Careers <no-reply@ats.com>", "Your application"), items)[1] == "company"
    assert match_application(letter("Shop <news@shop.com>", "Acme discounts"), items) is None
    assert match_application(letter("Bank <info@bank.az>", "Your application for a card"), items) is None
    public = [application(ToEmail="acme.hr@gmail.com", Company="")]
    assert match_application(letter("Friend <friend@gmail.com>"), public) is None
    assert match_application(letter("HR <acme.hr@gmail.com>"), public)[1] == "address"
    late = [application(SentAt=datetime.now() + timedelta(days=3))]
    assert match_application(letter("Leyla <leyla@acme.az>"), late) is None


def test_company_key():
    assert company_key("AzəriMed MMC") == "azərimed"
    assert company_key("Lyric, Inc.") == "lyric"


class FakeImap(socketserver.StreamRequestHandler):
    letters: dict[str, bytes] = {}
    commands: list[str] = []

    def reply(self, text):
        self.wfile.write(text.encode() + b"\r\n")

    def literal(self, number, uid, section, data):
        self.wfile.write(f"* {number} FETCH (UID {uid} {section} {{{len(data)}}}\r\n".encode() + data + b")\r\n")

    def handle(self):
        self.reply("* OK ready")
        while line := self.rfile.readline().decode().strip():
            tag, _, command = line.partition(" ")
            self.commands.append(command)
            if command.startswith("CAPABILITY"):
                self.reply("* CAPABILITY IMAP4rev1")
            elif command.startswith("LOGIN") and "wrong" in command:
                self.reply(f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials")
                continue
            elif command.startswith("LIST"):
                self.reply('* LIST (\\HasNoChildren) "/" "INBOX"')
                self.reply('* LIST (\\All \\HasNoChildren) "/" "[Gmail]/All Mail"')
                self.reply('* LIST (\\HasNoChildren \\Junk) "/" "[Gmail]/Spam"')
            elif command.startswith(("EXAMINE", "SELECT")):
                self.folder = command
                self.reply("* 2 EXISTS")
            elif command.startswith("UID SEARCH"):
                self.reply("* SEARCH " + (" ".join(self.letters) if "All Mail" in self.folder else ""))
            elif command.startswith("UID FETCH"):
                for number, uid in enumerate(re.search(r"FETCH ([\d,]+)", command).group(1).split(","), 1):
                    raw = self.letters[uid]
                    if "HEADER.FIELDS" in command:
                        self.literal(number, uid, "BODY[HEADER.FIELDS (FROM)]", raw.split(b"\r\n\r\n")[0] + b"\r\n\r\n")
                    else:
                        self.literal(number, uid, "BODY[]<0>", raw)
            elif command.startswith("LOGOUT"):
                self.reply("* BYE")
                self.reply(f"{tag} OK done")
                return
            self.reply(f"{tag} OK done")


def raw_letter(sender, subject, text, number, **headers):
    message = EmailMessage()
    message["From"], message["Subject"] = sender, subject
    message["Date"], message["Message-ID"] = format_datetime(datetime.now().astimezone()), f"<{number}@acme.az>"
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    message.set_content(text)
    return message.as_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


@pytest.fixture
def sent(database, files, monkeypatch, vacancy):
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), FakeImap)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(imaplib, "IMAP4_SSL", imaplib.IMAP4)
    monkeypatch.setattr(config, "IMAP_HOST", "127.0.0.1")
    monkeypatch.setattr(config, "IMAP_PORT", server.server_address[1])
    monkeypatch.setattr(config, "SMTP_USER", "me@example.com")
    monkeypatch.setattr(config, "SMTP_PASSWORD", "test")
    monkeypatch.setattr(mailer, "send", lambda message: None)
    monkeypatch.setattr(applications, "convert_to_pdf", lambda source, target: target.write_bytes(b"%PDF-1.4"))
    monkeypatch.setattr(pipeline, "is_due", lambda now: False)
    monkeypatch.setattr(inbox, "is_due", lambda now: False)
    inbox.state.update(checked_at=None, error="")
    FakeImap.letters, FakeImap.commands = {}, []
    source_id = db.query_one("SELECT Id FROM Sources WHERE Code = 'jobsearch'")["Id"]
    with db.connect() as connection:
        pipeline.save_vacancy(connection, source_id, vacancy(company="Acme MMC", apply_email="hr@acme.az"), db.settings())
    vacancy_id = db.query_one("SELECT Id FROM Vacancies")["Id"]
    application_id = applications.prepare(vacancy_id)
    applications.send(application_id)
    yield db.query_one("SELECT * FROM Applications WHERE Id = ?", application_id)
    server.shutdown()
    server.server_close()


def test_mailbox_is_read_and_report_updated(sent):
    FakeImap.letters = {
        "5": raw_letter("Leyla <leyla@acme.az>", "Re: C#", "Salam! Sizi müsahibəyə dəvət edirik.", 1, In_Reply_To=sent["MessageId"]),
        "6": raw_letter("Shop <news@shop.com>", "Sale", "Private text", 2),
        "7": raw_letter("Me <me@example.com>", "C#", "My own letter", 3, References=sent["MessageId"]),
    }
    assert inbox.check() == 1
    assert inbox.check() == 0
    assert inbox.state["error"] == ""
    fetched = [command for command in FakeImap.commands if "BODY.PEEK[]" in command]
    assert [command.split()[2] for command in fetched] == ["5"]
    assert not any(command.startswith(("SELECT", "UID STORE")) for command in FakeImap.commands)
    with TestClient(main.app, headers=HEADERS) as client:
        summary = client.get("/api/summary").json()
        assert (summary["counts"]["replies"], summary["unread"]) == (1, 1)
        item = client.get("/api/vacancies?view=replies").json()["items"][0]
        assert (item["Outcome"], item["Unread"]) == ("interview", 1)
        reply = client.get(f"/api/vacancies/{item['Id']}").json()["replies"][0]
        assert (reply["Kind"], reply["MatchedBy"], reply["Body"]) == ("interview", "thread", "Salam! Sizi müsahibəyə dəvət edirik.")
        client.post(f"/api/applications/{sent['Id']}/read")
        assert client.get("/api/summary").json()["unread"] == 0


def test_bounce_returns_application(sent):
    text = f"Address not found. 5.1.1\nMessage-ID: {sent['MessageId']}"
    FakeImap.letters = {"9": raw_letter("Mail <mailer-daemon@googlemail.com>", "Delivery failed", text, 9)}
    assert inbox.check() == 1
    row = db.query_one("SELECT Status, Error FROM Applications")
    assert row["Status"] == "failed" and "не доставлено" in row["Error"]


def test_wrong_password_is_reported(sent, monkeypatch):
    monkeypatch.setattr(config, "SMTP_PASSWORD", "wrong")
    assert inbox.check() == 0
    assert "Не удалось войти" in inbox.state["error"]


def test_wrong_password_is_reported_before_first_letter(sent, monkeypatch):
    db.execute("UPDATE Applications SET Status = 'ready', SentAt = NULL")
    inbox.check()
    assert inbox.state["error"] == ""
    monkeypatch.setattr(config, "SMTP_PASSWORD", "wrong")
    inbox.check()
    assert "Не удалось войти" in inbox.state["error"]


def test_no_connection_is_reported(sent, monkeypatch):
    def fail(*_, **__):
        raise OSError("no network")

    monkeypatch.setattr(imaplib, "IMAP4_SSL", fail)
    assert inbox.check() == 0
    assert "недоступен" in inbox.state["error"]


def test_mailbox_is_checked_every_15_minutes(monkeypatch):
    now = datetime(2026, 12, 19, 10)
    monkeypatch.setitem(inbox.state, "tried_at", None)
    monkeypatch.setattr(config, "SMTP_USER", "")
    assert not inbox.is_due(now)
    monkeypatch.setattr(config, "SMTP_USER", "me@example.com")
    monkeypatch.setattr(config, "SMTP_PASSWORD", "test")
    assert inbox.is_due(now)
    assert not inbox.is_due(now + timedelta(minutes=14))
    assert inbox.is_due(now + timedelta(minutes=15))
