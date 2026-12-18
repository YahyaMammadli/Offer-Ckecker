import hashlib
import re
from dataclasses import dataclass
from datetime import datetime


@dataclass
class Vacancy:
    source: str
    external_id: str
    url: str
    title: str
    company: str = ""
    location: str = ""
    country: str = ""
    is_remote: bool = False
    description: str = ""
    employment_type: str = ""
    apply_email: str = ""
    apply_url: str = ""
    posted_at: datetime | None = None
    expires_at: datetime | None = None

    @property
    def fingerprint(self) -> str:
        key = re.sub(r"[\W_]+", "", f"{self.company}{self.title}".casefold())
        return hashlib.sha256(key.encode("utf-8")).hexdigest()
