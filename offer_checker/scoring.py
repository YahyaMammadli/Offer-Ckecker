import re
from dataclasses import asdict, dataclass, field
from datetime import datetime

from . import config
from .models import Vacancy
from .text import language_of

SKILLS = config.load_json("skills.json")
OWN = {name: re.compile(pattern, re.I) for name, pattern in SKILLS["own"].items()}
MISSING = {name: re.compile(pattern, re.I) for name, pattern in SKILLS["missing"].items()}

DOTNET = re.compile(
    r"(?<!\w)c\s?#|c sharp|(?<![\w@])\.net\b|asp\.?\s?net|\bdotnet\b|entity framework|\bef core\b", re.I
)
INTERN = re.compile(
    r"\b(intern|interns|internship|trainee|traineeship|working student|werkstudent\w*|praktik\w*|co-?op|placement student)\b"
    r"|təcrübəçi|təcrübə proqram|\bstajçı|\bstajor|\bstaj\b|стаж[её]р|стажировк|стажув",
    re.I,
)
JUNIOR = re.compile(r"\b(junior|jr|entry[- ]level|graduate|early career)\b|\bkiçik\b|младш|молодш", re.I)
SENIOR = re.compile(
    r"\b(senior|sr|lead|principal|staff|head|architect|manager|director|middle|mid|mid-level|expert|vp|chief|intermediate)\b"
    r"|aparıcı|\bbaş\b|\bböyük\b|rəhbər|müdir|старш|ведущ|руковод",
    re.I,
)
DEVELOPER = re.compile(
    r"develop|engineer|program+er|software|back-?\s?end|full-?\s?stack|\bsde\b|\.net\b|c\s?#|asp\.?net|\bit\b"
    r"|proqram(çı|laş|mist|ist)|tərtibatçı|программист|разработчик|розробник|программирован",
    re.I,
)
OTHER_FIELD = re.compile(
    r"front-?\s?end|mobile|android|\bios\b|react native|flutter|\bdata\b|machine learning|\bml\b|\bai\b|\bqa\b|test|devops|\bsre\b"
    r"|security|network|sales|support|solutions? engineer|hardware|mechanical|electrical|civil|embedded|firmware|design|marketing"
    r"|recruit|customer|infrastructure|\bsap\b|\b1c\b|java\b|\bphp\b|python|ruby|golang|\bgo\b|rust|salesforce|unity|game|cloud",
    re.I,
)
SOFTWARE = re.compile(r"software|back-?\s?end|full-?\s?stack|web dev|proqram(çı|laş)|программист|разработчик", re.I)
YEARS = re.compile(
    r"(?<!\d)(\d{1,2})(?:[.,]\d)?\s*\+?\s*(?:(?:-|–|to|ilə|до)\s*\d{1,2}\s*\+?\s*|ildən\s+\d{1,2}\s+)?"
    r"(?:years?|yrs?|il(?:lik|dən)?|лет|года?|років|роки)(?!\w)",
    re.I,
)
EXPERIENCE = re.compile(r"experience|background|təcrübə|опыт|досвід|track record", re.I)
RELOCATION = re.compile(
    r"relocation (?:package|support|assistance|allowance|budget|bonus|help|costs?|benefits?)"
    r"|(?:support|help|assist|assistance|cover|pay)\w*[^.\n]{0,40}(?:relocat\w+|visa)"
    r"|visa (?:sponsorship|support|assistance)|we relocate|релокац",
    re.I,
)
NO_RELOCATION = re.compile(
    r"(?:no|not|unable|cannot|can't|without|doesn't|don't|won't|unavailable)\b[^.\n]{0,60}(?:relocat\w+|visa|sponsor\w*)"
    r"|(?:relocation|visa|sponsorship)[^.\n]{0,120}\b(?:not|unavailable|isn't)\b"
    r"|(?:legally|already) (?:be )?(?:legally )?authorized to work",
    re.I,
)
WORLDWIDE = re.compile(r"worldwide|anywhere|\bglobal\b|all countries|any location|весь мир", re.I)
HOME = re.compile(r"azerbaijan|azərbaycan|\bbaku\b|\bbakı\b", re.I)
OPEN_REGION = re.compile(r"caucasus|\bcis\b|\bemea\b|\beurasia\b", re.I)
ONLY_REMOTE = re.compile(r"\W*(fully\s+)?remote\W*", re.I)
GERMAN_REQUIRED = re.compile(
    r"(fluent|fließend\w*|native|c1|c2|b2|verhandlungssicher\w*)[^.\n]{0,30}(german|deutsch)"
    r"|(german|deutsch\w*)[^.\n]{0,30}(fluent|native|c1|c2|b2|fließend)",
    re.I,
)
ENGLISH_C1 = re.compile(r"(english|ingilis)[^.\n]{0,40}\bc[12]\b|\bc[12]\b[^.\n]{0,30}(english|ingilis)", re.I)
SUBJECT_REQUEST = re.compile(
    r"subject line|email subject|in the subject|mövzu (?:hissə|bölmə|xana|sətr)|məktubun mövzu|başlığı? ilə|тем[уае] письма", re.I
)
SUBJECT_VALUE = re.compile(
    r"[“”\"«]([^“”\"«»\n]{3,90})[“”\"»]\s*başlığı? ilə"
    r"|mövzu (?:hissə|bölmə|xana|sətr)\w*[^“”\"«\n]{0,20}[“”\"«]([^“”\"«»\n]{3,90})[“”\"»]"
    r"|subject(?: line)?[^“”\"\n]{0,25}[“”\"]([^“”\"\n]{3,90})[“”\"]",
    re.I,
)

