from datetime import datetime

import pytest

from offer_checker.text import find_email, language_of, parse_date, plain, safe_url


def test_plain_turns_html_into_lines():
    page = "<h2>Tasks</h2><ul><li>Write&nbsp;C#</li><li>Test</li></ul><script>bad()</script><p>Apply   now</p>"
    assert plain(page) == "Tasks\n• Write C#\n• Test\nApply now"


def test_plain_unescapes_html_stored_as_text():
    assert plain("&lt;p&gt;Hello&lt;/p&gt;&lt;p&gt;World&lt;/p&gt;") == "Hello\nWorld"


@pytest.mark.parametrize("value", [None, ""])
def test_plain_accepts_nothing(value):
    assert plain(value) == ""


@pytest.mark.parametrize("text, expected", [
    ("Send your CV to hr@acme.az.", "hr@acme.az"),
    ("Questions: office@acme.az. Send your resume to jobs@acme.az", "jobs@acme.az"),
    ("CV-nizi info@acme.az ünvanına göndərin", "info@acme.az"),
    ("Apply here. Accommodations: accommodations@acme.com, privacy@acme.com", ""),
    ("Our founder anna@acme.com started in 2010", ""),
    ("No address here", ""),
])
def test_find_email(text, expected):
    assert find_email(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("We are looking for a developer to join our team and work with you", "en"),
    ("Şirkətə proqramçı tələb olunur. Namizəd üçün iş təcrübəsi və bilik vacibdir", "az"),
    ("Мы ищем разработчика в нашу команду", "ru"),
    ("Ми шукаємо розробника, який має досвід і вміє працювати в команді, її розвиток і підтримка", "uk"),
    ("Wir suchen für das Team eine Person, die mit uns und der Technik arbeitet", "de"),
    ("Nous cherchons une personne pour notre équipe avec vous dans les projets", "fr"),
    ("Buscamos una persona para los proyectos que trabaje con nuestro equipo", "es"),
    ("", "en"),
])
def test_language_of(text, expected):
    assert language_of(text) == expected


@pytest.mark.parametrize("value, expected", [
    (None, None),
    ("", None),
    ("soon", None),
    (1_700_000_000, datetime(2023, 11, 14, 22, 13, 20)),
    (1_700_000_000_000, datetime(2023, 11, 14, 22, 13, 20)),
    ("1700000000", datetime(2023, 11, 14, 22, 13, 20)),
    ("2026-12-19", datetime(2026, 12, 19)),
    ("2026-12-19T10:00:00Z", datetime(2026, 12, 19, 10)),
    ("2026-12-19T10:00:00.123+04:00", datetime(2026, 12, 19, 6)),
    ("Sat, 19 Dec 2026 10:00:00 +0000", datetime(2026, 12, 19, 10)),
])
def test_parse_date(value, expected):
    assert parse_date(value) == expected


@pytest.mark.parametrize("value, expected", [
    (" https://example.com/job ", "https://example.com/job"),
    ("javascript:alert(1)", ""),
    ("/relative", ""),
    (None, ""),
])
def test_safe_url(value, expected):
    assert safe_url(value) == expected
