from datetime import datetime, timedelta

import pytest

from offer_checker.scoring import analyze, level_of, place_of, requested_subject, required_years


def test_local_internship_matches(vacancy):
    result = analyze(vacancy())
    assert result.decision == "match"
    assert result.place == "home"
    assert 1 <= result.chance <= 60


def test_junior_is_near_until_enabled(vacancy):
    junior = vacancy(title="Junior .NET Developer")
    assert analyze(junior).decision == "near"
    assert analyze(junior, include_junior=True).decision == "match"


@pytest.mark.parametrize("changes", [
    {"title": "Senior .NET Developer"},
    {"title": "Frontend Developer Intern"},
    {"title": "Marketing Intern", "description": "Work with our software team."},
    {"title": "Software Developer Intern", "country": "", "location": "Berlin, Germany"},
    {"title": ".NET Developer", "description": "C# and 5+ years of experience required."},
    {"expires_at": datetime.now() - timedelta(days=1)},
])
def test_rejected(vacancy, changes):
    result = analyze(vacancy(**changes))
    assert result.decision == "reject"
    assert result.chance == 0


@pytest.mark.parametrize("text, expected", [
    ("Relocation support: housing and flights.", "relocation"),
    ("Visa sponsorship and other immigration support are not available for this position.", "closed"),
    ("We do not offer relocation assistance.", "closed"),
    ("Must be legally authorized to work in the U.S. Relocation assistance for US residents.", "closed"),
])
def test_relocation(vacancy, text, expected):
    assert place_of(vacancy(country="", location="Dublin", description=text)) == expected


@pytest.mark.parametrize("location, expected", [
    ("", "remote"), ("Worldwide", "remote"), ("EMEA", "remote"), ("United States", "closed"), ("Baku", "home"),
])
def test_remote_regions(vacancy, location, expected):
    assert place_of(vacancy(country="", location=location, is_remote=True, description="")) == expected


def test_years():
    assert required_years("At least 3 years of experience with .NET") == 3
    assert required_years("Ən azı 1 il iş təcrübəsi") == 1
    assert required_years("Our company is 20 years old") == 0


def test_levels(vacancy):
    assert level_of(vacancy(title="Təcrübəçi proqramçı")) == "intern"
    assert level_of(vacancy(title=".NET Developer")) == "open"


def test_requested_subject():
    assert requested_subject("CV-lərini “Mühəndis-proqramlaşdırıcı” başlığı ilə göndərin") == "Mühəndis-proqramlaşdırıcı"
    assert requested_subject("CV-lərini mövzu hissəsində ”C# proqramçı” qeyd etməklə") == "C# proqramçı"
    assert requested_subject("mücərrəd mövzularla əlaqəli əsas mətnlər") == ""
