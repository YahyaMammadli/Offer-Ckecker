import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import applications, config, db, forms, inbox, pipeline
from .sources import ALL_SOURCES

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("offer_checker")

VIEWS = {
    "ready": "a.Status IN ('ready', 'sending', 'failed')",
    "near": "a.Id IS NULL AND v.Decision IN ('near', 'match')",
    "sent": "a.Status = 'sent'",
    "replies": "p.Total > 0",
    "skipped": "a.Status = 'skipped'",
    "rejected": "a.Id IS NULL AND v.Decision IN ('reject', 'duplicate')",
}
JOINS = (
    "FROM Vacancies v JOIN Sources s ON s.Id = v.SourceId "
    "LEFT JOIN Applications a ON a.VacancyId = v.Id "
    "OUTER APPLY (SELECT COUNT(*) AS Total, SUM(CASE WHEN r.IsRead = 0 THEN 1 ELSE 0 END) AS Unread, "
    "MAX(r.ReceivedAt) AS LastReply FROM Replies r WHERE r.ApplicationId = a.Id) p "
)


class ApplicationEdit(BaseModel):
    to_email: str = Field(max_length=200)
    subject: str = Field(max_length=380)
    letter: str = Field(max_length=20000)


class StatusChange(BaseModel):
    status: str


class OutcomeChange(BaseModel):
    outcome: str


class SettingsChange(BaseModel):
    run_hour: int = Field(ge=0, le=23)
    min_match: int = Field(ge=50, le=100)
    auto_send: int = Field(ge=0, le=1)
    daily_limit: int = Field(ge=0, le=100)


class SourceChange(BaseModel):
    enabled: bool


async def daily_schedule() -> None:
    while True:
        try:
            if not pipeline.is_running() and await run_in_threadpool(pipeline.is_due, datetime.now()):
                await run_in_threadpool(pipeline.start)
            if inbox.is_due(datetime.now()):
                await run_in_threadpool(inbox.check)
        except Exception:
            log.exception("Schedule check failed")
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await run_in_threadpool(db.initialize, ALL_SOURCES)
    await run_in_threadpool(pipeline.recover)
    task = asyncio.create_task(daily_schedule())
    yield
    task.cancel()


app = FastAPI(title="Offer Checker", lifespan=lifespan)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method not in ("GET", "HEAD") and request.headers.get("x-offer-checker") != "1":
        return JSONResponse({"detail": "Запрос отклонён"}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'self'"
    )
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.exception_handler(applications.ActionError)
async def action_error(_: Request, error: applications.ActionError):
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.exception_handler(forms.ProfileError)
async def profile_error(_: Request, error: forms.ProfileError):
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.get("/api/summary")
def summary():
    counts = db.query_one("SELECT " + ", ".join(
        f"SUM(CASE WHEN {condition} THEN 1 ELSE 0 END) AS [{view}]" for view, condition in VIEWS.items()
    ) + " " + JOINS)
    last_run = db.query_one("SELECT TOP 1 * FROM Runs ORDER BY Id DESC")
    return {
        "counts": {view: counts[view] or 0 for view in VIEWS},
        "last_run": last_run,
        "running": pipeline.is_running(),
        "mail_ready": config.mail_ready(),
        "mail_user": config.SMTP_USER,
        "unread": db.query_one("SELECT COUNT(*) AS Total FROM Replies WHERE IsRead = 0")["Total"],
        "inbox_checked_at": inbox.state["checked_at"],
        "inbox_error": inbox.state["error"],
        "sources": db.query("SELECT Code, Name FROM Sources ORDER BY Id"),
    }


