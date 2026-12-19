import json
import time
from datetime import datetime, timedelta

import httpx
import pytest

from offer_checker.sources import (
    ALL_SOURCES, Arbeitnow, Ashby, BossAz, Djinni, Greenhouse, HackerNews, HelloJobAz, Himalayas, Jobicy, JobSearchAz,
    Lever, RemoteOk, WeWorkRemotely, WorkingNomads,
)
from offer_checker.sources.base import Client, job_posting

LETTER = "We use C# and SQL. Send your CV to jobs@acme.com"


class FakeClient:
    def __init__(self, pages: dict):
        self.pages, self.requests = pages, []

    def get(self, url, params=None, headers=None):
        self.requests.append((url, params or {}))
        page = self.pages.get(url, "")
        if callable(page):
            page = page(params or {})
        if isinstance(page, Exception):
            raise page
        content = page if isinstance(page, str) else json.dumps(page)
        return httpx.Response(200, content=content.encode())

    def json(self, url, **kwargs):
        return self.get(url, **kwargs).json()

    def count(self, url):
        return sum(1 for requested, _ in self.requests if requested == url)


def run(source_class, pages, known=()):
    source, client = source_class(), FakeClient(pages)
    return list(source.fetch(client, set(known))), source, client


def posting(**values):
    data = {
        "@type": "JobPosting", "title": "C# Developer", "description": f"<p>{LETTER}</p>",
        "hiringOrganization": {"name": "Acme"}, "datePosted": "2026-12-01", "validThrough": "2027-01-10", **values,
    }
    return f'<html><script type="application/ld+json">{json.dumps(data)}</script></html>'


def rss(*items):
    rows = "".join(
        "<item>" + "".join(f"<{name}>{value}</{name}>" for name, value in item.items()) + "</item>" for item in items
    )
    return f'<?xml version="1.0"?><rss><channel>{rows}</channel></rss>'


def test_every_source_is_described():
    codes = [source.code for source in ALL_SOURCES]
    assert len(codes) == len(set(codes)) == 14
    assert all(source.name and source.region and source.home.startswith("https://") for source in ALL_SOURCES)


def test_job_posting_skips_broken_and_other_data():
    script = '<script type="application/ld+json">{}</script>'
    page = script.replace("{}", "{broken") + script.replace("{}", '{"@type": "Person"}')
    assert job_posting(page) == {}
    assert job_posting(page + posting())["title"] == "C# Developer"


def jobsearch_pages(**detail):
    now = datetime.now()
    api = JobSearchAz.api
    items = [
        {"id": 1, "slug": "dev-1", "title": "C# proqramçı", "created_at": now.isoformat()},
        {"id": 2, "slug": "old-2", "title": "Developer", "created_at": (now - timedelta(days=60)).isoformat()},
        {"id": 3, "slug": "cook-3", "title": "Aşpaz", "created_at": now.isoformat()},
        {"id": 4, "slug": "dev-4", "title": "Backend developer", "created_at": now.isoformat()},
    ]
    values = {
        "title": "C# proqramçı", "text": f"<p>{LETTER}</p>", "company": {"title": "Acme", "email": ["hr@acme.az"]},
        "deadline_at": "2027-01-10", **detail,
    }
    return {api: {"items": items}, f"{api}/dev-1": values}


def test_jobsearch():
    items, source, client = run(JobSearchAz, jobsearch_pages(request_type="show_email"), known={"4"})
    vacancy, known = items
    assert known == "4"
    assert source.found == 4
    assert (vacancy.external_id, vacancy.company, vacancy.country) == ("1", "Acme", "AZ")
    assert vacancy.url == "https://jobsearch.az/vacancies/dev-1"
    assert vacancy.apply_email == "hr@acme.az"
    assert vacancy.expires_at == datetime(2027, 1, 10)
    assert client.count(f"{JobSearchAz.api}/dev-1") == 1
    assert client.count(f"{JobSearchAz.api}/dev-4") == client.count(f"{JobSearchAz.api}/old-2") == 0


def test_jobsearch_hides_company_and_reads_email_from_text():
    pages = jobsearch_pages(request_type="show_link", apply_link="https://acme.az/apply", hide_company=True)
    vacancy = run(JobSearchAz, pages, known={"4"})[0][0]
    assert (vacancy.company, vacancy.apply_email, vacancy.apply_url) == ("", "jobs@acme.com", "https://acme.az/apply")


