import json
import re
from datetime import date
from pathlib import Path

from . import config, db

GENDERS = {"male": "0", "female": "1"}
SALARY_TYPES = {"net": "1", "gross": "2"}
MARITAL = {"single": "0", "married": "1", "not_say": "2", "widowed": "3", "divorced": "4"}
MILITARY = {"not_served": "0", "exempt": "1", "served": "2"}
RELATIONS = {
    "father": "0", "mother": "1", "wife": "2", "husband": "3",
    "sister": "4", "brother": "5", "son": "6", "daughter": "7",
}
LEVELS = {name: name for name in ("elementary", "intermediate", "fluent", "native")}
DEGREES = {name: name for name in ("highSchool", "associate", "asoc", "bachelor", "master", "phd", "doctorate")}

FIELDS = [
    ("first_name", "name.first", "Имя", str),
    ("last_name", "name.last", "Фамилия", str),
    ("father_name", "name.father", "Отчество", str),
    ("email", "email", "Email", str),
    ("phone", "phoneNumber", "Телефон", "phone"),
    ("registration_address", "registrationAddress", "Адрес регистрации", str),
    ("address", "address", "Фактический адрес", str),
    ("job_title", "jobTitle", "Профессия", str),
    ("birth_country", "country", "Страна рождения", str),
    ("birth_city", "birthCityId", "Город рождения", str),
    ("citizenship", "citizenship", "Гражданство", str),
    ("birth_date", "dateOfBirth", "Дата рождения", "date"),
    ("gender", "gender", "Пол", GENDERS),
    ("salary", "salary", "Минимальная зарплата в AZN", str),
    ("salary_type", "salaryType", "Зарплата net или gross", SALARY_TYPES),
    ("start_in_days", "jobStartDuration", "Через сколько дней можете начать", str),
    ("marital_status", "socialStatus", "Семейное положение", MARITAL),
    ("military_status", "militaryStatus", "Военная служба", MILITARY),
    ("github", "githubLink", "GitHub", str),
    ("linkedin", "linkedinLink", "LinkedIn", str),
    ("fin_code", "nationalId.finCode", "FİN-код", str),
    ("id_expires", "nationalId.expireDate", "Срок действия удостоверения", "date"),
]
GROUPS = {
    "languages": ("languageSkills", "Языки", [
        ("language", "language", str), ("speaking", "speaking", LEVELS), ("listening", "listening", LEVELS),
        ("reading", "reading", LEVELS), ("writing", "writing", LEVELS),
    ]),
    "experience": ("workExperiences", "Опыт работы", [
        ("job_title", "jobTitle", str), ("company", "company", str), ("country", "country", str),
        ("from", "from", "date"), ("current", "isCurrent", bool), ("to", "to", "date"),
        ("description", "description", str), ("leaving_reason", "terminationReason", str),
    ]),
    "schools": ("initialEducations", "Школа", [
        ("name", "schoolName", str), ("district", "district", str), ("from", "from", "date"), ("to", "to", "date"),
    ]),
    "education": ("educations", "Высшее образование", [
        ("name", "institutionName", str), ("field", "fieldOfStudy", str), ("level", "level", DEGREES),
        ("country", "country", str), ("entrance_score", "enteringScore", str), ("from", "from", "date"),
        ("current", "isCurrent", bool), ("to", "to", "date"), ("description", "description", str),
    ]),
    "certificates": ("certificates", "Сертификаты", [
        ("name", "name", str), ("authority", "authority", str), ("url", "url", str),
        ("date", "dateOfCertificate", "date"), ("description", "description", str),
    ]),
    "courses": ("trainings", "Курсы", [
        ("name", "name", str), ("place", "location", str), ("from", "from", "date"),
        ("current", "isCurrent", bool), ("to", "to", "date"),
    ]),
    "relatives": ("relatives", "Родственники", [
        ("relation", "relationshipDegree", RELATIONS), ("first_name", "firstName", str),
        ("last_name", "lastName", str), ("father_name", "patronymic", str), ("birth_date", "birthDate", "date"),
        ("birth_place", "birthplace", str), ("work_place", "workPlace", str), ("position", "position", str),
        ("address", "address", str),
    ]),
    "references": ("recommenders", "Рекомендации", [
        ("first_name", "firstName", str), ("last_name", "lastName", str), ("father_name", "patronymic", str),
        ("work_place", "workPlace", str), ("position", "position", str), ("email", "email", str),
        ("phone", "phone", "phone"),
    ]),
}
OPTIONAL = {"certificates", "courses", "references"}
MAIN_COLUMNS = ("language", "name", "company", "job_title", "first_name")
FORM_URL = re.compile(r"^https://jobs\.glorri\.(?:az|com)/vacancies/[\w-]+/([\w-]+)", re.I)


