import json

import pytest
from fastapi.testclient import TestClient

from offer_checker import applications, config, db, inbox, main, pipeline


@pytest.fixture
def client(database, files, monkeypatch, vacancy):
    monkeypatch.setattr(applications, "convert_to_pdf", lambda source, target: target.write_bytes(b"%PDF-1.4"))
    monkeypatch.setattr(pipeline, "is_due", lambda now: False)
    monkeypatch.setattr(inbox, "is_due", lambda now: False)
    source_id = db.query_one("SELECT Id FROM Sources WHERE Code = 'jobsearch'")["Id"]
    junior = vacancy(external_id="2", title="Junior .NET Developer", description="C#, SQL, Docker and Azure for our team.")
    with db.connect() as connection:
        for item in (vacancy(apply_email="hr@example.com"), junior):
            pipeline.save_vacancy(connection, source_id, item, db.settings())
    pipeline.refresh()
    with TestClient(main.app, headers={"X-Offer-Checker": "1"}) as test_client:
        yield test_client


def items(client, query):
    return client.get(f"/api/vacancies?{query}").json()["items"]


@pytest.mark.parametrize("query, count", [
    ("view=near", 1),
    ("view=near&search=junior", 1),
    ("view=near&search=100%25", 0),
    ("view=near&source=jobsearch", 1),
    ("view=near&source=boss", 0),
    ("view=near&offset=50", 0),
])
def test_list_filters(client, query, count):
    assert len(items(client, query)) == count


def test_unknown_addresses(client):
    assert client.get("/api/vacancies?view=unknown").status_code == 404
    assert client.get("/api/vacancies/0").status_code == 404
    assert client.get("/api/applications/0/resume.pdf").status_code == 404


def test_vacancy_page(client):
    page = client.get(f"/api/vacancies/{items(client, 'view=ready')[0]['Id']}").json()
    assert page["vacancy"]["Analysis"]["decision"] == "match"
    assert isinstance(page["application"]["Changes"], list)
    assert page["replies"] == []


def test_source_can_be_turned_off(client):
    assert client.post("/api/sources/boss", json={"enabled": False}).status_code == 200
    assert not db.query_one("SELECT IsEnabled FROM Sources WHERE Code = 'boss'")["IsEnabled"]
    assert client.post("/api/sources/unknown", json={"enabled": False}).status_code == 404


def test_second_check_is_refused(client, monkeypatch):
    answers = [True, False]
    monkeypatch.setattr(pipeline, "start", lambda: answers.pop(0))
    assert client.post("/api/run").status_code == 200
    assert client.post("/api/run").status_code == 409


def test_mailbox_button(client, monkeypatch):
    assert client.post("/api/inbox/check").status_code == 409
    monkeypatch.setattr(config, "SMTP_USER", "me@example.com")
    monkeypatch.setattr(config, "SMTP_PASSWORD", "test")
    monkeypatch.setattr(inbox, "check", lambda: 2)
    monkeypatch.setitem(inbox.state, "error", "")
    assert client.post("/api/inbox/check").json() == {"added": 2}
    monkeypatch.setitem(inbox.state, "error", "no access")
    assert client.post("/api/inbox/check").status_code == 502


def test_wrong_changes_are_refused(client):
    path = f"/api/applications/{items(client, 'view=ready')[0]['ApplicationId']}"
    assert client.post(f"{path}/status", json={"status": "sending"}).status_code == 409
    assert client.post(f"{path}/status", json={"status": "ready"}).status_code == 409
    assert client.post(f"{path}/outcome", json={"outcome": "hired"}).status_code == 409
    assert client.put(path, json={"to_email": "", "subject": " ", "letter": "Text"}).status_code == 409


def test_skipped_application_can_be_returned(client):
    path = f"/api/applications/{items(client, 'view=ready')[0]['ApplicationId']}/status"
    client.post(path, json={"status": "skipped"})
    assert len(items(client, "view=skipped")) == 1
    client.post(path, json={"status": "ready"})
    assert len(items(client, "view=ready")) == 1


def test_subject_cannot_add_headers(client):
    item = items(client, "view=ready")[0]
    change = {"to_email": "", "subject": "Hello\r\nBcc: other@example.com", "letter": "Text"}
    assert client.put(f"/api/applications/{item['ApplicationId']}", json=change).status_code == 200
    application = client.get(f"/api/vacancies/{item['Id']}").json()["application"]
    assert (application["Subject"], application["Method"]) == ("Hello Bcc: other@example.com", "form")


def test_page_and_protection_headers(client):
    page = client.get("/")
    assert "Offer Checker" in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff"


def test_analysis_is_stored_as_json(client):
    stored = json.loads(db.query_one("SELECT TOP 1 Analysis FROM Vacancies ORDER BY Id")["Analysis"])
    assert {"decision", "score", "chance", "breakdown"} <= stored.keys()


def test_saving_other_settings_does_not_touch_vacancies(client, monkeypatch):
    def fail(*_):
        raise AssertionError("vacancies must stay as they are")

    monkeypatch.setattr(pipeline, "analyze", fail)
    monkeypatch.setattr(pipeline, "change_threshold", fail)
    settings = client.get("/api/settings").json()
    assert client.put("/api/settings", json={**settings, "daily_limit": 22}).json() == {"ok": True, "preparing": 0}
    assert client.get("/api/settings").json()["daily_limit"] == 22


def test_threshold_moves_vacancies_without_reading_them_again(client, monkeypatch):
    monkeypatch.setattr(pipeline, "analyze", lambda *_: pytest.fail("vacancies must not be scored again"))
    settings = client.get("/api/settings").json()
    assert client.put("/api/settings", json={**settings, "min_match": 50}).json()["preparing"] == 1
    assert len(items(client, "view=ready")) == 2
    client.put("/api/settings", json={**settings, "min_match": 100})
    assert db.query_one("SELECT Decision FROM Vacancies WHERE ExternalId = '2'")["Decision"] == "near"
