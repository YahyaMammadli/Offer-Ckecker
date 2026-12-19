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
TESTING = re.compile(
    r"\b[am]?qa[ae]?\b|\bsdet\b|\btest[eo]rs?\b|softwaretest|\b(?:test|testing) automation\b|\bautomation test|engineers? in test\b"
    r"|\btest(?:ing)? (?:\w+ )?(?:engineer|developer|analyst|specialist|intern|lead|manager)"
    r"|\bquality (?:assurance|engineer|control|analyst|specialist|management)|test mühəndis|testçi|keyfiyyətə? (?:nəzarət|təminat)"
    r"|тестировщи|тестирован|тестувальник|тестуванн",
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
CITIZENS_ONLY = re.compile(
    r"security clearance|\b(?:us|u\.s\.|usa)[- ]only\b|\bu\.?s\.? (?:citizen|work authorization|government|persons?\b)", re.I
)
UNITED_STATES = re.compile(
    r"united states|\b(?:USA|US|U\.S\.)(?!\w)|, [A-Z]{2}\b(?!\s*\d)|new york|san francisco|seattle|chicago|boston|austin", re.I
)
VISA = re.compile(r"\bvisas?\b|immigration|h-?1b", re.I)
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
CHANCE_LEVEL = {"intern": 1.0, "junior": 0.6, "open": 0.4, "senior": 0.15}
IMPLIED_YEARS = {"senior": 4, "middle": 2}
MIDDLE = re.compile(r"\b(middle|mid|mid-level|intermediate)\b", re.I)
MIN_REQUIREMENTS = 4
NEAR_MATCH = 60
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
    inside_us = UNITED_STATES.search(where) and not VISA.search(body)
    if RELOCATION.search(body) and not NO_RELOCATION.search(body) and not inside_us:
        return "relocation"
    return "closed"


def years_needed(vacancy: Vacancy, level: str) -> int:
    stated = required_years(vacancy.description)
    if stated or level != "senior":
        return stated
    return IMPLIED_YEARS["middle" if MIDDLE.search(vacancy.title) else "senior"]


def find_blockers(vacancy: Vacancy, result: Analysis, text: str) -> list[str]:
    blockers = []
    internship = INTERN.search(vacancy.title) and (result.dotnet or SOFTWARE.search(vacancy.title))
    if not (DEVELOPER.search(vacancy.title) or internship):
        blockers.append("Не IT-должность")
    if TESTING.search(vacancy.title):
        blockers.append("QA и тестирование: на такие вакансии не откликаемся")
    if CITIZENS_ONLY.search(text):
        blockers.append("Только для граждан или резидентов США, либо нужен допуск")
    if vacancy.expires_at and vacancy.expires_at < datetime.now():
        blockers.append("Срок вакансии истёк")
    foreign = [name for name, pattern in MISSING.items() if pattern.search(vacancy.title)]
    if foreign and not any(pattern.search(vacancy.title) for pattern in OWN.values()):
        blockers.append("Основной технологии нет в CV: " + ", ".join(foreign))
    if result.place == "closed":
        blockers.append("Из Баку не подходит: нет релокации или удалёнка только для других стран")
    if result.language in FOREIGN_LANGUAGES:
        blockers.append(f"Вакансия на {FOREIGN_LANGUAGES[result.language]} языке")
    if GERMAN_REQUIRED.search(text):
        blockers.append("Нужен свободный немецкий")
    return blockers


def has_enough_requirements(result: Analysis) -> bool:
    return len(result.matched_skills) + len(result.missing_skills) >= MIN_REQUIREMENTS


def decide(result: Analysis, min_match: int) -> str:
    wanted = has_enough_requirements(result) and result.score >= min_match
    return "match" if wanted or (result.level == "intern" and result.dotnet) else "near"


def analyze(vacancy: Vacancy, min_match: int = 75) -> Analysis:
    result = Analysis()
    text = f"{vacancy.title}\n{vacancy.description}"
    result.language = language_of(vacancy.description or vacancy.title)
    result.level = level_of(vacancy)
    result.place = place_of(vacancy)
    result.dotnet = bool(DOTNET.search(text))
    result.matched_skills = [name for name, pattern in OWN.items() if pattern.search(text)]
    result.missing_skills = [name for name, pattern in MISSING.items() if pattern.search(text)]
    years = years_needed(vacancy, result.level)
    english = int(bool(ENGLISH_C1.search(text)))
    matched, missing = len(result.matched_skills), len(result.missing_skills)
    total = matched + missing + years + english
    result.score = round(100 * matched / total) if total else 0
    result.breakdown = {
        "Есть в CV": matched, "Нет в CV": missing, "Годы опыта": years, "Английский C1": english,
    }

    if result.matched_skills:
        result.pros.append("Есть в CV: " + ", ".join(result.matched_skills))
    if result.missing_skills:
        result.cons.append("Нет в CV: " + ", ".join(result.missing_skills))
    if result.level == "intern":
        result.pros.append("Стажировка")
    if years:
        stated = required_years(vacancy.description)
        result.cons.append(f"Просят опыт: {years} г." if stated else f"Опыт не указан, по уровню должности считаем {years} г.")
    if english:
        result.cons.append("Английский C1, в CV Upper-Intermediate")
    if result.place == "home":
        result.pros.append("Азербайджан")
    elif result.place == "remote":
        result.pros.append("Удалёнка, доступная из Баку")
    elif result.place == "relocation":
        result.pros.append("Упомянута помощь с релокацией или визой")
        result.cons.append("Проверьте, что релокацию оплачивают полностью")
    result.requested_subject = requested_subject(text)
    if result.requested_subject:
        result.pros.append(f"Тема письма взята из вакансии: {result.requested_subject}")
    elif SUBJECT_REQUEST.search(text):
        result.cons.append("Возможно, просят особую тему письма: проверьте текст вакансии")

    blockers = find_blockers(vacancy, result, text)
    internship = result.level == "intern" and (result.dotnet or bool(SOFTWARE.search(vacancy.title)))
    enough = has_enough_requirements(result)
    if not blockers and not (result.dotnet or internship or (enough and result.score >= NEAR_MATCH)):
        blockers.append("Мало совпадений с CV")
    if blockers:
        result.cons = blockers + result.cons
        return result

    factor = CHANCE_LEVEL[result.level] * CHANCE_PLACE[result.place]
    result.chance = max(1, min(60, round(result.score * factor)))
    if not enough:
        result.cons.append("В тексте мало требований, процент неточный")
    result.decision = decide(result, min_match)
    return result
