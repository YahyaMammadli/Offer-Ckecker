import sys
import threading
from datetime import datetime

import pytest

from offer_checker import __main__ as program
from offer_checker import applications, config, db, inbox, pipeline
from offer_checker.sources.base import Source


@pytest.fixture
def stored(database, files, monkeypatch, vacancy):
    monkeypatch.setattr(applications, "convert_to_pdf", lambda source, target: target.write_bytes(b"%PDF-1.4"))
    source_id = db.query_one("SELECT Id FROM Sources WHERE Code = 'jobsearch'")["Id"]
    with db.connect() as connection:
        pipeline.save_vacancy(connection, source_id, vacancy(apply_email="hr@example.com"), db.settings())
    return db.query_one("SELECT * FROM Vacancies")


def test_daily_check_starts_once_after_the_hour(database):
    db.save_settings({"run_hour": 9})
    today = datetime.now()
    assert not pipeline.is_due(today.replace(hour=8, minute=59))
    assert pipeline.is_due(today.replace(hour=9, minute=0))
    db.execute("INSERT INTO Runs (Status, StartedAt) VALUES ('done', DATEADD(day, -1, SYSDATETIME()))")
    db.execute("INSERT INTO Runs (Status) VALUES ('interrupted')")
    assert pipeline.is_due(today.replace(hour=23))
    db.execute("INSERT INTO Runs (Status) VALUES ('done')")
    assert not pipeline.is_due(today.replace(hour=23))


def test_recover_after_a_crash(stored):
    applications.prepare(stored["Id"])
    db.execute("UPDATE Applications SET Status = 'sending'")
    db.execute("INSERT INTO Runs (Status) VALUES ('running')")
    pipeline.recover()
    application = db.query_one("SELECT Status, Error FROM Applications")
    assert application["Status"] == "failed" and "Отправленные" in application["Error"]
    assert db.query_one("SELECT Status FROM Runs")["Status"] == "interrupted"


def test_only_one_check_at_a_time(database, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def execute(run_id):
        started.set()
        release.wait(10)

    monkeypatch.setattr(pipeline, "execute", execute)
    assert pipeline.start()
    worker = next(thread for thread in threading.enumerate() if thread.name == "offer-checker-run")
    assert started.wait(10)
    assert pipeline.is_running()
    assert not pipeline.start()
    release.set()
    worker.join(10)
    assert not pipeline.is_running()


def test_failed_check_is_reported(database, monkeypatch):
    def fail():
        raise RuntimeError("database is full")

    monkeypatch.setattr(pipeline, "ALL_SOURCES", [])
    monkeypatch.setattr(pipeline, "refresh", fail)
    pipeline.start(background=False)
    run = db.query_one("SELECT Status, Error, FinishedAt FROM Runs")
    assert (run["Status"], run["Error"]) == ("failed", "database is full")
    assert run["FinishedAt"]
    assert not pipeline.is_running()


def test_disabled_source_is_not_checked(database, monkeypatch):
    checked = []

    def source(name):
        class FakeSource(Source):
            code = name

            def fetch(self, client, known):
                checked.append(name)
                self.warnings.append("page changed")
                return []

        return FakeSource

    monkeypatch.setattr(pipeline, "ALL_SOURCES", [source("jobsearch"), source("boss")])
    db.execute("UPDATE Sources SET IsEnabled = 0 WHERE Code = 'boss'")
    pipeline.start(background=False)
    assert checked == ["jobsearch"]
    assert [row["Error"] for row in db.query("SELECT Error FROM RunSources")] == ["page changed"]


@pytest.mark.parametrize("enabled, expected", [(0, []), (1, [10])])
def test_letters_go_out_only_when_automatic_sending_is_on(database, monkeypatch, enabled, expected):
    limits = []
    monkeypatch.setattr(pipeline, "ALL_SOURCES", [])
    monkeypatch.setattr(applications, "auto_send", limits.append)
    db.save_settings({"auto_send": enabled})
    pipeline.start(background=False)
    assert limits == expected


def test_resume_error_does_not_stop_the_check(stored, monkeypatch):
    def fail(source, target):
        raise RuntimeError("Word is closed")

    monkeypatch.setattr(applications, "convert_to_pdf", fail)
    assert pipeline.prepare_matches() == ["C# Backend Developer Intern: Word is closed"]
    assert db.query("SELECT Id FROM Applications") == []


def test_known_vacancy_is_not_added_again(stored, vacancy):
    with db.connect() as connection:
        assert not pipeline.save_vacancy(connection, stored["SourceId"], vacancy(title="New title"), db.settings())
    assert [row["Title"] for row in db.query("SELECT Title FROM Vacancies")] == [stored["Title"]]


def test_prepare_twice_makes_one_application(stored):
    assert applications.prepare(stored["Id"]) == applications.prepare(stored["Id"])
    with pytest.raises(applications.ActionError):
        applications.prepare(0)


def test_auto_send_marks_failed_letters(stored, monkeypatch):
    def fail(message):
        raise OSError("no network")

    applications.prepare(stored["Id"])
    monkeypatch.setattr(applications.mailer, "send", fail)
    applications.auto_send(5)
    assert db.query_one("SELECT Status FROM Applications")["Status"] == "ready"
    monkeypatch.setattr(config, "SMTP_USER", "me@example.com")
    monkeypatch.setattr(config, "SMTP_PASSWORD", "test")
    applications.auto_send(5)
    application = db.query_one("SELECT Status, Error, SentAt FROM Applications")
    assert application == {"Status": "failed", "Error": "no network", "SentAt": None}


def test_transaction_is_rolled_back(database):
    with pytest.raises(RuntimeError):
        with db.connect() as connection:
            connection.execute("INSERT INTO Runs (Status) VALUES ('done')")
            raise RuntimeError
    assert db.query("SELECT Id FROM Runs") == []


def test_once_checks_sites_then_mail(monkeypatch):
    steps = []
    monkeypatch.setattr(sys, "argv", ["offer_checker", "--once"])
    monkeypatch.setattr(db, "initialize", lambda sources: steps.append("database"))
    monkeypatch.setattr(pipeline, "recover", lambda: steps.append("recover"))
    monkeypatch.setattr(pipeline, "start", lambda background: steps.append(("sites", background)))
    monkeypatch.setattr(inbox, "check", lambda: steps.append("mail"))
    program.main()
    assert steps == ["database", "recover", ("sites", False), "mail"]


@pytest.mark.parametrize("running, servers", [(True, 0), (False, 1)])
def test_second_start_only_opens_the_page(monkeypatch, running, servers):
    opened, started = [], []
    monkeypatch.setattr(sys, "argv", ["offer_checker", "--open"])
    monkeypatch.setattr(program, "already_running", lambda: running)
    monkeypatch.setattr(program.webbrowser, "open", opened.append)
    monkeypatch.setattr(program.uvicorn, "run", lambda app, **options: started.append(options["host"]))
    program.main()
    assert opened == [program.ADDRESS]
    assert started == ["127.0.0.1"] * servers