FOREIGN_LANGUAGES = {"de": "немецком", "fr": "французском", "es": "испанском или португальском"}
CHANCE_LEVEL = {"intern": 1.0, "junior": 0.6, "open": 0.4}
CHANCE_PLACE = {"home": 0.55, "remote": 0.22, "relocation": 0.14}


@dataclass
class Analysis:
    decision: str = "reject"
    score: int = 0
    chance: int = 0
    level: str = "open"
    place: str = "closed"
    language: str = "en"
    dotnet: bool = False
    matched_skills: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)
    pros: list[str] = field(default_factory=list)
    cons: list[str] = field(default_factory=list)
    breakdown: dict[str, int] = field(default_factory=dict)
    requested_subject: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def is_relevant_title(title: str) -> bool:
    return bool(DEVELOPER.search(title) or INTERN.search(title))


def requested_subject(text: str) -> str:
    match = SUBJECT_VALUE.search(text)
    return next((group.strip() for group in match.groups() if group), "") if match else ""


def required_years(text: str) -> int:
    found = []
    for match in YEARS.finditer(text):
        around = text[max(0, match.start() - 60):match.end() + 70]
        if EXPERIENCE.search(around):
            found.append(int(match.group(1)))
    return max((value for value in found if value <= 15), default=0)


def level_of(vacancy: Vacancy) -> str:
    if INTERN.search(f"{vacancy.title} {vacancy.employment_type}"):
        return "intern"
    if JUNIOR.search(vacancy.title):
        return "junior"
    if SENIOR.search(vacancy.title):
        return "senior"
    return "open"


def place_of(vacancy: Vacancy) -> str:
    where = vacancy.location.strip()
    if vacancy.country == "AZ" or HOME.search(where):
        return "home"
    if vacancy.is_remote and (
        not where or WORLDWIDE.search(where) or OPEN_REGION.search(where) or ONLY_REMOTE.fullmatch(where)
    ):
        return "remote"
    body = vacancy.description
    if RELOCATION.search(body) and not NO_RELOCATION.search(body):
        return "relocation"
    return "closed"


