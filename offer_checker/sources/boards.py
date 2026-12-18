from concurrent.futures import ThreadPoolExecutor

import httpx

from .. import config
from ..models import Vacancy
from ..scoring import DOTNET, INTERN, SENIOR, is_relevant_title
from ..text import parse_date, plain, safe_url
from .base import Source

COMPANIES = config.load_json("companies.json")


def promising(title: str) -> bool:
    if INTERN.search(title):
        return is_relevant_title(title)
    return bool(DOTNET.search(title)) and not SENIOR.search(title)


class BoardSource(Source):
    region = "Сайты компаний"
    companies: list[str] = []

    def listing(self, client, company: str) -> list[dict]:
        raise NotImplementedError

    def build(self, client, company: str, item: dict) -> Vacancy:
        raise NotImplementedError

    def identity(self, item: dict) -> tuple[str, str]:
        raise NotImplementedError

    def safe_listing(self, client, company: str) -> list[dict]:
        try:
            return self.listing(client, company)
        except (httpx.HTTPError, ValueError) as error:
            self.warnings.append(f"{company}: {type(error).__name__}")
            return []

    def fetch(self, client, known):
        with ThreadPoolExecutor(4) as pool:
            listings = list(pool.map(lambda company: self.safe_listing(client, company), self.companies))
        if self.companies and len(self.warnings) == len(self.companies):
            raise RuntimeError("; ".join(self.warnings[:5]))
        for company, items in zip(self.companies, listings):
            for item in items:
                external_id, title = self.identity(item)
                if not self.take(external_id) or not promising(title):
                    continue
                if external_id in known:
                    yield external_id
                    continue
                yield self.build(client, company, item)


class Greenhouse(BoardSource):
    code = "greenhouse"
    name = "Greenhouse"
    home = "https://www.greenhouse.com"
    companies = COMPANIES["greenhouse"]
    api = "https://boards-api.greenhouse.io/v1/boards"

    def listing(self, client, company):
        return client.json(f"{self.api}/{company}/jobs").get("jobs", [])

    def identity(self, item):
        return str(item["id"]), item["title"]

    def build(self, client, company, item):
        detail = client.json(f"{self.api}/{company}/jobs/{item['id']}")
        location = (detail.get("location") or {}).get("name") or ""
        return Vacancy(
            source=self.code,
            external_id=str(item["id"]),
            url=safe_url(detail.get("absolute_url")),
            title=detail["title"],
            company=detail.get("company_name") or company.title(),
            location=location,
            is_remote="remote" in location.lower(),
            description=plain(detail.get("content")),
            apply_url=safe_url(detail.get("absolute_url")),
            posted_at=parse_date(detail.get("first_published") or detail.get("updated_at")),
        )


class Lever(BoardSource):
    code = "lever"
    name = "Lever"
    home = "https://www.lever.co"
    companies = COMPANIES["lever"]

    def listing(self, client, company):
        return client.json(f"https://api.lever.co/v0/postings/{company}", params={"mode": "json"})

    def identity(self, item):
        return item["id"], item["text"]

    def build(self, client, company, item):
        categories = item.get("categories") or {}
        lists = "\n".join(f"{part.get('text', '')}\n{plain(part.get('content'))}" for part in item.get("lists") or [])
        description = [item.get("descriptionPlain") or "", lists, item.get("additionalPlain") or ""]
        return Vacancy(
            source=self.code,
            external_id=item["id"],
            url=safe_url(item.get("hostedUrl")),
            title=item["text"],
            company=company.title(),
            location=categories.get("location") or "",
            is_remote=item.get("workplaceType") == "remote",
            description="\n".join(description).strip(),
            employment_type=categories.get("commitment") or "",
            apply_url=safe_url(item.get("applyUrl")),
            posted_at=parse_date(item.get("createdAt")),
        )


class Ashby(BoardSource):
    code = "ashby"
    name = "Ashby"
    home = "https://www.ashbyhq.com"
    companies = COMPANIES["ashby"]

    def listing(self, client, company):
        jobs = client.json(f"https://api.ashbyhq.com/posting-api/job-board/{company}").get("jobs", [])
        return [job for job in jobs if job.get("isListed", True)]

    def identity(self, item):
        return item["id"], item["title"]

    def build(self, client, company, item):
        return Vacancy(
            source=self.code,
            external_id=item["id"],
            url=safe_url(item.get("jobUrl")),
            title=item["title"],
            company=company.title(),
            location=item.get("location") or "",
            is_remote=bool(item.get("isRemote")),
            description=item.get("descriptionPlain") or plain(item.get("descriptionHtml")),
            employment_type=item.get("employmentType") or "",
            apply_url=safe_url(item.get("applyUrl")),
            posted_at=parse_date(item.get("publishedAt")),
        )
