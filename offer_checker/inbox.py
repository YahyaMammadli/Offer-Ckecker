import email
import imaplib
import logging
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.policy import default as default_policy
from email.utils import parseaddr, parsedate_to_datetime

from bs4 import BeautifulSoup

from . import config, db
from .text import plain

log = logging.getLogger("offer_checker")
check_lock = threading.Lock()
state: dict = {"checked_at": None, "error": ""}

HEADERS = "FROM TO SUBJECT DATE MESSAGE-ID IN-REPLY-TO REFERENCES AUTO-SUBMITTED"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
LONGEST_WAIT = timedelta(days=120)
MAX_BYTES = 2_000_000
PUBLIC_DOMAINS = {
    "gmail.com", "googlemail.com", "mail.ru", "bk.ru", "inbox.ru", "list.ru", "yandex.ru", "yandex.com", "ya.ru",
    "rambler.ru", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "proton.me", "protonmail.com",
    "box.az",
}
COMPANY_FORMS = re.compile(
    r"\b(mmc|asc|qsc|llc|ltd|inc|gmbh|ag|corp|co|company|group|limited|şirkəti|bank)\b|[^\w\s]", re.I
)
HIRING = re.compile(
    r"appl(?:y|ying|ication|ied)|candida|interview|recruit|hiring|talent|career|vacancy|resume|\bcv\b|\bhr\b"
    r"|müraciət|namizəd|müsahibə|vakansiya|отклик|ваканси|собеседован|кандидат|резюме",
    re.I,
)
BOUNCE_SENDER = re.compile(r"^(mailer-daemon|postmaster)@", re.I)
BOUNCE_FINAL = re.compile(r"\b5\.\d\.\d\b|action:\s*failed|address not found|permanent|couldn't be delivered|не доставлено", re.I)
ROBOT_SENDER = re.compile(r"^(no-?reply|do-?not-?reply|notifications?|noreply)", re.I)
QUOTE_START = re.compile(
    r"^(?:>.*|On .{5,200}wrote:|.{5,200}(?:yazdı|yazıb|написал\(а\)|написала?|пишет):|-{2,}\s*(?:Original|Forwarded).*|_{10,})\s*$",
    re.I | re.M,
)

REJECTED = re.compile(
    r"regret to inform|not (?:be )?(?:moving|move|proceed\w*|progress\w*) (?:forward|further|with your)|(?:have|has|been) not been selected"
    r"|not (?:been )?(?:selected|successful|shortlisted)|unsuccessful|position (?:has been|is) (?:already )?(?:filled|closed)"
    r"|(?:move|moving|proceed|proceeding|go) (?:forward |ahead )?with (?:other|another)"
    r"|uyğun (?:görülmə|hesab edilmə|gəlmə)|seçilmə(?:d|mis)|mənfi (?:cavab|qərar)|vakansiya (?:artıq )?bağlan|digər namizəd"
    r"|вынужден\w* отказ|не готовы (?:продолжить|пригласить|предложить)|другого кандидата|вакансия (?:уже )?закрыта|не подош",
    re.I,
)
SOFT_REJECTED = re.compile(r"unfortunately|təəssüf|к сожалению", re.I)
OFFERED = re.compile(
    r"(?:pleased|happy|glad|delighted|excited) to (?:offer|extend)|offer letter|formal offer|iş təklifi(?:ni)? (?:göndər|təqdim|təklif)"
    r"|sizə iş təklif|рады предложить вам|предложение о работе|направляем (?:вам )?оффер",
    re.I,
)
INVITED = re.compile(
    r"(?:would like|'d like|want|love|pleased|happy) to (?:invite|schedule|set up|arrange|meet|speak|talk|have a (?:call|chat))"
    r"|invite you (?:to|for)|calendly\.com|schedule (?:a|an|your) (?:call|interview|meeting)|when are you available"
    r"|are you available|your availability|müsahibəyə (?:dəvət|gəl|çağır)|görüşə (?:dəvət|gəl)|sizi .{0,60}dəvət ed"
    r"|müsahibə(?:niz)? .{0,60}(?:saat|tarix|keçiril)|приглашаем вас|пригласить вас|когда вам удобно|удобно (?:созвониться|встретиться)",
    re.I,
)
CONDITIONAL = re.compile(r"\b(?:if|should) (?:you|your|we|there)\b|uyğun (?:olduğu|gəldiyi|olar)|əgər|\bв случае|\bесли\b", re.I)
RECEIVED = re.compile(
    r"(?:have |has been |we've |successfully )received|thank(?:s| you) for (?:your |the )?(?:appl|interest|submi)"
    r"|application (?:was|has been|is) (?:received|submitted|under review)|müraciətiniz (?:qəbul|qeydə|daxil)"
    r"|müraciət\w* (?:üçün|görə) təşəkkür|automatic reply|out of office|avtomatik cavab|автоматический ответ|ваш отклик (?:получен|принят)",
    re.I,
)

OUTCOMES = {"rejected": "rejected", "offer": "offer", "interview": "interview", "replied": "replied"}