@app.get("/api/vacancies")
def vacancies(view: str = "ready", source: str = "", search: str = "", offset: int = 0):
    if view not in VIEWS:
        raise HTTPException(404, "Неизвестный список")
    conditions, params = [VIEWS[view]], []
    if source:
        conditions.append("s.Code = ?")
        params.append(source)
    if search.strip():
        conditions.append("(CHARINDEX(?, v.Title) > 0 OR CHARINDEX(?, v.Company) > 0)")
        params += [search.strip(), search.strip()]
    where = " AND ".join(conditions)
    orders = {"sent": "a.SentAt DESC", "replies": "p.LastReply DESC"}
    order = orders.get(view, "v.Chance DESC, v.MatchScore DESC, v.Id DESC")
    total = db.query_one(f"SELECT COUNT(*) AS Total {JOINS} WHERE {where}", *params)["Total"]
    items = db.query(
        "SELECT v.Id, v.Title, v.Company, v.Location, v.Url, v.Decision, v.MatchScore, v.Chance, v.PostedAt, "
        "v.ExpiresAt, v.FirstSeenAt, s.Name AS Source, a.Id AS ApplicationId, a.Status, a.Method, a.SentAt, a.Outcome, "
        "p.LastReply, p.Unread "
        f"{JOINS} WHERE {where} ORDER BY {order} OFFSET ? ROWS FETCH NEXT 50 ROWS ONLY",
        *params, max(0, offset),
    )
    return {"total": total, "items": items}


@app.get("/api/vacancies/{vacancy_id}")
def vacancy_detail(vacancy_id: int):
    vacancy = db.query_one(
        "SELECT v.*, s.Name AS Source, s.HomeUrl FROM Vacancies v JOIN Sources s ON s.Id = v.SourceId WHERE v.Id = ?",
        vacancy_id,
    )
    if not vacancy:
        raise HTTPException(404, "Вакансия не найдена")
    vacancy["Analysis"] = json.loads(vacancy["Analysis"])
    application = db.query_one("SELECT * FROM Applications WHERE VacancyId = ?", vacancy_id)
    if application:
        application["Changes"] = json.loads(application["Changes"])
    replies = db.query(
        "SELECT r.* FROM Replies r JOIN Applications a ON a.Id = r.ApplicationId WHERE a.VacancyId = ? "
        "ORDER BY r.ReceivedAt DESC",
        vacancy_id,
    )
    return {"vacancy": vacancy, "application": application, "replies": replies}


@app.post("/api/vacancies/{vacancy_id}/prepare")
def prepare(vacancy_id: int):
    return {"id": applications.prepare(vacancy_id)}


@app.put("/api/applications/{application_id}")
def edit_application(application_id: int, change: ApplicationEdit):
    applications.edit(application_id, change.to_email, change.subject, change.letter)
    return {"ok": True}


@app.post("/api/applications/{application_id}/send")
def send_application(application_id: int):
    applications.send(application_id)
    return {"ok": True}


@app.post("/api/applications/{application_id}/status")
def change_status(application_id: int, change: StatusChange):
    applications.mark(application_id, change.status)
    return {"ok": True}


@app.post("/api/applications/{application_id}/outcome")
def change_outcome(application_id: int, change: OutcomeChange):
    applications.set_outcome(application_id, change.outcome)
    return {"ok": True}


@app.post("/api/applications/{application_id}/read")
def mark_replies_read(application_id: int):
    db.execute("UPDATE Replies SET IsRead = 1 WHERE ApplicationId = ? AND IsRead = 0", application_id)
    return {"ok": True}


@app.post("/api/inbox/check")
def check_inbox():
    if not config.mail_ready():
        raise HTTPException(409, "Почта не подключена: заполните SMTP_USER и SMTP_PASSWORD в файле .env")
    added = inbox.check()
    if inbox.state["error"]:
        raise HTTPException(502, inbox.state["error"])
    return {"added": added}


@app.get("/api/applications/{application_id}/resume.{extension}")
def resume_file(application_id: int, extension: str, download: bool = False):
    column = {"pdf": "ResumePdf", "docx": "ResumeDocx"}.get(extension)
    row = db.query_one(f"SELECT {column} AS Path FROM Applications WHERE Id = ?", application_id) if column else None
    path = config.ROOT / Path(row["Path"]) if row else None
    if not path or not path.is_file():
        raise HTTPException(404, "Файл резюме не найден")
    disposition = "attachment" if download or extension == "docx" else "inline"
    return FileResponse(path, filename=path.name, content_disposition_type=disposition)


