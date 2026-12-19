# Offer Checker

[![Tests](https://github.com/YahyaMammadli/Offer-Ckecker/actions/workflows/tests.yml/badge.svg)](https://github.com/YahyaMammadli/Offer-Ckecker/actions/workflows/tests.yml)

A local program that looks for C# / .NET internships and jobs every day, compares each vacancy with the CV, prepares a tailored resume and a cover letter, and shows the whole history in a simple web page.

Everything runs on your own computer. Nothing is sent to an employer until you press **Отправить** (you can turn on sending without review in the settings).

## What it does

1. Checks 14 job sources once a day.
2. Counts how many requirements of each vacancy are in the CV, as a percentage.
3. Takes only vacancies that mention C# or .NET. Prepares an application when 75% or more matches (the limit is in the settings), and for every open C# / .NET internship.
4. An application is a tailored resume (DOCX and PDF) and a cover letter.
5. Shows the report: where you applied, the vacancy, the match, the chance, the resume, the letter, the result.
6. Reads the replies of employers in your mailbox, links each one to its application and fills in the result: rejection, interview, offer.
7. Shows which sites give the most suitable vacancies.

C# / .NET vacancies below the limit go to **Почти подходят**, where one button prepares the application.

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

## How the match is counted

```
match = requirements found in the CV / all recognized requirements
```

- Requirements are technologies from `config/skills.json`: `own` are in the CV, `missing` are not.
- Every required year of experience counts as one requirement that is not met. If the years are not stated, a senior title counts as 4 and a middle title as 2.
- English C1 counts as one requirement that is not met.
- A posting with fewer than 4 recognized technologies is never prepared automatically, except C# / .NET internships.

Always rejected: vacancies without C# or .NET, QA and testing jobs (by the title), expired postings, jobs whose main technology is not in the CV, remote jobs closed to other countries, jobs abroad without relocation or visa support, jobs for US citizens or with a security clearance, postings in German, French, Spanish or Portuguese.

The chance is the match multiplied by a factor for the level and the place. It is a rule-based estimate that helps to sort vacancies, not a statistical forecast.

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
2. Copy `examples/letter.en.json` and `examples/letter.az.json` to the `private` folder and write your own text. The `when` field shows a paragraph only for a certain kind of vacancy: `intern`, `not_intern`, `dotnet`, `not_dotnet`, `relocation`, `remote`, `home`, `skills`.
3. If the headings in your CV are different, change them in `config/resume.json`. Your skills are in `config/skills.json`.
4. The database is created on the first start.

### Email

The program sends letters through SMTP and reads replies through IMAP with the same account. For Gmail, turn on 2-Step Verification, create an app password at <https://myaccount.google.com/apppasswords> and write it in `.env`:

```
SMTP_USER=you@gmail.com
SMTP_PASSWORD=your app password
```

For another mail service, also change `SMTP_HOST`, `SMTP_PORT`, `IMAP_HOST` and `IMAP_PORT`. Restart the program after changing `.env`.

### Replies

The mailbox is checked every 15 minutes while the program is running, or with the button **Проверить почту** in **Ответы**. A letter is linked to an application when it:

1. answers the letter sent by the program, or
2. comes from the same address or company domain, or
3. names the company and looks like a letter about a job. This is for applications sent through a form, and the page asks you to check the link.

The kind of reply is found by key phrases in Azerbaijani, Russian and English, so it can be wrong. You can correct the result by hand. If a letter could not be delivered, the application returns to **К отправке** with an error.

The mailbox is opened for reading only: nothing is deleted, moved or marked as read. The program looks at the headers of recent letters and opens the text only of letters linked to an application and of delivery failure notices. Only linked letters are saved in the database. The program never answers employers.

### Glorri forms

Many companies in Azerbaijan take applications only through a form on Glorri. The browser extension in `extension/` fills the form with your data. It never presses the buttons of the site: you check the answers, go through the steps, accept the terms and send the form yourself.

1. Copy `examples/profile.json` to `private/profile.json` and fill it in. Leave a field empty to answer it by hand. Dates look like `2026-12-31`.
2. In Chrome open `chrome://extensions`, turn on **Developer mode**, press **Load unpacked** and choose the `extension` folder.
3. Open an application in **К отправке**, press **Заполнить анкету**, then **Заполнить** in the panel on the form. The next steps are filled as you open them.

The panel lists required fields that are still empty. Text you typed yourself is not changed. If the form has a resume field, the tailored PDF is attached. **Настройки** shows what is missing in the profile.

| Field | Values |
| --- | --- |
| `gender` | `male`, `female` |
| `salary_type` | `net`, `gross` |
| `marital_status` | `single`, `married`, `divorced`, `widowed`, `not_say` |
| `military_status` | `served`, `not_served`, `exempt` |
| `speaking`, `listening`, `reading`, `writing` | `elementary`, `intermediate`, `fluent`, `native` |
| `level` in `education` | `highSchool`, `associate`, `asoc`, `bachelor`, `master`, `phd`, `doctorate` |
| `relation` in `relatives` | `father`, `mother`, `wife`, `husband`, `sister`, `brother`, `son`, `daughter` |
| `language`, countries | codes: `az`, `en`, `ru` and `AZ`, `TR`, `DE` |
| `answers` | `question` is a part of the question text, `answer` is `yes`, `no`, a text or a list of choices |

The extension works only with the program on port 8600.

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
  inbox.py          replies from the mailbox, IMAP
  forms.py          your data for application forms
  pipeline.py       daily check
  db.py, schema.sql SQL Server
  main.py           FastAPI
web/                page, light and dark theme
extension/          fills Glorri forms in Chrome
config/             skills, companies, resume settings
examples/           letter templates, data for forms
tests/              tests
.github/workflows/  tests on every push
```

## Tests

```powershell
.venv\Scripts\python -m pytest
```

The tests use a separate database, `OfferCheckerTest`, and never send real email or open the real mailbox. Job sites, Microsoft Word and the mail servers are replaced with stand-ins, so no internet connection is needed. Form filling runs in headless Chrome on a copy of the form, `tests/form.html`. If SQL Server is not available on your computer, the tests that need it are skipped.

GitHub Actions runs all tests on every push to `main` and on every pull request, on Python 3.12 and 3.14 with a temporary SQL Server 2022. There a missing database is an error, not a skip. The workflow is in `.github/workflows/tests.yml`.

## Privacy

CV files, `private/`, `output/` and `.env` are ignored by git. The web page is available only on this computer. The data for forms stays in `private/profile.json`; the extension reads it from the program and puts it only into the form you opened.

## Known limits

- Many postings accept applications only through a form on the site. The program prepares the resume and the letter and opens the page; you submit the form yourself. Only Glorri forms are filled automatically.
- The program finds postings that mention relocation support, but cannot tell whether the company pays for all of it. Check this before you accept an offer.
- If a site changes its page structure, the error is shown in **Статистика**.
