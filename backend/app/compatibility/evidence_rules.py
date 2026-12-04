import re

TERMS = re.compile(r"(?<!\w)(?:\.net|[^\W_][\w+#-]*)", re.UNICODE)
GENERIC_TERMS = set(
    "a an and as at for in of or the to with experience professional hands-on commercial "
    "work knowledge skill skills proficiency required preferred minimum years year using "
    "development working practical industry production level least ability familiarity "
    "experiencia profesional conocimiento años requisito con de en y le la des et ou "
    "expérience professionnelle connaissance ans".split()
)
ALIASES = {
    "english": ("english", "anglais", "inglés", "ingles"),
    "anglais": ("english", "anglais", "inglés", "ingles"),
    "inglés": ("english", "anglais", "inglés", "ingles"),
    "degree": ("degree", "bachelor", "master", "phd", "licenciatura", "grado"),
}
EXPERIENCE = re.compile(r"\b(?:experience|experiencia|expérience|hands-on|years? of|años de|ans d['’])\b")
PROFESSIONAL = re.compile(r"\b(?:professional|commercial|paid|industry|profesional|professionnelle)\b")
PERSONAL = re.compile(r"\b(?:personal projects?|hobby projects?|coursework|side projects?)\b")
ASPIRATION = re.compile(r"\b(?:want to learn|plan to learn|would like to learn|interested in learning|currently learning)\b")
KNOWLEDGE = re.compile(r"\b(?:knowledge|familiar|proficien\w*|skills|conocimiento|competencias)\b")
SKILL_LIST = re.compile(r"[\w.+#-]+(?:\s+[\w.+#-]+){0,2}(?:\s*[,/|]\s*[\w.+#-]+(?:\s+[\w.+#-]+){0,2})+")
USED = re.compile(
    r"\b(?:built|developed|implemented|maintained|deployed|delivered|used|worked with|hands-on experience|"
    r"desarrollé|implementé|mantuve|développé|implémenté)\b"
)
YEAR_WORDS = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11)))
YEARS = re.compile(r"\b(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\+?\s*(?:years?|años|ans)\b")


def requirement_terms(name: str) -> tuple[str, ...]:
    tokens = TERMS.findall(name)
    specific = [
        term for term in tokens if term not in GENERIC_TERMS
        and not term.isdigit() and term not in YEAR_WORDS
        and not re.fullmatch(r"[abc][12]", term)
    ]
    return tuple(dict.fromkeys(specific or [term for term in tokens if EXPERIENCE.fullmatch(term)]))


def term_pattern(term: str) -> str:
    alternatives = "|".join(re.escape(alias) for alias in ALIASES.get(term, (term,)))
    return rf"(?<![\w+#])(?:{alternatives})(?![\w+#])"


def mentions(terms: tuple[str, ...], text: str) -> list[str]:
    return [term for term in terms if re.search(term_pattern(term), text)]


def explicitly_denies(terms: tuple[str, ...], text: str, experience: bool) -> bool:
    absence = r"(?:do not|don't) know|no knowledge (?:with|of|in)"
    qualities = "knowledge|skills"
    if experience:
        absence += r"|never (?:used|worked with)|no (?:professional )?experience (?:with|of|in)"
        qualities += "|experience"
    for term in terms:
        target = term_pattern(term)
        if re.search(
            rf"\b(?:{absence})\s+{target}|\bno\s+{target}\s+(?:{qualities})\b",
            text,
        ):
            return True
    return False


def stated_years(text: str) -> int | None:
    values = {int(word) if word.isdigit() else YEAR_WORDS[word] for word in YEARS.findall(text)}
    return next(iter(values)) if len(values) == 1 else None


def needs_experience(name: str, job: str, experience_category: bool) -> bool:
    return experience_category or bool(EXPERIENCE.search(f"{name} {job}") or YEARS.search(f"{name} {job}"))


def supports_match(
    terms: tuple[str, ...], name: str, job: str, cv: str, professional_context: bool,
    experience_category: bool, technical_category: bool,
) -> bool:
    experience = needs_experience(name, job, experience_category)
    if not terms or len(mentions(terms, cv)) != len(terms) or explicitly_denies(terms, cv, experience):
        return False
    if ASPIRATION.search(cv) and not USED.search(cv):
        return False
    requirement = f"{name} {job}"
    if not experience:
        if explicitly_denies(terms, cv, experience=True) and not KNOWLEDGE.search(cv):
            return False
        if not technical_category:
            return True
        return bool(
            USED.search(cv) or KNOWLEDGE.search(cv) or SKILL_LIST.fullmatch(cv)
            or any(re.fullmatch(term_pattern(term), cv.rstrip(".")) for term in terms)
        )
    professional = experience_category or bool(PROFESSIONAL.search(requirement))
    if professional and (PERSONAL.search(cv) or not (professional_context or PROFESSIONAL.search(cv))):
        return False
    minimum = stated_years(job)
    actual = stated_years(cv)
    if not USED.search(cv) and not re.search(
        r"\b(?:professional |commercial |hands-on )?(?:experience|experiencia|expérience) (?:with|of|in|con|de|en)\b",
        cv,
    ):
        return False
    if not YEARS.search(requirement):
        return True
    return minimum is not None and actual is not None and actual >= minimum
