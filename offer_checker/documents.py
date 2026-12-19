import re
import threading
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from . import config
from .scoring import OWN, Analysis

LAYOUT = config.load_json("resume.json")
CORE_SKILLS = ["C#", "ASP.NET"]
word_lock = threading.Lock()


def paragraph_text(element) -> str:
    return "".join(node.text or "" for node in element.iter(qn("w:t"))).replace("\xa0", " ").strip()


def is_bullet(element) -> bool:
    properties = element.find(qn("w:pPr"))
    return properties is not None and properties.find(qn("w:numPr")) is not None


def set_text(element, text: str) -> None:
    runs = [node for node in element.iter(qn("w:t"))]
    runs[0].text = text
    runs[0].set(qn("xml:space"), "preserve")
    for node in runs[1:]:
        node.text = ""


def replace_tail(element, marker: str, text: str) -> bool:
    nodes = list(element.iter(qn("w:t")))
    start = "".join(node.text or "" for node in nodes).rfind(marker)
    if start < 0:
        return False
    position, written = 0, False
    for node in nodes:
        value = node.text or ""
        end = position + len(value)
        if end > start:
            keep = value[:max(0, start - position)]
            node.text = keep if written else keep + text
            node.set(qn("xml:space"), "preserve")
            written = True
        position = end
    return written


def section(elements: list, heading: str, next_headings: list[str]) -> list:
    texts = [paragraph_text(element) for element in elements]
    start = texts.index(heading) + 1
    end = next((index for index in range(start, len(texts)) if texts[index] in next_headings), len(texts))
    return elements[start:end]


def hits(text: str, skills: list[str]) -> int:
    core = sum(2 for skill in CORE_SKILLS if skill in skills and OWN[skill].search(text))
    return core + sum(1 for skill in skills if OWN[skill].search(text))


def reorder(elements: list, order: list) -> None:
    anchor = elements[0].getprevious()
    parent = elements[0].getparent()
    for element in elements:
        parent.remove(element)
    index = list(parent).index(anchor) + 1
    for offset, element in enumerate(order):
        parent.insert(index + offset, element)


def reorder_skills(elements: list, skills: list[str]) -> bool:
    lines = []
    for element in elements:
        if is_bullet(element) and ":" in paragraph_text(element):
            lines.append(element)
        elif lines:
            break
    order = sorted(lines, key=lambda element: -hits(paragraph_text(element), skills))
    if len(lines) < 2 or order == lines:
        return False
    reorder(lines, order)
    return True


def reorder_projects(elements: list, skills: list[str]) -> list[str]:
    blocks, layout = [], []
    for element in elements:
        if not paragraph_text(element):
            layout.append(element)
        elif not is_bullet(element):
            blocks.append([element])
            layout.append(blocks[-1])
        elif blocks:
            blocks[-1].append(element)
    ranked = sorted(
        blocks,
        key=lambda block: -hits(" ".join(paragraph_text(element) for element in block), skills),
    )
    queue = iter(ranked)
    order = []
    for item in layout:
        order.extend(next(queue) if isinstance(item, list) else [item])
    if ranked != blocks:
        reorder(elements, order)
    return [re.split(r"\s+[–|]", paragraph_text(block[0]))[0].strip() for block in ranked]


def tailor_resume(language: str, title: str, company: str, analysis: Analysis, target: Path) -> list[str]:
    layout = LAYOUT[language]
    document = Document(str(config.CV_FILES[language]))
    elements = [element for element in document.element.body if element.tag == qn("w:p")]
    skills = analysis.matched_skills
    changes = []

    prefix = "" if analysis.dotnet else "other_"
    allowed = layout[f"{prefix}focus" if prefix else "focus_skills"]
    focus = [skill for skill in allowed if skill in skills][:4]
    focus = focus or layout["other_default" if prefix else "default_focus"]

    headline = next(element for element in elements if paragraph_text(element).startswith(layout["headline_marker"]))
    new_headline = layout["headline"].get(analysis.level, layout["headline"]["open"])
    if prefix:
        new_headline = layout["other_headline"].format(skills=", ".join(focus[:3]))
    set_text(headline, new_headline)
    changes.append(f"Заголовок: {new_headline}")

    employer = layout["employer"].format(company=company) if company else ""
    goal = layout[f"{prefix}goal"].format(title=title, employer=employer, skills=", ".join(focus))
    summary = section(elements, layout["summary"], [layout["skills"]])
    if any(replace_tail(element, layout["goal_marker"], goal) for element in summary):
        changes.append(f"Цель в конце Summary: {goal}")

    if reorder_skills(section(elements, layout["skills"], [layout["projects"]]), skills):
        changes.append("Группы навыков: сначала те, что просят в вакансии")

    projects = reorder_projects(section(elements, layout["projects"], [layout["education"]]), skills)
    changes.append("Порядок проектов: " + ", ".join(projects))

    target.parent.mkdir(parents=True, exist_ok=True)
    document.core_properties.title = f"CV {title}"[:200]
    document.save(str(target))
    return changes


def convert_to_pdf(source: Path, target: Path) -> None:
    import pythoncom
    import win32com.client

    with word_lock:
        pythoncom.CoInitialize()
        word = None
        try:
            word = win32com.client.DispatchEx("Word.Application")
            word.Visible = False
            word.DisplayAlerts = 0
            document = word.Documents.Open(str(source), ReadOnly=True, AddToRecentFiles=False)
            try:
                document.ExportAsFixedFormat(str(target), 17)
            finally:
                document.Close(False)
        finally:
            if word is not None:
                word.Quit()
            pythoncom.CoUninitialize()
