from html.parser import HTMLParser
from typing import Literal

DescriptionQuality = Literal["full", "partial", "missing"]
MAX_DESCRIPTION_CHARS = 25_000
MAX_DESCRIPTION_SOURCE_CHARS = 125_000
HIDDEN_TAGS = {"script", "style", "template"}
BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "br", "caption", "dd", "details",
    "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form",
    "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav",
    "ol", "p", "pre", "section", "summary", "table", "tbody", "td", "th", "thead",
    "tr", "ul",
}


class DescriptionParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in HIDDEN_TAGS:
            self.hidden.append(tag)
        elif not self.hidden and tag in BLOCK_TAGS:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()
        elif not self.hidden and tag in BLOCK_TAGS:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def job_description(
    value: object, quality: Literal["full", "partial"]
) -> tuple[str | None, DescriptionQuality]:
    if not isinstance(value, str):
        return None, "missing"
    parser = DescriptionParser()
    try:
        parser.feed(value[:MAX_DESCRIPTION_SOURCE_CHARS])
        parser.close()
    except (ValueError, AssertionError):
        return None, "missing"
    text = " ".join("".join(parser.parts).split())
    if not any(char.isalnum() for char in text):
        return None, "missing"
    if len(value) > MAX_DESCRIPTION_SOURCE_CHARS or len(text) > MAX_DESCRIPTION_CHARS:
        quality = "partial"
    return text[:MAX_DESCRIPTION_CHARS].rstrip(), quality
