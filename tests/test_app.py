import pytest
from fastapi.testclient import TestClient

from offer_checker import applications, config, db, inbox, mailer, main, pipeline
from offer_checker.sources.base import Source

HEADERS = {"X-Offer-Checker": "1"}


@pytest.fixture
def client(database, files, monkeypatch, vacancy):
    class FakeSource(Source):
        code = "jobsearch"

        def fetch(self, client, known):
            for item in (
                vacancy(apply_email="hr@example.com"),
                vacancy(external_id="2", title="Junior .NET Developer", description="C#, SQL, Docker and Azure for our team."),
                vacancy(external_id="3", title="Java Developer"),
            ):
                self.take(item.external_id)
                yield item.external_id if item.external_id in known else item

    class BrokenSource(Source):
        code = "boss"

        def fetch(self, client, known):
            raise RuntimeError("site is down")

    monkeypatch.setattr(pipeline, "ALL_SOURCES", [FakeSource, BrokenSource])
    monkeypatch.setattr(applications, "convert_to_pdf", lambda source, target: target.write_bytes(b"%PDF-1.4"))
    monkeypatch.setattr(pipeline, "is_due", lambda now: False)
    monkeypatch.setattr(inbox, "is_due", lambda now: False)
    with TestClient(main.app, headers=HEADERS) as test_client:
        pipeline.start(background=False)
        yield test_client


def first(client, view):
    return client.get(f"/api/vacancies?view={view}").json()["items"][0]


def test_run_fills_report_and_repeats_cleanly(client):
    counts = {"ready": 1, "near": 1, "sent": 0, "replies": 0, "skipped": 0, "rejected": 1}
    assert client.get("/api/summary").json()["counts"] == counts
    pipeline.start(background=False)
    assert client.get("/api/summary").json()["counts"] == counts
    stats = client.get("/api/stats").json()
    sources = {source["Code"]: source for source in stats["sources"]}
    assert (sources["jobsearch"]["Relevant"], sources["jobsearch"]["Suitable"], sources["jobsearch"]["Matches"]) == (3, 2, 1)
    assert "site is down" in sources["boss"]["LastError"]
    assert [run["NewCount"] for run in stats["runs"]] == [0, 3]
    assert [run["Matched"] for run in stats["runs"]] == [0, 2]


def test_send_once(client, monkeypatch):
    sent = []
    item = first(client, "ready")
    path = f"/api/applications/{item['ApplicationId']}/send"
    assert client.post(path).status_code == 409
    monkeypatch.setattr(config, "SMTP_USER", "me@example.com")
    monkeypatch.setattr(config, "SMTP_PASSWORD", "test")
    monkeypatch.setattr(mailer, "send", sent.append)
    assert client.post(path).status_code == 200
    assert client.post(path).status_code == 409
    assert len(sent) == 1
    assert sent[0]["To"] == "hr@example.com"
    assert [part.get_content_type() for part in sent[0].iter_attachments()] == ["application/pdf"]
    assert first(client, "sent")["Status"] == "sent"


def test_failed_send_can_be_repeated(client, monkeypatch):
    def fail(message):
        raise OSError("no network")

    monkeypatch.setattr(config, "SMTP_USER", "me@example.com")
    monkeypatch.setattr(config, "SMTP_PASSWORD", "test")
    monkeypatch.setattr(mailer, "send", fail)
    path = f"/api/applications/{first(client, 'ready')['ApplicationId']}/send"
    assert client.post(path).status_code == 409
    assert first(client, "ready")["Status"] == "failed"
    monkeypatch.setattr(mailer, "send", lambda message: None)
    assert client.post(path).status_code == 200


def test_auto_send_respects_limit(client, monkeypatch):
    sent = []
    monkeypatch.setattr(config, "SMTP_USER", "me@example.com")
    monkeypatch.setattr(config, "SMTP_PASSWORD", "test")
    monkeypatch.setattr(mailer, "send", sent.append)
    applications.auto_send(0)
    assert not sent
    applications.auto_send(5)
    assert len(sent) == 1


