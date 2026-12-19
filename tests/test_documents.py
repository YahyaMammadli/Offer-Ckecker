from docx import Document

from offer_checker.documents import tailor_resume
from offer_checker.letters import letter_language, resume_language, short_title, write_letter
from offer_checker.scoring import analyze


def test_resume_is_tailored_without_new_skills(files, vacancy):
    target = files / "result.docx"
    tailor_resume("en", "C# Intern", "Acme", analyze(vacancy()), target)
    texts = [paragraph.text for paragraph in Document(target).paragraphs]
    assert texts[1].startswith(".NET Back-End Developer Intern")
    assert texts[3].startswith("Motivated developer. Applying for the C# Intern role at Acme")
    assert texts.index("Back-End: ASP.NET, C#") < texts.index("Front-End: React")
    assert texts.index("Venue Catalog | GitHub") < texts.index("Finance Tracker | GitHub")
    assert texts[texts.index("Venue Catalog | GitHub") + 1] == "ASP.NET Core Web API in C#"
    assert len(texts) == 14


def test_resume_for_another_field(files, vacancy):
    item = vacancy(title="React Developer", description="We need React, TypeScript and Node.js for our team.")
    target = files / "react.docx"
    tailor_resume("en", "React Developer", "Acme", analyze(item), target)
    texts = [paragraph.text for paragraph in Document(target).paragraphs]
    assert texts[1] == "Full-Stack Developer | React, TypeScript, Node.js"
    assert texts.index("Finance Tracker | GitHub") < texts.index("Venue Catalog | GitHub")


def test_languages(vacancy):
    home_english = analyze(vacancy())
    assert (resume_language(home_english), letter_language(home_english)) == ("en", "az")
    home_azeri = analyze(vacancy(description="Şirkətimizə C# üzrə təcrübəçi tələb olunur. İş üçün SQL və Git bilikləri lazımdır."))
    assert (resume_language(home_azeri), letter_language(home_azeri)) == ("az", "az")
    abroad = analyze(vacancy(country="", location="Dublin", description="C# internship for our team. Relocation support: housing."))
    assert (resume_language(abroad), letter_language(abroad)) == ("en", "en")


def test_letter(files, vacancy):
    analysis = analyze(vacancy())
    subject, letter = write_letter("en", "C# Intern", "Acme", analysis)
    assert subject == "Application for C# Intern – Your Name"
    assert "position at Acme" in letter
    assert "{" not in letter
    _, without_company = write_letter("en", "C# Intern", "", analysis)
    assert "position." in without_company


def test_short_title():
    assert short_title("2027 - Summer Software Engineer Intern, Dublin") == "Summer Software Engineer Intern, Dublin"
    assert short_title("C# Developer - Department of something") == "C# Developer"
