import json
import re
import threading
from pathlib import Path

from . import config, db, mailer
from .documents import convert_to_pdf, tailor_resume
from .letters import letter_language, resume_language, short_title, write_letter
from .scoring import Analysis
from .text import EMAIL

prepare_lock = threading.Lock()


class ActionError(RuntimeError):
    pass


def analysis_of(vacancy: dict) -> Analysis:
    return Analysis(**json.loads(vacancy["Analysis"]))


def prepare(vacancy_id: int) -> int:
    with prepare_lock:
        existing = db.query_one("SELECT Id FROM Applications WHERE VacancyId = ?", vacancy_id)
        if existing:
            return existing["Id"]
        vacancy = db.query_one("SELECT * FROM Vacancies WHERE Id = ?", vacancy_id)
        if not vacancy:
            raise ActionError("Вакансия не найдена")
        analysis = analysis_of(vacancy)
        cv_language, text_language = resume_language(analysis), letter_language(analysis)
        title = short_title(vacancy["Title"])
        name = re.sub(r"\W+", "_", config.load_letter("en")["name"]).strip("_")
        docx = config.OUTPUT_DIR / str(vacancy_id) / f"{name}_CV_{cv_language.upper()}.docx"
        pdf = docx.with_suffix(".pdf")
        changes = tailor_resume(cv_language, title, vacancy["Company"], analysis, docx)
        convert_to_pdf(docx, pdf)
        subject, letter = write_letter(text_language, vacancy["Title"], vacancy["Company"], analysis)
        method = "email" if vacancy["ApplyEmail"] else "form"
        return db.insert(
            "INSERT INTO Applications (VacancyId, Method, Status, ToEmail, Subject, LetterText, ResumeLanguage, "
            "LetterLanguage, ResumeDocx, ResumePdf, Changes) OUTPUT INSERTED.Id "
            "VALUES (?, ?, 'ready', ?, ?, ?, ?, ?, ?, ?, ?)",
            vacancy_id, method, vacancy["ApplyEmail"], subject, letter, cv_language, text_language,
            str(docx.relative_to(config.ROOT)), str(pdf.relative_to(config.ROOT)),
            json.dumps(changes, ensure_ascii=False),
        )


def edit(application_id: int, to_email: str, subject: str, letter: str) -> None:
    to_email, subject = to_email.strip(), re.sub(r"[\r\n]+", " ", subject).strip()
    if to_email and not EMAIL.fullmatch(to_email):
        raise ActionError("Некорректный email получателя")
    if not subject or not letter.strip():
        raise ActionError("Тема и письмо не могут быть пустыми")
    changed = db.execute(
        "UPDATE Applications SET ToEmail = ?, Subject = ?, LetterText = ?, Method = ? "
        "WHERE Id = ? AND Status IN ('ready', 'failed')",
        to_email, subject, letter, "email" if to_email else "form", application_id,
    )
    if not changed:
        raise ActionError("Этот отклик уже нельзя изменить")


def send(application_id: int) -> None:
    if not config.mail_ready():
        raise ActionError("Почта не настроена: заполните SMTP_USER и SMTP_PASSWORD в файле .env и перезапустите программу")
    claimed = db.execute(
        "UPDATE Applications SET Status = 'sending', Error = NULL "
        "WHERE Id = ? AND Status IN ('ready', 'failed') AND ToEmail <> ''",
        application_id,
    )
    if not claimed:
        raise ActionError("Отклик уже отправлен или в нём нет email")
    application = db.query_one("SELECT * FROM Applications WHERE Id = ?", application_id)
    try:
        message = mailer.build_message(
            config.load_letter(application["LetterLanguage"])["name"],
            application["ToEmail"],
            application["Subject"],
            application["LetterText"],
            config.ROOT / Path(application["ResumePdf"]),
        )
        mailer.send(message)
    except Exception as error:
        db.execute(
            "UPDATE Applications SET Status = 'failed', Error = ? WHERE Id = ?", str(error)[:1000], application_id
        )
        raise ActionError(f"Письмо не отправлено: {error}") from error
    db.execute(
        "UPDATE Applications SET Status = 'sent', SentAt = SYSDATETIME(), MessageId = ? WHERE Id = ?",
        str(message["Message-ID"]), application_id,
    )


def mark(application_id: int, status: str) -> None:
    allowed = {"sent": ("ready", "failed"), "skipped": ("ready", "failed"), "ready": ("skipped",)}
    if status not in allowed:
        raise ActionError("Неизвестный статус")
    marks = ", ".join("?" for _ in allowed[status])
    sent_at = "SYSDATETIME()" if status == "sent" else "NULL"
    method = ", Method = 'form'" if status == "sent" else ""
    changed = db.execute(
        f"UPDATE Applications SET Status = ?, SentAt = {sent_at}{method} WHERE Id = ? AND Status IN ({marks})",
        status, application_id, *allowed[status],
    )
    if not changed:
        raise ActionError("Статус отклика уже изменился, обновите страницу")


def set_outcome(application_id: int, outcome: str) -> None:
    if outcome not in {"", "replied", "interview", "offer", "rejected"}:
        raise ActionError("Неизвестный результат")
    if not db.execute("UPDATE Applications SET Outcome = ? WHERE Id = ? AND Status = 'sent'", outcome, application_id):
        raise ActionError("Результат можно указать только для отправленного отклика")


def auto_send(daily_limit: int) -> None:
    if not config.mail_ready():
        return
    sent = db.query_one(
        "SELECT COUNT(*) AS Total FROM Applications WHERE Method = 'email' AND Status = 'sent' "
        "AND CAST(SentAt AS DATE) = CAST(SYSDATETIME() AS DATE)"
    )["Total"]
    rows = db.query(
        "SELECT a.Id FROM Applications a JOIN Vacancies v ON v.Id = a.VacancyId "
        "WHERE a.Status = 'ready' AND a.Method = 'email' AND v.Decision = 'match' "
        "ORDER BY v.Chance DESC"
    )
    for row in rows[:max(0, daily_limit - sent)]:
        try:
            send(row["Id"])
        except ActionError:
            continue
