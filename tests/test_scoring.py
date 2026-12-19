from datetime import datetime, timedelta

import pytest

from offer_checker.scoring import analyze, level_of, place_of, requested_subject, required_years


def test_local_internship_matches(vacancy):
    result = analyze(vacancy())
    assert result.decision == "match"
    assert result.place == "home"
    assert 1 <= result.chance <= 60


REACT = "React, TypeScript, JavaScript, Node.js, PostgreSQL, Git and REST API for our team."


def test_any_position_with_dotnet_matches_by_requirements(vacancy):
    react = vacancy(title="React Developer", description=f"You will work with C# and {REACT}")
    assert (analyze(react).decision, analyze(react).score) == ("match", 100)
    harder = vacancy(title="React Developer", description=f"C#, {REACT} Docker, AWS, Kafka and 2 years of experience.")
    assert analyze(harder).score < 75
    assert analyze(harder).decision == "near"
    assert analyze(harder, min_match=50).decision == "match"


@pytest.mark.parametrize("title", ["React Developer", "Software Engineer Intern", "Full-Stack Developer"])
def test_dotnet_is_required(vacancy, title):
    result = analyze(vacancy(title=title, description=f"You will work with {REACT}"), min_match=50)
    assert (result.decision, result.score) == ("reject", 100)
    assert result.cons[0] == "В вакансии нет C# или .NET"


@pytest.mark.parametrize("name", ["C#", ".NET 8", "ASP.NET Core", "Entity Framework", "dotnet"])
def test_dotnet_names(vacancy, name):
    item = vacancy(title="Software Engineer Intern", description=f"Our team works with {name} and SQL.")
    assert analyze(item).decision == "match"


def test_threshold(vacancy):
    item = vacancy(title="Junior .NET Developer", description="For our team: C#, .NET, SQL, Docker")
    assert analyze(item).score == 75
    assert analyze(item, 75).decision == "match"
    assert analyze(item, 80).decision == "near"


def test_short_posting_is_not_matched_automatically(vacancy):
    assert analyze(vacancy(title=".NET Developer", description="Join our team.")).decision == "near"


def test_level_implies_experience(vacancy):
    text = f"You will work with {REACT}"
    assert analyze(vacancy(title="Senior React Developer", description=text)).breakdown["Годы опыта"] == 4
    assert analyze(vacancy(title="Middle React Developer", description=text)).breakdown["Годы опыта"] == 2


def test_everyday_words_are_not_skills(vacancy):
    result = analyze(vacancy(title="Developer", description="React to changes with the rest of the team and go further."))
    assert result.matched_skills == [] and result.missing_skills == []


@pytest.mark.parametrize("changes", [
    {"title": "Java Developer", "description": REACT},
    {"title": "Accountant", "description": "We use C#, SQL, Git and REST in our software."},
    {"title": "Software Developer Intern", "country": "", "location": "Berlin, Germany"},
    {"description": f"C# {REACT} US security clearance required."},
    {"expires_at": datetime.now() - timedelta(days=1)},
])
def test_rejected(vacancy, changes):
    result = analyze(vacancy(**changes))
    assert result.decision == "reject"
    assert result.chance == 0


def test_domestic_relocation_in_the_us_is_closed(vacancy):
    us = vacancy(country="", location="New York, NY", description="Relocation assistance is provided.")
    assert place_of(us) == "closed"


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


@pytest.mark.parametrize("changes, reason", [
    ({"description": "C#, SQL, Git, Docker. Fluent German is required for this role."}, "Нужен свободный немецкий"),
    ({"description": "C#, SQL, Git, REST. US citizens only, security clearance required."}, "Только для граждан"),
])
def test_blocker_is_the_first_reason(vacancy, changes, reason):
    result = analyze(vacancy(**changes))
    assert result.decision == "reject"
    assert result.cons[0].startswith(reason)


def test_english_c1_lowers_the_match(vacancy):
    text = "We need C#, ASP.NET Web API, SQL and Git for our team."
    plain, strict = analyze(vacancy(description=text)), analyze(vacancy(description=f"{text} English level C1."))
    assert strict.breakdown["Английский C1"] == 1
    assert strict.score < plain.score


def test_request_for_a_subject_is_shown(vacancy):
    result = analyze(vacancy(description="C#, SQL, Git, REST. Please write the position in the subject line."))
    assert any("особую тему" in reason for reason in result.cons)


@pytest.mark.parametrize("title", [
    "Junior QA Engineer", "QA Automation Engineer (.NET)", "Software Engineer in Test", "SDET, C#", "Software Tester",
    "Quality Assurance Intern", "Software Quality Engineer", "Test Automation Engineer", "Software Test Engineer",
    "Python Developer & Tester", "QA mühəndis - təcrübəçi", "Тестировщик ПО", "Инженер по тестированию C#",
])
def test_testing_jobs_are_rejected(vacancy, title):
    result = analyze(vacancy(title=title))
    assert result.decision == "reject"
    assert any(reason.startswith("QA и тестирование") for reason in result.cons)


@pytest.mark.parametrize("title", ["C# Backend Developer Intern", "Latest .NET Developer Intern", "C# Intern, Contest Team"])
def test_other_jobs_are_not_taken_for_testing(vacancy, title):
    assert analyze(vacancy(title=title, description="C#, SQL and Git. You will write unit tests with our QA team.")).decision == "match"
