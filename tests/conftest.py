import os

os.environ["DB_NAME"] = "OfferCheckerTest"
os.environ["SMTP_USER"] = ""
os.environ["SMTP_PASSWORD"] = ""

import pytest
from docx import Document

from offer_checker import config, db
from offer_checker.models import Vacancy
from offer_checker.sources import ALL_SOURCES


def make_vacancy(**changes) -> Vacancy:
    values = {
        "source": "jobsearch",
        "external_id": "1",
        "url": "https://example.com/1",
        "title": "C# Backend Developer Intern",
        "company": "Acme",
        "location": "Bakı",
        "country": "AZ",
        "description": "We are looking for an intern with C#, ASP.NET Web API, SQL and Git. You will work with our team.",
    }
    return Vacancy(**{**values, **changes})


@pytest.fixture
def vacancy():
    return make_vacancy


@pytest.fixture
def files(tmp_path, monkeypatch):
    document = Document()
    for text, style in [
        ("YOUR NAME", None), (".NET Developer | Full-Stack Developer", None), ("Summary", None),
        ("Motivated developer. Seeking an internship to grow.", None), ("Skills", None),
        ("Front-End: React", "List Bullet"), ("Back-End: ASP.NET, C#", "List Bullet"), ("Projects", None),
        ("Finance Tracker | GitHub", None), ("React and Node.js app", "List Bullet"),
        ("Venue Catalog | GitHub", None), ("ASP.NET Core Web API in C#", "List Bullet"), ("Education", None),
        ("Some academy", None),
    ]:
        document.add_paragraph(text, style=style)
    for bullet in document.paragraphs:
        if bullet.style.name == "List Bullet":
            bullet._p.get_or_add_pPr().get_or_add_numPr()
    source = tmp_path / "cv.docx"
    document.save(source)
    monkeypatch.setattr(config, "CV_FILES", {"en": source, "az": source})
    monkeypatch.setattr(config, "PRIVATE_DIR", tmp_path / "none")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "output")
    return tmp_path


@pytest.fixture
def database():
    try:
        db.initialize(ALL_SOURCES)
    except Exception as error:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"SQL Server is not available: {error}")
    for table in ("Replies", "Applications", "RunSources", "Vacancies", "Runs", "Settings", "Sources"):
        db.execute(f"DELETE FROM {table}")
    db.initialize(ALL_SOURCES)