class ProfileError(Exception):
    pass


def load_profile() -> dict:
    path = config.PRIVATE_DIR / "profile.json"
    if not path.exists():
        raise ProfileError("Нет файла private/profile.json: скопируйте в него examples/profile.json и заполните")
    try:
        profile = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as error:
        line = f", строка {error.lineno}" if isinstance(error, json.JSONDecodeError) else ""
        raise ProfileError(f"В файле private/profile.json ошибка записи{line}") from None
    if not isinstance(profile, dict):
        raise ProfileError("Файл private/profile.json должен начинаться с {")
    return profile


def convert(value, kind, place: str):
    if kind is bool:
        return value is True
    if isinstance(value, (dict, list)):
        raise ProfileError(f"{place}: нужен текст")
    text = "" if value is None else str(value).strip()
    if not text:
        return ""
    if kind == "date":
        try:
            return date.fromisoformat(text).strftime("%d/%m/%Y")
        except ValueError:
            raise ProfileError(f"{place}: дата нужна в виде 2026-12-31") from None
    if kind == "phone":
        digits = re.sub(r"\D", "", text)
        if len(digits) < 9:
            raise ProfileError(f"{place}: в номере должно быть не меньше 9 цифр")
        return digits[-9:]
    if isinstance(kind, dict):
        if text not in kind:
            raise ProfileError(f"{place}: допустимо {', '.join(kind)}")
        return kind[text]
    return text


def build(profile: dict, letter: str = "") -> dict:
    fields = {}
    for key, name, label, kind in FIELDS:
        fields[name] = convert(profile.get(key), kind, label)
    rows = {}
    for key, (group, label, columns) in GROUPS.items():
        entries = profile.get(key) or []
        if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
            raise ProfileError(f"{label}: нужен список записей")
        values = [
            {name: convert(entry.get(column), kind, f"{label}, запись {number}, {column}") for column, name, kind in columns}
            for number, entry in enumerate(entries, 1)
            if any(str(entry.get(column) or "").strip() for column in MAIN_COLUMNS)
        ]
        rows[group] = len(values)
        for index, entry in enumerate(values):
            if entry.get("isCurrent"):
                entry["to"] = ""
            fields.update({f"{group}.{index}.{name}": value for name, value in entry.items()})
    answers = profile.get("answers") or []
    if not isinstance(answers, list) or not all(isinstance(item, dict) and item.get("question") for item in answers):
        raise ProfileError("Ответы на вопросы: у каждой записи нужен question")
    fields["coverLetter"] = letter
    return {
        "fields": {name: value for name, value in fields.items() if value},
        "rows": {group: count for group, count in rows.items() if count},
        "answers": [item for item in answers if item.get("answer")],
    }


def find_application(url: str) -> dict | None:
    found = FORM_URL.match(url)
    if not found:
        return None
    return db.query_one(
        "SELECT TOP 1 a.Id, a.LetterText, a.ResumePdf, v.Title, v.Company FROM Applications a JOIN Vacancies v ON v.Id = a.VacancyId "
        "WHERE a.Status IN ('ready', 'failed') AND CHARINDEX(?, v.ApplyUrl + '?') > 0 ORDER BY a.Id DESC",
        f"/{found.group(1)}?",
    )


def form_data(url: str) -> dict:
    application = find_application(url)
    data = build(load_profile(), application["LetterText"] if application else "")
    data["application"] = application and {
        "id": application["Id"], "title": application["Title"], "company": application["Company"],
        "file": Path(application["ResumePdf"]).name,
    }
    return data


def profile_status() -> dict:
    try:
        profile = load_profile()
        rows = build(profile)["rows"]
    except ProfileError as error:
        return {"error": str(error), "empty": []}
    empty = [label for key, _, label, _ in FIELDS if not str(profile.get(key) or "").strip()]
    empty += [label for key, (group, label, _) in GROUPS.items() if key not in OPTIONAL and group not in rows]
    return {"error": "", "empty": empty}