@dataclass
class Letter:
    message_id: str
    sender: str
    sender_name: str
    subject: str
    received_at: datetime
    references: str
    automatic: bool

    @property
    def domain(self) -> str:
        return self.sender.rsplit("@", 1)[-1]


class Mailbox:
    def __enter__(self):
        self.server = imaplib.IMAP4_SSL(config.IMAP_HOST, config.IMAP_PORT, timeout=60)
        try:
            self.server.login(config.SMTP_USER, config.SMTP_PASSWORD)
        except BaseException:
            self.server.shutdown()
            raise
        return self

    def __exit__(self, *_):
        try:
            self.server.logout()
        except (imaplib.IMAP4.error, OSError):
            pass

    def folders(self) -> list[str]:
        everything, junk = "INBOX", []
        for line in self.server.list()[1] or []:
            text = line.decode("ascii", "replace") if isinstance(line, bytes) else ""
            match = re.match(r'\((?P<flags>[^)]*)\) (?:"[^"]*"|NIL) (?P<name>.+)$', text)
            if not match:
                continue
            if "\\All" in match["flags"]:
                everything = match["name"]
            elif "\\Junk" in match["flags"]:
                junk.append(match["name"])
        return [everything, *junk]

    def open(self, folder: str) -> bool:
        return self.server.select(folder, readonly=True)[0] == "OK"

    def search(self, since: datetime) -> list[str]:
        day = f"{since.day:02d}-{MONTHS[since.month - 1]}-{since.year}"
        data = self.server.uid("SEARCH", None, "SINCE", day)[1]
        return data[0].decode().split() if data and data[0] else []

    def headers(self, uids: list[str]):
        for start in range(0, len(uids), 200):
            chunk = ",".join(uids[start:start + 200])
            for part in self.server.uid("FETCH", chunk, f"(UID BODY.PEEK[HEADER.FIELDS ({HEADERS})])")[1] or []:
                if isinstance(part, tuple):
                    uid = re.search(rb"UID (\d+)", part[0])
                    if uid:
                        yield uid.group(1).decode(), part[1]

    def message(self, uid: str) -> bytes:
        data = self.server.uid("FETCH", uid, f"(BODY.PEEK[]<0.{MAX_BYTES}>)")[1] or []
        return next((part[1] for part in data if isinstance(part, tuple)), b"")


def header_text(message: EmailMessage, name: str) -> str:
    try:
        return re.sub(r"\s+", " ", str(message.get(name, ""))).strip()
    except (ValueError, LookupError, IndexError, AttributeError):
        return ""


def read_letter(raw: bytes) -> Letter:
    message = email.message_from_bytes(raw, policy=default_policy)
    name, address = parseaddr(header_text(message, "From"))
    try:
        received = parsedate_to_datetime(header_text(message, "Date"))
        received = received.astimezone().replace(tzinfo=None) if received.tzinfo else received
    except (TypeError, ValueError, OverflowError, OSError):
        received = datetime.now()
    submitted = header_text(message, "Auto-Submitted").lower()
    return Letter(
        message_id=header_text(message, "Message-ID")[:300],
        sender=address.strip().lower()[:200],
        sender_name=name[:200],
        subject=header_text(message, "Subject")[:400],
        received_at=received.replace(microsecond=0),
        references=f"{header_text(message, 'In-Reply-To')} {header_text(message, 'References')}",
        automatic=bool(submitted and submitted != "no") or bool(ROBOT_SENDER.search(address)),
    )


def full_text(raw: bytes) -> str:
    message = email.message_from_bytes(raw, policy=default_policy)
    try:
        part = message.get_body(("plain", "html"))
        content = part.get_content() if part else ""
    except (LookupError, ValueError, AttributeError, KeyError):
        return ""
    if part and part.get_content_type() == "text/html":
        soup = BeautifulSoup(content, "lxml")
        for quote in soup.select("blockquote, .gmail_quote, #divRplyFwdMsg ~ *"):
            quote.decompose()
        content = plain(str(soup))
    return content.replace("\r", "").replace("\x00", "").strip()


def without_quote(text: str) -> str:
    quote = QUOTE_START.search(text)
    answer = text[:quote.start()] if quote else text
    return answer.strip()[:20000]


def classify(subject: str, text: str, automatic: bool) -> str:
    body = f"{subject}\n{text}"
    acknowledged = bool(RECEIVED.search(body))
    if REJECTED.search(body) or (SOFT_REJECTED.search(body) and not acknowledged):
        return "rejected"
    if OFFERED.search(body):
        return "offer"
    sentences = re.split(r"(?<=[.!?])\s+|\n+", body)
    if any(INVITED.search(sentence) and not CONDITIONAL.search(sentence) for sentence in sentences):
        return "interview"
    return "auto" if automatic or acknowledged else "replied"


def company_key(name: str) -> str:
    return " ".join(COMPANY_FORMS.sub(" ", name.lower()).split())


