import html
import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup

EMAIL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
EMAIL_EXCLUDED = re.compile(
    r"accommodat|accessib|privacy|gdpr|dpo|support|no-?reply|abuse|security|legal|press|firstname|example|applicant-?help|assistance",
    re.I,
)
EMAIL_PREFERRED = re.compile(r"^(hr|job|career|cv|recruit|talent|vakans|work|hiring|people|intern)", re.I)
EMAIL_CONTEXT = re.compile(
    r"apply|send|resume|résumé|\bcv\b|cover letter|contact|reach|email|göndər|müraciət|ünvan|отправ|присыла|резюме|почт",
    re.I,
)
GERMAN = re.compile(r"\b(und|wir|der|die|das|mit|für|deine|ihre|bei|eine|ist|oder|werden)\b", re.I)
FRENCH = re.compile(r"\b(les|des|nous|vous|une|est|pour|avec|dans|votre|sur)\b", re.I)
IBERIAN = re.compile(r"\b(que|para|los|las|uma|com|você|nosso|nuestro|experiência|experiencia|con|por)\b", re.I)
ENGLISH = re.compile(r"\b(and|we|the|with|for|your|our|you|are|will|or|to)\b", re.I)
AZERBAIJANI = re.compile(r"\b(və|üzrə|ilə|üçün|iş|təcrübə|olan|bilik|tələb\w*|bacarıq\w*|namizəd\w*)\b", re.I)


def plain(value: str | None) -> str:
    if not value:
        return ""
    if "&lt;" in value and "<" not in value:
        value = html.unescape(value)
    soup = BeautifulSoup(value, "lxml")
    for tag in soup(["script", "style"]):
        tag.decompose()
    for tag in soup.find_all(["p", "li", "br", "h1", "h2", "h3", "h4", "div", "tr"]):
        tag.insert_before("\n")
        if tag.name == "li":
            tag.insert_before("• ")
    text = soup.get_text().replace("\xa0", " ").replace("\r", "")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def find_email(text: str) -> str:
    best, best_rank = "", 0
    for match in EMAIL.finditer(text):
        address = match.group(0).rstrip(".")
        local = address.split("@")[0]
        if EMAIL_EXCLUDED.search(local):
            continue
        around = text[max(0, match.start() - 160):match.end() + 60]
        rank = (2 if EMAIL_PREFERRED.search(local) else 0) + (1 if EMAIL_CONTEXT.search(around) else 0)
        if rank > best_rank:
            best, best_rank = address, rank
    return best


def language_of(text: str) -> str:
    sample = text[:6000]
    letters = len(re.findall(r"[^\W\d_]", sample)) or 1
    if len(re.findall(r"[а-яёіїєґ]", sample, re.I)) / letters > 0.3:
        return "uk" if len(re.findall(r"[іїєґ]", sample, re.I)) > 5 else "ru"
    counts = {
        "az": len(AZERBAIJANI.findall(sample)) + len(re.findall("ə", sample, re.I)) // 4,
        "de": len(GERMAN.findall(sample)),
        "fr": len(FRENCH.findall(sample)),
        "es": len(IBERIAN.findall(sample)),
        "en": len(ENGLISH.findall(sample)),
    }
    language = max(counts, key=counts.get)
    return language if counts[language] else "en"


def parse_date(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) or str(value).isdigit():
        number = float(value)
        if number > 1e11:
            number /= 1000
        return datetime.fromtimestamp(number, timezone.utc).replace(tzinfo=None, microsecond=0)
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        from email.utils import parsedate_to_datetime
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed.replace(microsecond=0)


def safe_url(value: str | None) -> str:
    value = (value or "").strip()
    return value if re.match(r"https?://", value, re.I) else ""