def test_edit_status_and_outcome(client):
    item = first(client, "near")
    application_id = client.post(f"/api/vacancies/{item['Id']}/prepare").json()["id"]
    change = {"to_email": "wrong", "subject": "Hello", "letter": "Text"}
    assert client.put(f"/api/applications/{application_id}", json=change).status_code == 409
    change["to_email"] = "jobs@example.com"
    assert client.put(f"/api/applications/{application_id}", json=change).status_code == 200
    assert client.post(f"/api/applications/{application_id}/outcome", json={"outcome": "offer"}).status_code == 409
    assert client.post(f"/api/applications/{application_id}/status", json={"status": "sent"}).status_code == 200
    assert client.post(f"/api/applications/{application_id}/outcome", json={"outcome": "offer"}).status_code == 200
    assert client.put(f"/api/applications/{application_id}", json=change).status_code == 409
    assert client.get(f"/api/applications/{application_id}/resume.pdf").content.startswith(b"%PDF")
    assert client.get(f"/api/applications/{application_id}/resume.exe").status_code == 404


def test_settings_rescore(client):
    settings = client.get("/api/settings").json()
    assert client.put("/api/settings", json={**settings, "min_match": 500}).status_code == 422
    assert client.put("/api/settings", json={**settings, "min_match": 50}).json() == {"ok": True, "preparing": 1}
    assert client.get("/api/summary").json()["counts"]["ready"] == 2


def test_requests_from_other_sites_are_refused(client):
    assert client.post("/api/run", headers={"X-Offer-Checker": "0"}).status_code == 403
    assert client.get("/api/summary", headers={"Host": "evil.example"}).status_code == 400


def test_duplicates_are_hidden(client, vacancy):
    settings = db.settings()
    source_id = db.query_one("SELECT Id FROM Sources WHERE Code = 'hellojob'")["Id"]
    with db.connect() as connection:
        assert pipeline.save_vacancy(connection, source_id, vacancy(external_id="copy"), settings)
    pipeline.refresh()
    assert db.query_one("SELECT Decision FROM Vacancies WHERE ExternalId = 'copy'")["Decision"] == "duplicate"


def test_form_data_finds_the_prepared_application(client, files, monkeypatch):
    (files / "profile.json").write_text('{"first_name": "Aysel"}', encoding="utf-8")
    monkeypatch.setattr(config, "PRIVATE_DIR", files)
    item = first(client, "ready")
    page = "https://jobs.glorri.az/vacancies/acme/acme-c-developer-123"
    db.execute("UPDATE Vacancies SET ApplyUrl = ? WHERE Id = ?", f"{page}?source=JobSearch", item["Id"])
    response = client.get("/api/form-data", params={"url": f"{page}/apply?source=JobSearch"})
    data = response.json()
    assert data["application"]["id"] == item["ApplicationId"]
    assert data["application"]["file"].endswith(".pdf")
    assert data["fields"]["name.first"] == "Aysel" and data["fields"]["coverLetter"]
    assert response.headers["cache-control"] == "no-store"
    other = client.get("/api/form-data", params={"url": f"{page}4/apply"}).json()
    assert other["application"] is None and "coverLetter" not in other["fields"]


def test_form_data_is_closed_to_websites(client):
    response = client.get("/api/form-data", headers={"X-Offer-Checker": "", "Origin": "https://example.com"})
    assert response.status_code == 403
    assert "access-control-allow-origin" not in response.headers


def test_profile_status_has_no_personal_data(client, files, monkeypatch):
    monkeypatch.setattr(config, "PRIVATE_DIR", files)
    assert client.get("/api/form-data").status_code == 409
    (files / "profile.json").write_text('{"first_name": "Aysel", "fin_code": "SECRET1"}', encoding="utf-8")
    answer = client.get("/api/profile")
    assert "SECRET1" not in answer.text and "Aysel" not in answer.text
    assert "FİN-код" not in answer.json()["empty"]