def test_hellojob():
    home = HelloJobAz.home
    slugs = ("net-developer-1", "satici-2", "developer-3", "backend-4")
    items, source, _ = run(HelloJobAz, {
        f"{home}/vakansiyalar": " ".join(f"https://www.hellojob.az/vakansiya/{slug}" for slug in slugs),
        f"{home}/vakansiya/net-developer-1":
            posting(jobLocationType="TELECOMMUTE") + '<a href="https://acme.az/form" data-at="1">',
        f"{home}/vakansiya/developer-3": "<html></html>",
    }, known={"backend-4"})
    vacancy, known = items
    assert known == "backend-4"
    assert (vacancy.title, vacancy.company, vacancy.is_remote) == ("C# Developer", "Acme", True)
    assert (vacancy.apply_email, vacancy.apply_url) == ("jobs@acme.com", "https://acme.az/form")
    assert len(source.warnings) == 1 and "developer-3" in source.warnings[0]


def test_boss():
    home = BossAz.home
    listing = (
        '<a href="/vacancies/1">C# Developer</a><a href="/vacancies/2">Developer Aktiv deyil</a>'
        '<a href="/vacancies/3">Mühasib</a><a href="/vacancies/new">Developer</a><a href="/vacancies/4">Developer</a>'
        '<a href="/vacancies/5">Developer</a>'
    )
    items, source, _ = run(BossAz, {
        f"{home}/search/vacancies": listing, f"{home}/vacancies/1": posting(), f"{home}/vacancies/5": "",
    }, known={"4"})
    assert [item if isinstance(item, str) else item.external_id for item in items] == ["1", "4"]
    assert items[0].expires_at == datetime(2027, 1, 10)
    assert len(source.warnings) == 1


@pytest.fixture
def one_company(monkeypatch):
    for source in (Greenhouse, Lever, Ashby):
        monkeypatch.setattr(source, "companies", ["acme"])


def test_greenhouse(one_company):
    jobs = [
        {
            "id": 1, "title": "Software Engineer", "absolute_url": "https://acme.com/1",
            "content": "&lt;p&gt;C# and SQL&lt;/p&gt;", "location": {"name": "Remote, EMEA"},
            "first_published": "2026-12-01T00:00:00Z",
        },
        {"id": 2, "title": "Accountant"},
        {"id": 3, "title": "Backend Engineer"},
    ]
    items, source, _ = run(Greenhouse, {f"{Greenhouse.api}/acme/jobs": {"jobs": jobs}}, known={"3"})
    vacancy, known = items
    assert (known, source.found) == ("3", 3)
    assert (vacancy.company, vacancy.description, vacancy.is_remote) == ("Acme", "C# and SQL", True)
    assert vacancy.posted_at == datetime(2026, 12, 1)


def test_lever(one_company):
    job = {
        "id": "a1", "text": "Backend Developer", "hostedUrl": "https://jobs.lever.co/acme/a1",
        "applyUrl": "https://jobs.lever.co/acme/a1/apply", "workplaceType": "remote",
        "categories": {"location": "Baku", "commitment": "Internship"}, "descriptionPlain": "About us",
        "lists": [{"text": "Skills", "content": "<li>C#</li>"}], "createdAt": 1_700_000_000_000,
    }
    vacancy = run(Lever, {"https://api.lever.co/v0/postings/acme": [job]})[0][0]
    assert vacancy.description == "About us\nSkills\n• C#"
    assert (vacancy.location, vacancy.employment_type, vacancy.is_remote) == ("Baku", "Internship", True)
    assert vacancy.apply_url.endswith("/apply")


def test_ashby_skips_unlisted_jobs(one_company):
    job = {
        "id": "b1", "title": "Software Engineer", "jobUrl": "https://jobs.ashbyhq.com/b1",
        "descriptionHtml": "<p>C#</p>", "isRemote": True,
    }
    jobs = [job, {**job, "id": "b2", "isListed": False}]
    items, source, _ = run(Ashby, {"https://api.ashbyhq.com/posting-api/job-board/acme": {"jobs": jobs}})
    assert [item.external_id for item in items] == ["b1"]
    assert (items[0].description, items[0].is_remote, source.found) == ("C#", True, 1)


