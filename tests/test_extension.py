import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).parent
EXTENSION = TESTS.parent / "extension"
BROWSERS = [
    shutil.which("google-chrome"), shutil.which("chromium"),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    browser = next((path for path in BROWSERS if path and Path(path).exists()), None)
    if not browser:
        if os.environ.get("CI"):
            raise RuntimeError("Chrome is not available")
        pytest.skip("Chrome is not available")
    page = subprocess.run(
        [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--virtual-time-budget=60000",
         f"--user-data-dir={tmp_path_factory.mktemp('browser')}", "--dump-dom", (TESTS / "form.html").as_uri()],
        capture_output=True, timeout=120,
    ).stdout.decode("utf-8")
    return json.loads(html.unescape(re.search(r'<pre id="result">(.+?)</pre>', page, re.S).group(1)))


def test_fields_lists_and_dates(result):
    values = result["values"]
    assert values["name.first"] == "Aysel"
    assert (values["country"], values["birthCityId"], values["gender"]) == ("AZ", "78", "1")
    assert values["phoneNumber"] == "501234567"
    assert values["dateOfBirth"] == "2001-03-05"
    assert values["coverLetter"] == "Salam,\n\nhello"


def test_own_text_is_kept(result):
    assert result["values"]["name.last"] == "Mine"
    assert result["again"] == 0


def test_rows_are_added(result):
    values = result["values"]
    assert [values[f"languageSkills.{index}.language"] for index in (0, 1)] == ["az", "en"]
    assert values["languageSkills.1.speaking"] == "intermediate"
    assert values["educations.0.isCurrent"] is True


def test_answers(result):
    assert result["values"]["questions.0.answer"] == "no"
    assert result["values"]["questions.2.answer"] == "0"
    assert result["office"] == [True, False]


def test_resume_is_attached(result):
    assert result["before"] is True and result["attached"] is True
    assert result["values"]["resume"] == "cv.pdf:4"


def test_consent_and_sending_stay_with_the_person(result):
    assert result["clicks"] == 0
    assert result["values"]["isGDPRAccepted"] is False
    assert result["missing"] == ["Ata adı", "FİN kod", "2. Müraciət etmisiniz?", "Razıyam"]


def test_manifest_files_and_hosts():
    manifest = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
    files = [name for script in manifest["content_scripts"] for name in script["js"]] + [manifest["background"]["service_worker"]]
    assert all((EXTENSION / name).is_file() for name in files)
    assert manifest["host_permissions"] == ["http://localhost:8600/*"]
    assert "permissions" not in manifest
