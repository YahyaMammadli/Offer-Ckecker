import json
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

OUTPUT_DIR = ROOT / "output"
PRIVATE_DIR = ROOT / "private"
EXAMPLES_DIR = ROOT / "examples"
WEB_DIR = ROOT / "web"

DB_SERVER = os.getenv("DB_SERVER", r"localhost\SQLEXPRESS")
DB_NAME = os.getenv("DB_NAME", "OfferChecker")
DB_DRIVER = os.getenv("DB_DRIVER", "ODBC Driver 18 for SQL Server")
DB_USER = os.getenv("DB_USER", "")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
APP_PORT = int(os.getenv("APP_PORT", "8600"))

CV_FILES = {
    "en": ROOT / os.getenv("CV_EN", "cv-en.docx"),
    "az": ROOT / os.getenv("CV_AZ", "cv-az.docx"),
}

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").replace(" ", "")
IMAP_HOST = os.getenv("IMAP_HOST", "imap.gmail.com")
IMAP_PORT = int(os.getenv("IMAP_PORT", "993"))


def mail_ready() -> bool:
    return bool(SMTP_USER and SMTP_PASSWORD)


def load_json(name: str) -> dict:
    return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))


def load_letter(language: str) -> dict:
    private = PRIVATE_DIR / f"letter.{language}.json"
    path = private if private.exists() else EXAMPLES_DIR / f"letter.{language}.json"
    return json.loads(path.read_text(encoding="utf-8"))
