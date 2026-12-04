import re
from dataclasses import dataclass
from typing import Literal

MAX_PASSAGE_LENGTH = 420
SENTENCES = re.compile(r"(?<=[.!?;])\s+")
WORK_HEADINGS = {
    "experience", "work experience", "professional experience", "employment history",
    "experiencia laboral", "experiencia profesional",
}
OTHER_HEADINGS = {
    "skills", "technical skills", "projects", "personal projects", "education",
    "certifications", "languages", "competencias", "proyectos", "educación", "idiomas",
}


@dataclass(frozen=True)
class Passage:
    text: str
    professional_context: bool = False


def build_passages(text: str, prefix: Literal["J", "C"]) -> dict[str, Passage]:
    passages: dict[str, Passage] = {}
    professional = False
    for line in text.splitlines():
        line = " ".join(line.split())
        heading = line.casefold().strip(" :-")
        if heading in WORK_HEADINGS | OTHER_HEADINGS:
            professional = prefix == "C" and heading in WORK_HEADINGS
        for sentence in SENTENCES.split(line):
            while sentence:
                end = len(sentence)
                if end > MAX_PASSAGE_LENGTH:
                    space = sentence.rfind(" ", 0, MAX_PASSAGE_LENGTH + 1)
                    end = space if space > 0 else MAX_PASSAGE_LENGTH
                span = sentence[:end].strip()
                if span:
                    passage_id = f"{prefix}{len(passages) + 1}"
                    passages[passage_id] = Passage(span, professional)
                sentence = sentence[end:].lstrip()
    return passages
