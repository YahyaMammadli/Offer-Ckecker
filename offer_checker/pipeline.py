import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import applications, db
from .models import Vacancy
from .scoring import Analysis, analyze, decide
from .sources import ALL_SOURCES
from .sources.base import Client

log = logging.getLogger("offer_checker")
run_lock = threading.Lock()


def is_running() -> bool:
    return run_lock.locked()


def collect(source_class, known: set[str]) -> tuple:
    source, client, items, error = source_class(), Client(), [], None
    try:
        for item in source.fetch(client, known):
            items.append(item)
    except Exception as failure:
        log.exception("Source %s failed", source.code)
        error = f"{type(failure).__name__}: {failure}"[:900]
    finally:
        client.close()
    if not error and source.warnings:
        error = "; ".join(source.warnings)[:900]
    return source, items, error


def save_vacancy(connection, source_id: int, vacancy: Vacancy, settings: dict) -> bool:
    external_id = vacancy.external_id[:200]
    seen = connection.execute(
        "UPDATE Vacancies SET LastSeenAt = SYSDATETIME() WHERE SourceId = ? AND ExternalId = ?", source_id, external_id
    ).rowcount
    if seen:
        return False
    result = analyze(vacancy, settings["min_match"])
    connection.execute(
        "INSERT INTO Vacancies (SourceId, ExternalId, Fingerprint, Url, Title, Company, Location, Country, IsRemote, "
        "Language, Description, EmploymentType, ApplyEmail, ApplyUrl, PostedAt, ExpiresAt, Decision, MatchScore, "
        "Chance, Analysis) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        source_id, external_id, vacancy.fingerprint, vacancy.url[:1000], vacancy.title[:400], vacancy.company[:300],
        vacancy.location[:400], vacancy.country, vacancy.is_remote, result.language, vacancy.description,
        vacancy.employment_type[:100], vacancy.apply_email[:200], vacancy.apply_url[:1000], vacancy.posted_at,
        vacancy.expires_at, result.decision, result.score, result.chance, json.dumps(result.as_dict(), ensure_ascii=False),
    )
    return True


def save_source(run_id: int, source_id: int, source, items: list, error: str | None, settings: dict) -> None:
    new = 0
    with db.connect() as connection:
        for item in items:
            if isinstance(item, str):
                connection.execute(
                    "UPDATE Vacancies SET LastSeenAt = SYSDATETIME() WHERE SourceId = ? AND ExternalId = ?",
                    source_id, item,
                )
                continue
            new += save_vacancy(connection, source_id, item, settings)
        connection.execute(
            "INSERT INTO RunSources (RunId, SourceId, Found, Relevant, NewCount, Matched, Error) "
            "VALUES (?, ?, ?, ?, ?, 0, ?)",
            run_id, source_id, source.found, len(items), new, error,
        )


def reanalyze(settings: dict) -> None:
    rows = db.query(
        "SELECT v.*, s.Code FROM Vacancies v JOIN Sources s ON s.Id = v.SourceId "
        "WHERE NOT EXISTS (SELECT 1 FROM Applications a WHERE a.VacancyId = v.Id AND a.Status IN ('sending', 'sent'))"
    )
    updates = []
    for row in rows:
        vacancy = Vacancy(
            source=row["Code"], external_id=row["ExternalId"], url=row["Url"], title=row["Title"],
            company=row["Company"], location=row["Location"], country=row["Country"], is_remote=bool(row["IsRemote"]),
            description=row["Description"], employment_type=row["EmploymentType"], expires_at=row["ExpiresAt"],
        )
        result = analyze(vacancy, settings["min_match"])
        analysis = json.dumps(result.as_dict(), ensure_ascii=False)
        if analysis != row["Analysis"]:
            updates.append((result.decision, result.score, result.chance, result.language, analysis, row["Id"]))
    if updates:
        with db.connect() as connection:
            connection.cursor().executemany(
                "UPDATE Vacancies SET Decision = ?, MatchScore = ?, Chance = ?, Language = ?, Analysis = ? WHERE Id = ?",
                updates,
            )


def change_threshold(min_match: int) -> int:
    rows = db.query(
        "SELECT v.Id, v.Decision, v.Analysis FROM Vacancies v WHERE v.Decision IN ('match', 'near') "
        "AND NOT EXISTS (SELECT 1 FROM Applications a WHERE a.VacancyId = v.Id AND a.Status IN ('sending', 'sent'))"
    )
    with db.connect() as connection:
        for row in rows:
            result = Analysis(**json.loads(row["Analysis"]))
            result.decision = decide(result, min_match)
            if result.decision != row["Decision"]:
                connection.execute(
                    "UPDATE Vacancies SET Decision = ?, Analysis = ? WHERE Id = ?",
                    result.decision, json.dumps(result.as_dict(), ensure_ascii=False), row["Id"],
                )
    return db.query_one(
        "SELECT COUNT(*) AS Total FROM Vacancies v WHERE v.Decision = 'match' "
        "AND NOT EXISTS (SELECT 1 FROM Applications a WHERE a.VacancyId = v.Id)"
    )["Total"]


