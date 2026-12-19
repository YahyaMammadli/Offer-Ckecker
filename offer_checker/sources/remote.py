import re

from bs4 import BeautifulSoup

from ..models import Vacancy
from ..scoring import DOTNET, is_relevant_title
from ..text import find_email, parse_date, plain, safe_url
from .base import Source, job_posting


def rss_items(content: bytes) -> list[dict]:
    items = []
    for node in BeautifulSoup(content, "xml").find_all("item"):
        item: dict = {}
        for child in node.find_all(recursive=False):
            item.setdefault(child.name, child.get_text(strip=True))
        items.append(item)
    return items


def wanted(title: str, description: str) -> bool:
    return is_relevant_title(title) or bool(DOTNET.search(description))


class RemoteOk(Source):
    code = "remoteok"
    name = "Remote OK"
    home = "https://remoteok.com"
    region = "Удалёнка"

    def fetch(self, client, known):
        for item in client.json(f"{self.home}/api"):
            if "id" not in item or not self.take(str(item["id"])):
                continue
            title, description = plain(item.get("position")), plain(item.get("description"))
            if not wanted(title, description):
                continue
            yield Vacancy(
                source=self.code,
                external_id=str(item["id"]),
                url=safe_url(item.get("url")),
                title=title,
                company=plain(item.get("company")),
                location=plain(item.get("location")),
                is_remote=True,
                description=description,
                apply_email=find_email(description),
                apply_url=safe_url(item.get("apply_url")),
                posted_at=parse_date(item.get("date")),
            )


class Jobicy(Source):
    code = "jobicy"
    name = "Jobicy"
    home = "https://jobicy.com"
    region = "Удалёнка"
    queries = [
        {"count": 100, "industry": "engineering"},
        {"count": 100, "tag": ".net"},
        {"count": 100, "tag": "intern"},
    ]

    def fetch(self, client, known):
        for params in self.queries:
            for item in client.json(f"{self.home}/api/jobs", params=params).get("jobs", []):
                external_id = str(item["id"])
                if not self.take(external_id):
                    continue
                title, description = plain(item.get("jobTitle")), plain(item.get("jobDescription"))
                if not wanted(title, description):
                    continue
                yield Vacancy(
                    source=self.code,
                    external_id=external_id,
                    url=safe_url(item.get("url")),
                    title=title,
                    company=plain(item.get("companyName")),
                    location=plain(str(item.get("jobGeo") or "")),
                    is_remote=True,
                    description=description,
                    employment_type=", ".join(item.get("jobType") or []),
                    apply_email=find_email(description),
                    posted_at=parse_date(item.get("pubDate")),
                    expires_at=parse_date(item.get("expiryDate")),
                )


class Himalayas(Source):
    code = "himalayas"
    name = "Himalayas"
    home = "https://himalayas.app"
    region = "Удалёнка"
    queries = [".net intern", "c# intern", "asp.net", ".net junior", "software engineer intern", "backend intern",
               "react developer", "full stack developer", "python developer"]

    def fetch(self, client, known):
        for query in self.queries:
            for page in (1, 2, 3):
                jobs = client.json(f"{self.home}/jobs/api/search", params={"q": query, "page": page}).get("jobs", [])
                for item in jobs:
                    external_id = item["guid"].rsplit("/", 1)[-1][-190:]
                    if not self.take(external_id):
                        continue
                    title, description = plain(item.get("title")), plain(item.get("description"))
                    if not wanted(title, description):
                        continue
                    yield Vacancy(
                        source=self.code,
                        external_id=external_id,
                        url=safe_url(item.get("guid")) or safe_url(item.get("applicationLink")),
                        title=title,
                        company=plain(item.get("companyName")),
                        location=", ".join(item.get("locationRestrictions") or []),
                        is_remote=True,
                        description=description,
                        employment_type=str(item.get("employmentType") or ""),
                        apply_email=find_email(description),
                        apply_url=safe_url(item.get("applicationLink")),
                        posted_at=parse_date(item.get("pubDate")),
                        expires_at=parse_date(item.get("expiryDate")),
                    )
                if len(jobs) < 20:
                    break


class WeWorkRemotely(Source):
    code = "wwr"
    name = "We Work Remotely"
    home = "https://weworkremotely.com"
    region = "Удалёнка"
    feeds = [
        "remote-jobs.rss",
        "categories/remote-programming-jobs.rss",
        "categories/remote-back-end-programming-jobs.rss",
    ]

    def fetch(self, client, known):
        for feed in self.feeds:
            for item in rss_items(client.get(f"{self.home}/{feed}").content):
                link = item.get("link", "")
                external_id = link.rsplit("/", 1)[-1][:200]
                if not external_id or not self.take(external_id):
                    continue
                company, separator, title = item.get("title", "").partition(": ")
                if not separator:
                    company, title = "", company
                description = plain(item.get("description"))
                if not wanted(title, description):
                    continue
                yield Vacancy(
                    source=self.code,
                    external_id=external_id,
                    url=safe_url(link),
                    title=title,
                    company=company,
                    location=item.get("region", ""),
                    is_remote=True,
                    description=description,
                    employment_type=item.get("type", ""),
                    apply_email=find_email(description),
                    posted_at=parse_date(item.get("pubDate")),
                    expires_at=parse_date(item.get("expires_at")),
                )