@app.get("/api/form-data")
def form_data(request: Request, url: str = ""):
    if request.headers.get("x-offer-checker") != "1":
        raise HTTPException(403, "Запрос отклонён")
    return JSONResponse(forms.form_data(url), headers={"Cache-Control": "no-store"})


@app.get("/api/profile")
def profile():
    return {**forms.profile_status(), "extension": str(config.ROOT / "extension")}


@app.get("/api/stats")
def stats():
    sources = db.query(
        "SELECT s.Code, s.Name, s.HomeUrl, s.Region, s.IsEnabled, "
        "ISNULL(v.Relevant, 0) AS Relevant, ISNULL(v.Suitable, 0) AS Suitable, ISNULL(v.Matches, 0) AS Matches, "
        "ISNULL(v.Sent, 0) AS Sent, ISNULL(v.Answers, 0) AS Answers, "
        "r.Found AS LastFound, r.NewCount AS LastNew, r.Error AS LastError, r.StartedAt AS LastRun "
        "FROM Sources s "
        "OUTER APPLY (SELECT COUNT(*) AS Relevant, "
        "SUM(CASE WHEN v.Decision IN ('match', 'near') OR a.Id IS NOT NULL THEN 1 ELSE 0 END) AS Suitable, "
        "SUM(CASE WHEN v.Decision = 'match' THEN 1 ELSE 0 END) AS Matches, "
        "SUM(CASE WHEN a.Status = 'sent' THEN 1 ELSE 0 END) AS Sent, "
        "SUM(CASE WHEN a.Outcome <> '' THEN 1 ELSE 0 END) AS Answers "
        "FROM Vacancies v LEFT JOIN Applications a ON a.VacancyId = v.Id WHERE v.SourceId = s.Id) v "
        "OUTER APPLY (SELECT TOP 1 rs.Found, rs.NewCount, rs.Error, r.StartedAt FROM RunSources rs "
        "JOIN Runs r ON r.Id = rs.RunId WHERE rs.SourceId = s.Id ORDER BY rs.RunId DESC) r "
        "ORDER BY Suitable DESC, Relevant DESC"
    )
    runs = db.query(
        "SELECT TOP 14 r.Id, r.StartedAt, r.FinishedAt, r.Status, r.Error, ISNULL(SUM(rs.Found), 0) AS Found, "
        "ISNULL(SUM(rs.NewCount), 0) AS NewCount, ISNULL(SUM(rs.Matched), 0) AS Matched "
        "FROM Runs r LEFT JOIN RunSources rs ON rs.RunId = r.Id "
        "GROUP BY r.Id, r.StartedAt, r.FinishedAt, r.Status, r.Error ORDER BY r.Id DESC"
    )
    return {"sources": sources, "runs": runs}


@app.post("/api/run")
def run_now():
    if not pipeline.start():
        raise HTTPException(409, "Проверка уже идёт")
    return {"ok": True}


@app.get("/api/settings")
def get_settings():
    return db.settings()


@app.put("/api/settings")
def put_settings(change: SettingsChange, background: BackgroundTasks):
    previous = db.settings()["min_match"]
    db.save_settings(change.model_dump())
    preparing = pipeline.change_threshold(change.min_match) if change.min_match != previous else 0
    if preparing:
        background.add_task(pipeline.prepare_matches)
    return {"ok": True, "preparing": preparing}


@app.post("/api/sources/{code}")
def change_source(code: str, change: SourceChange):
    if not db.execute("UPDATE Sources SET IsEnabled = ? WHERE Code = ?", change.enabled, code):
        raise HTTPException(404, "Источник не найден")
    return {"ok": True}


app.mount("/", StaticFiles(directory=config.WEB_DIR, html=True), name="web")
