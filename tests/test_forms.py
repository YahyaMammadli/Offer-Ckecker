import json

import pytest

from offer_checker import config, forms

URL = "https://jobs.glorri.az/vacancies/acme/acme-c-developer-123"


@pytest.fixture
def save(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PRIVATE_DIR", tmp_path)

    def write(content):
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        (tmp_path / "profile.json").write_text(text, encoding="utf-8")

    return write


def test_values_are_converted_for_the_site():
    fields = forms.build({
        "first_name": " Aysel ", "phone": "+994 (50) 123-45-67", "birth_date": "2001-03-05", "gender": "female",
        "salary": 900, "marital_status": "single", "fin_code": "",
    })["fields"]
    assert fields == {
        "name.first": "Aysel", "phoneNumber": "501234567", "dateOfBirth": "05/03/2001", "gender": "1",
        "salary": "900", "socialStatus": "0",
    }


def test_groups_skip_blank_entries():
    data = forms.build({
        "education": [
            {"name": "ADU", "country": "AZ", "from": "2024-09-15", "to": "2028-06-01", "current": True},
            {"name": "", "country": "AZ"},
        ],
        "relatives": [{"relation": "mother", "first_name": ""}],
    })
    assert data["rows"] == {"educations": 1}
    assert data["fields"] == {
        "educations.0.institutionName": "ADU", "educations.0.country": "AZ",
        "educations.0.from": "15/09/2024", "educations.0.isCurrent": True,
    }


def test_unanswered_questions_are_left():
    answers = [{"question": "A", "answer": ""}, {"question": "B", "answer": "no"}]
    assert forms.build({"answers": answers})["answers"] == [{"question": "B", "answer": "no"}]


@pytest.mark.parametrize(("profile", "message"), [
    ({"gender": "x"}, "Пол: допустимо male, female"),
    ({"birth_date": "05.03.2001"}, "Дата рождения: дата нужна в виде 2026-12-31"),
    ({"phone": "123"}, "не меньше 9 цифр"),
    ({"address": ["a"]}, "Фактический адрес: нужен текст"),
    ({"schools": "x"}, "Школа: нужен список"),
    ({"schools": [{"name": "1", "from": "2010"}]}, "Школа, запись 1, from"),
    ({"answers": [{"answer": "yes"}]}, "нужен question"),
])
def test_mistakes_are_named(profile, message):
    with pytest.raises(forms.ProfileError, match=message):
        forms.build(profile)


def test_profile_file(save):
    assert "examples/profile.json" in forms.profile_status()["error"]
    save('{\n"first_name": "A",\n"email" "b"}')
    assert "строка 3" in forms.profile_status()["error"]
    save([])
    assert "начинаться" in forms.profile_status()["error"]
    save({"first_name": "A", "schools": [{"name": "1"}], "relatives": [{"relation": "father"}]})
    empty = forms.profile_status()["empty"]
    assert "Фамилия" in empty and "Родственники" in empty
    assert "Имя" not in empty and "Школа" not in empty and "Курсы" not in empty


def test_example_profile_is_valid():
    forms.build(json.loads((config.EXAMPLES_DIR / "profile.json").read_text(encoding="utf-8")))


@pytest.mark.parametrize("url", ["", "https://example.com/vacancies/acme/acme-c-developer-123", "https://jobs.glorri.az/companies/acme"])
def test_other_pages_have_no_application(url):
    assert forms.find_application(url) is None