def find_blockers(vacancy: Vacancy, result: Analysis, text: str, years: int) -> list[str]:
    blockers = []
    dotnet_title = bool(DOTNET.search(vacancy.title))
    if not is_relevant_title(vacancy.title):
        blockers.append("Не разработка")
    if vacancy.expires_at and vacancy.expires_at < datetime.now():
        blockers.append("Срок вакансии истёк")
    if result.level == "senior":
        blockers.append("Уровень выше стажёра и джуна")
    if years >= 3 and result.level != "intern":
        blockers.append(f"Нужен опыт от {years} лет")
    if not dotnet_title and OTHER_FIELD.search(vacancy.title):
        blockers.append("Другое направление, не C# бэкенд")
    elif not result.dotnet and not (result.level == "intern" and SOFTWARE.search(vacancy.title)):
        blockers.append("Нет C# / .NET")
    if result.place == "closed":
        blockers.append("Из Баку не подходит: нет релокации или удалёнка только для других стран")
    if result.language in FOREIGN_LANGUAGES:
        blockers.append(f"Вакансия на {FOREIGN_LANGUAGES[result.language]} языке")
    if GERMAN_REQUIRED.search(text):
        blockers.append("Нужен свободный немецкий")
    return blockers


def analyze(vacancy: Vacancy, min_score: int = 60, include_junior: bool = False) -> Analysis:
    result = Analysis()
    text = f"{vacancy.title}\n{vacancy.description}"
    result.language = language_of(vacancy.description or vacancy.title)
    result.level = level_of(vacancy)
    result.place = place_of(vacancy)
    result.dotnet = bool(DOTNET.search(text))
    result.matched_skills = [name for name, pattern in OWN.items() if pattern.search(text)]
    result.missing_skills = [name for name, pattern in MISSING.items() if pattern.search(text)]
    years = required_years(vacancy.description)
    blockers = find_blockers(vacancy, result, text, years)

    if DOTNET.search(vacancy.title):
        stack = 35
        result.pros.append("C# / .NET в названии")
    elif result.dotnet:
        stack = 28
        result.pros.append("C# / .NET в требованиях")
    else:
        stack = 8
        result.cons.append("C# / .NET не указан")

    level = {"intern": 30, "junior": 18, "open": 10, "senior": 0}[result.level]
    if result.level == "intern":
        result.pros.append("Стажировка")
    elif result.level == "junior":
        result.cons.append("Не стажировка, а Junior")
    elif result.level == "open":
        result.cons.append("Уровень не указан")

    total = len(result.matched_skills) + len(result.missing_skills)
    skills = round(20 * len(result.matched_skills) / total) if total else 8
    if result.missing_skills:
        result.cons.append("Нет в CV: " + ", ".join(result.missing_skills[:6]))

    place = {"home": 15, "remote": 12, "relocation": 10, "closed": 0}[result.place]
    if result.place == "home":
        result.pros.append("Азербайджан")
    elif result.place == "remote":
        result.pros.append("Удалёнка, доступная из Баку")
    elif result.place == "relocation":
        result.pros.append("Упомянута помощь с релокацией или визой")
        result.cons.append("Проверьте, что релокацию оплачивают полностью")

    penalty = 0
    if years:
        penalty += 6 * min(years, 3)
        result.cons.append(f"Просят опыт: {years} г.")
    if ENGLISH_C1.search(text):
        penalty += 8
        result.cons.append("Английский C1, в CV Upper-Intermediate")
    result.requested_subject = requested_subject(text)
    if result.requested_subject:
        result.pros.append(f"Тема письма взята из вакансии: {result.requested_subject}")
    elif SUBJECT_REQUEST.search(text):
        result.cons.append("Возможно, просят особую тему письма: проверьте текст вакансии")

    result.breakdown = {"Стек": stack, "Уровень": level, "Навыки": skills, "Место": place, "Штраф": -penalty}
    result.score = max(0, min(100, stack + level + skills + place - penalty))
    if blockers:
        result.cons = blockers + result.cons
        return result

    factor = CHANCE_LEVEL[result.level] * CHANCE_PLACE[result.place]
    result.chance = max(1, min(60, round(result.score * factor)))
    wanted = result.dotnet and (result.level == "intern" or (include_junior and result.level == "junior"))
    result.decision = "match" if wanted and result.score >= min_score else "near"
    return result
