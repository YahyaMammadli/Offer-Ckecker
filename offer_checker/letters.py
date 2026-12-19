import re

from . import config
from .scoring import OWN, Analysis, is_relevant_title


def resume_language(analysis: Analysis) -> str:
    return "az" if analysis.language == "az" else "en"


def letter_language(analysis: Analysis) -> str:
    return "az" if analysis.place == "home" else "en"


def short_title(title: str) -> str:
    parts = re.split(r"\s+[-–|]\s+", title.strip())
    title = next((part for part in parts if is_relevant_title(part)), parts[0])
    return (title.split(",")[0] if len(title) > 70 else title)[:120]


def pick_projects(projects: list[dict], skills: list[str]) -> list[str]:
    def rank(project: dict) -> int:
        return sum(1 for skill in skills if OWN[skill].search(project["text"]))

    return [project["text"] for project in sorted(projects, key=rank, reverse=True)[:2]]


def join_list(items: list[str], conjunction: str) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {conjunction} {items[-1]}"


def write_letter(language: str, title: str, company: str, analysis: Analysis) -> tuple[str, str]:
    template = config.load_letter(language)
    position = short_title(title)
    skills = [skill for skill in analysis.matched_skills if skill in template["letter_skills"]][:6]
    values = {
        "name": template["name"],
        "title": position,
        "company": company,
        "employer": template["employer"].format(company=company) if company else "",
        "skills": join_list(skills, template["and"]) if skills else "",
        "projects": " ".join(pick_projects(template["projects"], analysis.matched_skills)),
    }
    tags = {analysis.level, analysis.place, "skills" if len(skills) > 1 else "no_skills"}
    tags.add("dotnet" if analysis.dotnet else "not_dotnet")
    if analysis.level != "intern":
        tags.add("not_intern")

    paragraphs = [template["greeting"]]
    for paragraph in template["paragraphs"]:
        if not paragraph.get("when") or paragraph["when"] in tags:
            paragraphs.append(paragraph["text"].format(**values))
    paragraphs.append("\n".join([template["closing"], template["name"], *template["contacts"]]))
    subject = analysis.requested_subject or template["subject"].format(**values)
    return re.sub(r"[\r\n]+", " ", subject)[:380], "\n\n".join(paragraphs)
