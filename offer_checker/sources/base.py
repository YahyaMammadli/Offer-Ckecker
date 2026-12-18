import json
import time
from collections.abc import Iterable

import httpx
from bs4 import BeautifulSoup

from ..models import Vacancy

USER_AGENT = "OfferChecker/1.0 (personal job search)"


def job_posting(page: str) -> dict:
    for script in BeautifulSoup(page, "lxml").find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "", strict=False)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("@type") == "JobPosting":
            return data
    return {}


class Client:
    def __init__(self, delay: float = 0.4):
        self.http = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "az,en;q=0.8"},
            timeout=httpx.Timeout(45.0, connect=15.0),
            follow_redirects=True,
        )
        self.delay = delay

    def get(self, url: str, **kwargs) -> httpx.Response:
        for attempt in range(3):
            time.sleep(self.delay)
            try:
                response = self.http.get(url, **kwargs)
            except httpx.TransportError:
                if attempt == 2:
                    raise
                time.sleep(2 * (attempt + 1))
                continue
            if response.status_code in (429, 502, 503) and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            response.raise_for_status()
            return response
        raise RuntimeError(f"No response from {url}")

    def json(self, url: str, **kwargs):
        return self.get(url, **kwargs).json()

    def close(self) -> None:
        self.http.close()


class Source:
    code = ""
    name = ""
    home = ""
    region = ""

    def __init__(self):
        self.found = 0
        self.seen: set[str] = set()
        self.warnings: list[str] = []

    def fetch(self, client: Client, known: set[str]) -> Iterable[Vacancy | str]:
        raise NotImplementedError

    def take(self, external_id: str) -> bool:
        if external_id in self.seen:
            return False
        self.seen.add(external_id)
        self.found += 1
        return True
