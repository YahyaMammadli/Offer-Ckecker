import re
from datetime import datetime, timedelta

from bs4 import BeautifulSoup

from ..models import Vacancy
from ..scoring import is_relevant_title
from ..text import find_email, parse_date, plain, safe_url
from .base import Source, job_posting

QUERIES = [
    "developer", "proqramçı", "proqramlaşdırma", "backend", "software", "intern", "təcrübəçi", "təcrübə proqramı",
    "frontend", "full stack", "react", "python", "mobile",
]


class JobSearchAz(Source):
    code = "jobsearch"
    name = "JobSearch.az"
    home = "https://jobsearch.az"
    region = "Азербайджан"
    api = "https://jobsearch.az/api-az/vacancies-az"
    headers = {"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"}

    def fetch(self, client, known):
        oldest = datetime.now() - timedelta(days=45)
        for query in QUERIES:
            listing = client.json(self.api, params={"hl": "az", "q": query}, headers=self.headers)
            for item in listing.get("items", []):
                external_id = str(item["id"])
                if not self.take(external_id) or not is_relevant_title(item["title"]):
                    continue
                created = parse_date(item.get("created_at"))
                if created and created < oldest:
                    continue
                if external_id in known:
                    yield external_id
                    continue
                detail = client.json(f"{self.api}/{item['slug']}", params={"hl": "az"}, headers=self.headers)
                yield self.build(item, detail, created)

    def build(self, item: dict, detail: dict, created: datetime | None) -> Vacancy:
        company = detail.get("company") or {}
        description = plain(detail.get("text"))
        emails = [value for value in company.get("email") or [] if value]
        email = emails[0] if detail.get("request_type") == "show_email" and emails else ""
        name = "" if detail.get("hide_company") else company.get("title") or ""
        return Vacancy(
            source=self.code,
            external_id=str(item["id"]),
            url=f"{self.home}/vacancies/{item['slug']}",
            title=detail["title"],
            company="" if name.strip().lower() == "company" else name,
            location=company.get("address") or "Bakı",
            country="AZ",
            description=description,
            apply_email=(email or find_email(description)).strip(),
            apply_url=safe_url(detail.get("apply_link")),
            posted_at=created,
            expires_at=parse_date(detail.get("deadline_at")),
        )


class HelloJobAz(Source):
    code = "hellojob"
    name = "HelloJob.az"
    home = "https://www.hellojob.az"
    region = "Азербайджан"
    slug_title = re.compile(r"proqram|tecrube|staj|developer|\bnet\b|back ?end|software")

    def fetch(self, client, known):
        for query in QUERIES:
            page = client.get(f"{self.home}/vakansiyalar", params={"q": query}).text
            for slug in dict.fromkeys(re.findall(r"hellojob\.az/vakansiya/([a-z0-9-]+)", page)):
                title = slug.rsplit("-", 1)[0].replace("-", " ")
                if not self.take(slug) or not (is_relevant_title(title) or self.slug_title.search(title)):
                    continue
                if slug in known:
                    yield slug
                    continue
                url = f"{self.home}/vakansiya/{slug}"
                detail = client.get(url).text
                posting = job_posting(detail)
                if not posting:
                    self.warnings.append(f"Нет данных вакансии: {url}")
                    continue
                button = re.search(r'<a\s+href="(https?://[^"]+)"\s+data-at="1"', detail)
                description = plain(posting.get("description"))
                yield Vacancy(
                    source=self.code,
                    external_id=slug,
                    url=url,
                    title=plain(posting.get("title")),
                    company=(posting.get("hiringOrganization") or {}).get("name") or "",
                    location="Bakı",
                    country="AZ",
                    is_remote=posting.get("jobLocationType") == "TELECOMMUTE",
                    description=description,
                    employment_type=str(posting.get("employmentType") or ""),
                    apply_email=find_email(description),
                    apply_url=safe_url(button.group(1)) if button else "",
                    posted_at=parse_date(posting.get("datePosted")),
                    expires_at=parse_date(posting.get("validThrough")),
                )


class BossAz(Source):
    code = "boss"
    name = "Boss.az"
    home = "https://boss.az"
    region = "Азербайджан"
    categories = [69, 72, 67, 68, 160]

    def fetch(self, client, known):
        for category in self.categories:
            response = client.get(f"{self.home}/search/vacancies", params={"categoryIds": category})
            for link in BeautifulSoup(response.text, "lxml").select('a[href^="/vacancies/"]'):
                external_id = link["href"].rsplit("/", 1)[-1]
                label = link.get_text(" ", strip=True)
                if not external_id.isdigit() or not self.take(external_id):
                    continue
                if "Aktiv deyil" in label or not is_relevant_title(label):
                    continue
                if external_id in known:
                    yield external_id
                    continue
                url = f"{self.home}/vacancies/{external_id}"
                posting = job_posting(client.get(url).text)
                if not posting:
                    self.warnings.append(f"Нет данных вакансии: {url}")
                    continue
                description = plain(posting.get("description"))
                yield Vacancy(
                    source=self.code,
                    external_id=external_id,
                    url=url,
                    title=plain(posting.get("title")),
                    company=(posting.get("hiringOrganization") or {}).get("name") or "",
                    location="Bakı",
                    country="AZ",
                    description=description,
                    employment_type=str(posting.get("employmentType") or ""),
                    apply_email=find_email(description),
                    posted_at=parse_date(posting.get("datePosted")),
                    expires_at=parse_date(posting.get("validThrough")),
                )
