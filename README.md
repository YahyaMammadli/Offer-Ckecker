# Offer Checker

A local program that looks for C# / .NET back-end internships every day, compares each vacancy with your CV, prepares a tailored resume and a cover letter, and shows the whole history in a simple web page.

Everything runs on your own computer. Nothing is sent to an employer until you press **Отправить** (you can turn on sending without review in the settings).

## What it does

1. Checks 14 job sources once a day.
2. Filters out vacancies that do not fit: other fields, senior level, 3+ years of experience, expired postings, remote jobs closed to other countries, jobs abroad that do not mention relocation.
3. Scores the rest from 0 to 100 and estimates the chance of a reply.
4. For every matching internship creates a tailored resume (DOCX and PDF) and a cover letter.
5. Shows the report: where you applied, the vacancy, the chance, the resume, the letter, the result.
6. Shows which sites give the most suitable vacancies.

Internships are prepared automatically. Junior positions and positions without a stated level go to **Почти подходят**, where one button prepares the application.

## Job sources

| Region | Sources |
| --- | --- |
| Azerbaijan | JobSearch.az, HelloJob.az, Boss.az |
| Remote and worldwide | Hacker News "Who is hiring", Remote OK, Jobicy, Himalayas, We Work Remotely, Working Nomads |
| Europe | Arbeitnow, Djinni |
| Company career pages | Greenhouse, Lever, Ashby |

The companies checked on Greenhouse, Lever and Ashby are listed in `config/companies.json`.

## Languages

| Vacancy | Resume | Letter |
| --- | --- | --- |
| In Azerbaijan, written in Azerbaijani | Azerbaijani | Azerbaijani |
| In Azerbaijan, written in another language | English | Azerbaijani |
| Abroad or remote | English | English |

## How the score works

| Part | Points |
| --- | --- |
| Stack: C# / .NET in the title, in the text, not mentioned | 35, 28, 8 |
| Level: internship, junior, not stated | 30, 18, 10 |
| Skills from the vacancy that are in the CV | up to 20 |
| Place: Azerbaijan, remote, abroad with relocation | 15, 12, 10 |
| Required experience, English C1 | minus 6 per year (up to 18), minus 8 |

The chance is the score multiplied by a factor for the level and the place. It is a rule-based estimate that helps to sort vacancies, not a statistical forecast.

The tailored resume never gets new skills. The program changes the headline and the goal in the summary, and moves the relevant skills and projects to the top.

## Stack

Python, FastAPI, Microsoft SQL Server, JavaScript, HTML, CSS.

## Installation

Requirements: Windows, Python 3.12 or newer, SQL Server (Express is enough), ODBC Driver 18 for SQL Server, Microsoft Word (creates the PDF).

```powershell
git clone https://github.com/YahyaMammadli/Offer-Ckecker.git
cd Offer-Ckecker
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

1. Put your CV files (DOCX, English and Azerbaijani) into the project folder and write their names in `.env` as `CV_EN` and `CV_AZ`.
2. Copy `examples/letter.en.json` and `examples/letter.az.json` to the `private` folder and write your own text. The `when` field shows a paragraph only for a certain kind of vacancy: `intern`, `not_intern`, `relocation`, `remote`, `home`, `skills`.
3. If the headings in your CV are different, change them in `config/resume.json`. Your skills are in `config/skills.json`.
4. The database is created on the first start.

### Email

The program sends letters through SMTP. For Gmail, turn on 2-Step Verification, create an app password at <https://myaccount.google.com/apppasswords> and write it in `.env`:

```
SMTP_USER=you@gmail.com
SMTP_PASSWORD=your app password
```

Restart the program after changing `.env`.

## Running

Double-click `start.bat`, or run:

```powershell
.venv\Scripts\python -m offer_checker --open
```

The page opens at <http://localhost:8600>. The daily check runs while the program is running. If the computer was off at the chosen hour, the check starts after the next launch.

Start the program together with Windows, without a window:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\autostart.ps1
```

Add `-Remove` to turn it off.

Run one check without the web page:

```powershell
.venv\Scripts\python -m offer_checker --once
```

## Project structure

```
offer_checker/
  sources/          job sites
  scoring.py        vacancy rules, score and chance
  documents.py      tailored resume, DOCX and PDF
  letters.py        cover letters from templates
  applications.py   preparing, editing and sending applications
  mailer.py         SMTP
  pipeline.py       daily check
  db.py, schema.sql SQL Server
  main.py           FastAPI
web/                page, light and dark theme
config/             skills, companies, resume settings
examples/           letter templates
tests/              tests
```

## Tests

```powershell
.venv\Scripts\python -m pytest
```

The tests use a separate database, `OfferCheckerTest`, and never send real email.

## Privacy

CV files, `private/`, `output/` and `.env` are ignored by git. The web page is available only on this computer.

## Known limits

- Many postings accept applications only through a form on the site. The program prepares the resume and the letter and opens the page; you submit the form yourself.
- The program finds postings that mention relocation support, but cannot tell whether the company pays for all of it. Check this before you accept an offer.
- If a site changes its page structure, the error is shown in **Статистика**.