def match_application(letter: Letter, applications: list[dict]) -> tuple[dict, str] | None:
    sent = [item for item in applications if item["SentAt"] - timedelta(days=1) <= letter.received_at]
    for item in sent:
        if item["MessageId"] and item["MessageId"] in letter.references:
            return item, "thread"
    for item in sent:
        if item["ToEmail"] and item["Method"] == "email":
            recipient = item["ToEmail"].lower()
            domain = recipient.rsplit("@", 1)[-1]
            if letter.sender == recipient or (domain not in PUBLIC_DOMAINS and same_domain(letter.domain, domain)):
                return item, "address"
    where = f"{letter.sender_name} {letter.sender} {letter.subject}".lower()
    if not HIRING.search(where):
        return None
    named = [
        item for item in sent
        if len(key := company_key(item["Company"])) >= 4 and re.search(rf"(?<!\w){re.escape(key)}(?!\w)", where)
    ]
    exact = [item for item in named if item["Title"].lower() in letter.subject.lower()]
    return ((exact or named)[0], "company") if named else None


def same_domain(first: str, second: str) -> bool:
    return first == second or first.endswith(f".{second}") or second.endswith(f".{first}")


def save(letter: Letter, application: dict, matched_by: str, kind: str, text: str) -> None:
    with db.connect() as connection:
        connection.execute(
            "INSERT INTO Replies (ApplicationId, MessageId, FromEmail, FromName, Subject, Body, ReceivedAt, Kind, "
            "MatchedBy) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            application["Id"], letter.message_id, letter.sender, letter.sender_name, letter.subject, text,
            letter.received_at, kind, matched_by,
        )
        if kind == "bounce":
            connection.execute(
                "UPDATE Applications SET Status = 'failed', SentAt = NULL, "
                "Error = N'Письмо не доставлено. Проверьте адрес получателя.' WHERE Id = ? AND Status = 'sent'",
                application["Id"],
            )
        elif kind in OUTCOMES:
            connection.execute(
                "UPDATE Applications SET Outcome = ? WHERE Id = ? AND Status = 'sent' "
                "AND (? <> 'replied' OR Outcome = '')",
                OUTCOMES[kind], application["Id"], kind,
            )


def process(mailbox, uid: str, letter: Letter, applications: list[dict]) -> bool:
    if BOUNCE_SENDER.search(letter.sender):
        raw = mailbox.message(uid).decode("utf-8", "replace")
        application = next(
            (item for item in applications if item["MessageId"] and item["MessageId"] in f"{letter.references} {raw}"), None
        )
        if not application or not BOUNCE_FINAL.search(raw):
            return False
        save(letter, application, "thread", "bounce", full_text(raw.encode())[:20000])
        return True
    found = match_application(letter, applications)
    if not found:
        return False
    application, matched_by = found
    text = without_quote(full_text(mailbox.message(uid)))
    save(letter, application, matched_by, classify(letter.subject, text, letter.automatic), text)
    return True


def read_replies() -> int:
    applications = db.query(
        "SELECT a.Id, a.Method, a.ToEmail, a.MessageId, a.SentAt, v.Company, v.Title FROM Applications a "
        "JOIN Vacancies v ON v.Id = a.VacancyId WHERE a.Status = 'sent' AND a.SentAt >= ? ORDER BY a.SentAt DESC",
        datetime.now() - LONGEST_WAIT,
    )
    if not applications:
        with Mailbox():
            return 0
    since = min(item["SentAt"] for item in applications)
    if state["checked_at"]:
        since = max(since, state["checked_at"] - timedelta(days=3))
    seen = {row["MessageId"] for row in db.query("SELECT MessageId FROM Replies")}
    own = config.SMTP_USER.lower()
    added = 0
    with Mailbox() as mailbox:
        for folder in mailbox.folders():
            if not mailbox.open(folder):
                continue
            letters = [(uid, read_letter(raw)) for uid, raw in mailbox.headers(mailbox.search(since - timedelta(days=1)))]
            for uid, letter in sorted(letters, key=lambda pair: pair[1].received_at):
                if not letter.message_id or letter.message_id in seen or letter.sender == own:
                    continue
                if process(mailbox, uid, letter, applications):
                    seen.add(letter.message_id)
                    added += 1
    return added


def check() -> int:
    if not config.mail_ready() or not check_lock.acquire(blocking=False):
        return 0
    started = datetime.now()
    try:
        added = read_replies()
        state.update(checked_at=started, error="")
        return added
    except imaplib.IMAP4.error as error:
        log.warning("Mailbox error: %s", error)
        state["error"] = "Не удалось войти в почту для чтения ответов. Проверьте SMTP_USER и SMTP_PASSWORD в файле .env."
        return 0
    except OSError as error:
        log.warning("Mailbox is not available: %s", error)
        state["error"] = "Почтовый сервер недоступен, ответы не прочитаны. Программа попробует ещё раз."
        return 0
    finally:
        check_lock.release()


def is_due(now: datetime, minutes: int = 15) -> bool:
    last = state.get("tried_at")
    if config.mail_ready() and (not last or now - last >= timedelta(minutes=minutes)):
        state["tried_at"] = now
        return True
    return False