def mark_duplicates() -> None:
    db.execute(
        "UPDATE v SET Decision = 'duplicate' FROM Vacancies v "
        "WHERE v.Decision IN ('match', 'near') AND v.Company <> '' "
        "AND NOT EXISTS (SELECT 1 FROM Applications a WHERE a.VacancyId = v.Id) "
        "AND EXISTS (SELECT 1 FROM Vacancies o LEFT JOIN Applications oa ON oa.VacancyId = o.Id "
        "WHERE o.Fingerprint = v.Fingerprint AND o.Id <> v.Id AND o.Decision IN ('match', 'near') "
        "AND (oa.Id IS NOT NULL OR o.Id < v.Id))"
    )


def prepare_matches() -> list[str]:
    errors = []
    rows = db.query(
        "SELECT v.Id, v.Title FROM Vacancies v WHERE v.Decision = 'match' "
        "AND NOT EXISTS (SELECT 1 FROM Applications a WHERE a.VacancyId = v.Id) ORDER BY v.Chance DESC"
    )
    for row in rows:
        try:
            applications.prepare(row["Id"])
        except Exception as error:
            log.exception("Prepare failed for vacancy %s", row["Id"])
            errors.append(f"{row['Title'][:60]}: {error}")
    return errors


def refresh() -> list[str]:
    settings = db.settings()
    reanalyze(settings)
    mark_duplicates()
    return prepare_matches()


def count_matched(run_id: int, last_vacancy_id: int) -> None:
    db.execute(
        "UPDATE rs SET Matched = (SELECT COUNT(*) FROM Vacancies v WHERE v.SourceId = rs.SourceId "
        "AND v.Id > ? AND v.Decision IN ('match', 'near')) FROM RunSources rs WHERE rs.RunId = ?",
        last_vacancy_id, run_id,
    )


def execute(run_id: int) -> None:
    try:
        settings = db.settings()
        last_vacancy_id = db.query_one("SELECT ISNULL(MAX(Id), 0) AS Id FROM Vacancies")["Id"]
        stored = {row["Code"]: row for row in db.query("SELECT Id, Code, IsEnabled FROM Sources")}
        enabled = [source for source in ALL_SOURCES if stored[source.code]["IsEnabled"]]
        known: dict[int, set[str]] = {}
        for row in db.query("SELECT SourceId, ExternalId FROM Vacancies"):
            known.setdefault(row["SourceId"], set()).add(row["ExternalId"])
        with ThreadPoolExecutor(6) as pool:
            jobs = [pool.submit(collect, source, known.get(stored[source.code]["Id"], set())) for source in enabled]
            for job in jobs:
                source, items, error = job.result()
                save_source(run_id, stored[source.code]["Id"], source, items, error, settings)
        errors = refresh()
        count_matched(run_id, last_vacancy_id)
        if settings["auto_send"]:
            applications.auto_send(settings["daily_limit"])
        db.execute(
            "UPDATE Runs SET FinishedAt = SYSDATETIME(), Status = 'done', Error = ? WHERE Id = ?",
            "; ".join(errors)[:1000] or None, run_id,
        )
    except Exception as error:
        log.exception("Run failed")
        db.execute(
            "UPDATE Runs SET FinishedAt = SYSDATETIME(), Status = 'failed', Error = ? WHERE Id = ?",
            str(error)[:1000], run_id,
        )


def start(background: bool = True) -> bool:
    if not run_lock.acquire(blocking=False):
        return False
    try:
        run_id = db.insert("INSERT INTO Runs (Status) OUTPUT INSERTED.Id VALUES ('running')")
    except BaseException:
        run_lock.release()
        raise

    def work() -> None:
        try:
            execute(run_id)
        finally:
            run_lock.release()

    if background:
        threading.Thread(target=work, name="offer-checker-run", daemon=True).start()
    else:
        work()
    return True


def recover() -> None:
    db.execute("UPDATE Runs SET Status = 'interrupted', FinishedAt = SYSDATETIME() WHERE Status = 'running'")
    db.execute(
        "UPDATE Applications SET Status = 'failed', "
        "Error = N'Программа остановилась во время отправки. Проверьте папку «Отправленные», прежде чем повторять.' "
        "WHERE Status = 'sending'"
    )


def is_due(now: datetime) -> bool:
    if now.hour < db.settings()["run_hour"]:
        return False
    today = db.query_one(
        "SELECT COUNT(*) AS Total FROM Runs WHERE Status IN ('done', 'failed', 'running') "
        "AND CAST(StartedAt AS DATE) = CAST(SYSDATETIME() AS DATE)"
    )
    return today["Total"] == 0