def test_one_broken_company_does_not_stop_the_board(monkeypatch):
    monkeypatch.setattr(Greenhouse, "companies", ["acme", "gone"])
    items, source, _ = run(Greenhouse, {
        f"{Greenhouse.api}/acme/jobs": {"jobs": [{"id": 1, "title": "Software Engineer"}]},
        f"{Greenhouse.api}/gone/jobs": httpx.ConnectError("down"),
    })
    assert len(items) == 1
    assert source.warnings == ["gone: ConnectError"]


def test_board_fails_when_all_companies_fail(one_company):
    with pytest.raises(RuntimeError, match="acme: ConnectError"):
        run(Greenhouse, {f"{Greenhouse.api}/acme/jobs": httpx.ConnectError("down")})


def test_remoteok():
    rows = [
        {"legal": "terms"},
        {
            "id": 1, "position": "Backend Engineer", "company": "Acme", "location": "Worldwide", "description": LETTER,
            "url": "https://remoteok.com/1", "apply_url": "javascript:bad()", "date": "2026-12-01T00:00:00+00:00",
        },
        {"id": 2, "position": "Sales Manager", "description": "Sell things"},
        {"id": 3, "position": "Consultant", "description": "ASP.NET projects"},
    ]
    items, source, _ = run(RemoteOk, {f"{RemoteOk.home}/api": rows})
    assert [item.external_id for item in items] == ["1", "3"]
    assert source.found == 3
    assert (items[0].apply_email, items[0].apply_url, items[0].is_remote) == ("jobs@acme.com", "", True)


def test_jobicy_counts_repeated_jobs_once():
    job = {
        "id": 1, "jobTitle": "C# Developer", "jobDescription": LETTER, "companyName": "Acme &amp; Co",
        "jobGeo": "Anywhere", "jobType": ["Full-Time", "Contract"], "url": "https://jobicy.com/1",
    }
    items, source, client = run(Jobicy, {f"{Jobicy.home}/api/jobs": {"jobs": [job]}})
    assert (len(items), source.found, len(client.requests)) == (1, 1, 3)
    assert (items[0].company, items[0].employment_type) == ("Acme & Co", "Full-Time, Contract")


def test_himalayas_reads_next_page_only_after_a_full_one(monkeypatch):
    monkeypatch.setattr(Himalayas, "queries", ["asp.net"])

    def page(params):
        size = 20 if params["page"] == 1 else 1
        return {"jobs": [{
            "guid": f"https://himalayas.app/jobs/{params['page']}-{number}", "title": "C# Developer",
            "description": "Work", "locationRestrictions": ["Azerbaijan", "Georgia"],
        } for number in range(size)]}

    items, _, client = run(Himalayas, {f"{Himalayas.home}/jobs/api/search": page})
    assert [params["page"] for _, params in client.requests] == [1, 2]
    assert len(items) == 21
    assert (items[0].external_id, items[0].location) == ("1-0", "Azerbaijan, Georgia")


def test_weworkremotely():
    jobs = f"{WeWorkRemotely.home}/remote-jobs"
    feed = rss(
        {"title": "Acme: Backend Developer", "link": f"{jobs}/acme-dev", "region": "Anywhere", "description": "C#"},
        {"title": "Full Stack Developer", "link": f"{jobs}/dev"},
        {"title": "Acme: Writer", "link": f"{jobs}/writer"},
    )
    empty = rss()
    items, source, _ = run(WeWorkRemotely, {
        f"{WeWorkRemotely.home}/{name}": feed if name == "remote-jobs.rss" else empty for name in WeWorkRemotely.feeds
    })
    assert [(item.company, item.title) for item in items] == [
        ("Acme", "Backend Developer"), ("", "Full Stack Developer"),
    ]
    assert (source.found, items[0].location) == (3, "Anywhere")


def test_working_nomads():
    rows = [
        {"url": f"{WorkingNomads.home}/job/go/77/", "title": "Python Developer", "company_name": "Acme"},
        {"url": f"{WorkingNomads.home}/job/go/78/", "title": "Designer"},
    ]
    items, source, _ = run(WorkingNomads, {f"{WorkingNomads.home}/api/exposed_jobs/": rows})
    assert [(item.external_id, item.company) for item in items] == [("77", "Acme")]
    assert source.found == 2