class WorkingNomads(Source):
    code = "workingnomads"
    name = "Working Nomads"
    home = "https://www.workingnomads.com"
    region = "Удалёнка"

    def fetch(self, client, known):
        for item in client.json(f"{self.home}/api/exposed_jobs/"):
            external_id = item["url"].rstrip("/").rsplit("/", 1)[-1]
            title, description = plain(item.get("title")), plain(item.get("description"))
            if not self.take(external_id) or not wanted(title, description):
                continue
            yield Vacancy(
                source=self.code,
                external_id=external_id,
                url=safe_url(item["url"]),
                title=title,
                company=plain(item.get("company_name")),
                location=plain(item.get("location")),
                is_remote=True,
                description=description,
                apply_email=find_email(description),
                posted_at=parse_date(item.get("pub_date")),
            )


class Djinni(Source):
    code = "djinni"
    name = "Djinni"
    home = "https://djinni.co"
    region = "Украина и удалёнка"
    queries = [{"primary_keyword": ".NET"}, {"primary_keyword": ".NET", "exp_level": "no_exp"},
               {"primary_keyword": "Fullstack"}, {"primary_keyword": "JavaScript"}]

    def fetch(self, client, known):
        for params in self.queries:
            for item in rss_items(client.get(f"{self.home}/jobs/rss/", params=params).content):
                link = item.get("link", "")
                match = re.search(r"/jobs/(\d+)", link)
                if not match or not self.take(match.group(1)):
                    continue
                external_id, title = match.group(1), plain(item.get("title"))
                if external_id in known:
                    yield external_id
                    continue
                yield self.build(external_id, link, title, item, job_posting(client.get(link).text))

    def build(self, external_id: str, link: str, title: str, item: dict, posting: dict) -> Vacancy:
        requirements = posting.get("applicantLocationRequirements") or []
        places = []
        for place in requirements if isinstance(requirements, list) else [requirements]:
            address = place.get("address")
            places.append(address.get("addressCountry", "") if isinstance(address, dict) else place.get("name", ""))
        names = ["Azerbaijan" if place == "AZ" else str(place) for place in places if place]
        description = plain(item.get("description"))
        return Vacancy(
            source=self.code,
            external_id=external_id,
            url=safe_url(link),
            title=title,
            company=(posting.get("hiringOrganization") or {}).get("name") or "",
            location=", ".join(names)[:380] or "Ukraine",
            is_remote=posting.get("jobLocationType") == "TELECOMMUTE",
            description=description,
            apply_email=find_email(description),
            posted_at=parse_date(item.get("pubDate")),
            expires_at=parse_date(posting.get("validThrough")),
        )


class Arbeitnow(Source):
    code = "arbeitnow"
    name = "Arbeitnow"
    home = "https://www.arbeitnow.com"
    region = "Германия и Европа"

    def fetch(self, client, known):
        for page in range(1, 6):
            items = client.json(f"{self.home}/api/job-board-api", params={"page": page}).get("data", [])
            for item in items:
                if not self.take(item["slug"]):
                    continue
                title, description = plain(item.get("title")), plain(item.get("description"))
                if not wanted(title, description):
                    continue
                suffix = " (remote)" if item.get("remote") else ""
                yield Vacancy(
                    source=self.code,
                    external_id=item["slug"][-200:],
                    url=safe_url(item.get("url")),
                    title=title,
                    company=plain(item.get("company_name")),
                    location=f"{plain(item.get('location'))}, Germany{suffix}",
                    description=description,
                    employment_type=", ".join(item.get("job_types") or []),
                    apply_email=find_email(description),
                    posted_at=parse_date(item.get("created_at")),
                )
            if not items:
                break


class HackerNews(Source):
    code = "hackernews"
    name = "Hacker News: Who is hiring"
    home = "https://news.ycombinator.com"
    region = "Весь мир"
    api = "https://hn.algolia.com/api/v1"

    def fetch(self, client, known):
        stories = client.json(
            f"{self.api}/search_by_date", params={"tags": "story,author_whoishiring", "hitsPerPage": 10}
        )
        story = next(hit for hit in stories["hits"] if "Who is hiring" in hit["title"])
        comments = client.json(
            f"{self.api}/search", params={"tags": f"comment,story_{story['objectID']}", "hitsPerPage": 1000}
        )
        for hit in comments["hits"]:
            if str(hit.get("parent_id")) != str(hit.get("story_id")) or not self.take(hit["objectID"]):
                continue
            text = plain(hit.get("comment_text"))
            header = text.split("\n", 1)[0]
            if not wanted(header, text):
                continue
            parts = [part.strip() for part in header.split("|") if part.strip()]
            title = next((part for part in parts[1:] if is_relevant_title(part)), header)
            link = re.search(r"https?://[^\s)>\]]+", text)
            yield Vacancy(
                source=self.code,
                external_id=hit["objectID"],
                url=f"{self.home}/item?id={hit['objectID']}",
                title=title[:380],
                company=parts[0][:200] if len(parts) > 1 else "",
                location=" | ".join(part for part in parts[1:] if part != title and "http" not in part)[:380],
                is_remote=bool(re.search(r"\bremote\b", header, re.I)),
                description=text,
                apply_email=find_email(text),
                apply_url=safe_url(link.group(0)) if link else "",
                posted_at=parse_date(hit.get("created_at")),
            )