def test_djinni(monkeypatch):
    monkeypatch.setattr(Djinni, "queries", [{"primary_keyword": ".NET"}])
    link = f"{Djinni.home}/jobs/10-net-developer/"
    feed = rss(
        {"title": ".NET Developer", "link": link, "description": LETTER},
        {"title": "QA", "link": f"{Djinni.home}/jobs/11-qa/"},
    )
    places = [{"address": {"addressCountry": "AZ"}}, {"name": "Poland"}]
    page = posting(jobLocationType="TELECOMMUTE", applicantLocationRequirements=places)
    items, _, client = run(Djinni, {f"{Djinni.home}/jobs/rss/": feed, link: page}, known={"11"})
    vacancy, known = items
    assert known == "11"
    assert (vacancy.company, vacancy.location, vacancy.is_remote) == ("Acme", "Azerbaijan, Poland", True)
    assert len(client.requests) == 2


def test_djinni_without_page_data():
    vacancy = Djinni().build("10", "https://djinni.co/jobs/10", ".NET Developer", {"description": "C#"}, {})
    assert (vacancy.company, vacancy.location, vacancy.is_remote) == ("", "Ukraine", False)


def test_arbeitnow_stops_on_an_empty_page():
    job = {
        "slug": "dev-1", "title": "Software Developer", "company_name": "Acme", "location": "Berlin", "remote": True,
        "created_at": 1_700_000_000, "job_types": ["Internship"],
    }
    items, _, client = run(Arbeitnow, {
        f"{Arbeitnow.home}/api/job-board-api": lambda params: {"data": [job] if params["page"] == 1 else []},
    })
    assert len(client.requests) == 2
    assert (items[0].location, items[0].employment_type) == ("Berlin, Germany (remote)", "Internship")


def test_hackernews():
    def comment(number, text, parent="50"):
        return {"objectID": str(number), "parent_id": parent, "story_id": "50", "comment_text": text}

    stories = [
        {"title": "Ask HN: Who wants to be hired?", "objectID": "49"},
        {"title": "Ask HN: Who is hiring?", "objectID": "50"},
    ]
    comments = [
        comment(1, f"Acme | Backend Engineer | Berlin | REMOTE | https://acme.com<p>{LETTER}"),
        comment(2, "Is this remote? Software engineer here", parent="1"),
        comment(3, "Acme | Cook | Berlin"),
        comment(4, "Looking for a software engineer"),
    ]
    api = HackerNews.api
    items, source, client = run(HackerNews, {
        f"{api}/search_by_date": {"hits": stories}, f"{api}/search": {"hits": comments},
    })
    assert client.requests[1][1]["tags"] == "comment,story_50"
    assert [item.external_id for item in items] == ["1", "4"]
    assert source.found == 3
    vacancy = items[0]
    assert (vacancy.title, vacancy.company, vacancy.location) == ("Backend Engineer", "Acme", "Berlin | REMOTE")
    assert (vacancy.is_remote, vacancy.apply_email, vacancy.apply_url) == (True, "jobs@acme.com", "https://acme.com")
    assert items[1].company == ""


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda seconds: None)

    def connect(*answers):
        queue, requests = list(answers), []

        def handler(request):
            requests.append(request)
            answer = queue.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return httpx.Response(answer, json={"ok": True})

        client = Client()
        headers = client.http.headers
        client.close()
        client.http = httpx.Client(transport=httpx.MockTransport(handler), headers=headers)
        return client, requests

    return connect


@pytest.mark.parametrize("answers", [(200,), (429, 200), (503, 502, 200), (httpx.ConnectError("down"), 200)])
def test_client_repeats_temporary_errors(web, answers):
    client, requests = web(*answers)
    assert client.json("https://example.com/api") == {"ok": True}
    assert len(requests) == len(answers)
    assert "@" not in requests[0].headers["user-agent"]


@pytest.mark.parametrize("answers, error", [
    ((404,), httpx.HTTPStatusError),
    ((503, 503, 503), httpx.HTTPStatusError),
    ((httpx.ConnectError("down"),) * 3, httpx.ConnectError),
])
def test_client_gives_up(web, answers, error):
    client, requests = web(*answers)
    with pytest.raises(error):
        client.get("https://example.com/api")
    assert len(requests) == len(answers)
