"""Conservative Latin name pairs and header-driven contact columns."""

import re

from .passport_csv import cells

_GIVEN = set(
    """
Aaron Adam Adrian Aisha Alex Alexander Alexandra Alice Ali Alicia Amanda Amelia
Amir André Andrew Anna Anne Antonio Anthony Arjun Arthur Ava Benjamin Brian Carlos
Charlotte Chloe Chris Christian Daniel David Diego Edward Eleanor Elizabeth
Ella Emily Emma Eric Ethan Eva Fatima François Gabriel George Grace Hannah
Henry Isabella Jack Jacob James Jane Jean Jennifer Jessica John José Joseph
Juan Julia Kate Kevin Laura Liam Lily Linda Lucas Luis Luke Marco Maria María
Mark Martin Mary Matthew Max Michael Mia Mohamed Mohammed Muhammad Natalia
Nathan Noah Oliver Olivia Omar Oscar Paul Peter Pierre Priya Rachel Richard
Robert Ryan Samuel Sarah Sofia Sophia Sophie Thomas Victoria William Yuki
Zoë Élodie
""".casefold().split()
)
_PART = r"[A-ZÀ-ÖØ-ÞĀ-ž][a-zà-öø-ÿĀ-žA-Z]{0,39}"
_WORD = rf"{_PART}(?:[-’']{_PART}){{0,3}}"
_PAIR = re.compile(
    rf"(?<![\w@.'’-])(?=({_WORD}) +(?:(?:de|la|van|von|del|da|der) +){{0,3}}({_WORD})(?![\w@'’-]|\.\w))"
)
_LABEL = re.compile(
    r"(?:\b(?:full name|employee name|name|customer|contact|контакт|имя|клиент|сотрудник) *[:=]|\b(?:my name is|mr\.?|mrs\.?|ms\.?|dr\.?)) *$",
    re.IGNORECASE,
)
_HEADERS = {
    "PERSON": {
        "full name",
        "name",
        "first name",
        "last name",
        "given name",
        "surname",
        "employee name",
        "customer name",
        "фио",
        "ф и о",
        "имя",
        "фамилия",
        "отчество",
        "сотрудник",
        "полное имя",
    },
    "EMAIL": {"email", "e mail", "email address", "почта", "электронная почта"},
    "PHONE": {"phone", "phone number", "mobile", "телефон", "номер телефона"},
}


def pairs(text):
    for m in _PAIR.finditer(text):
        if len(m[2]) < 2 or not (m[1][0].isupper() and m[2][0].isupper()):
            continue
        if m[1].split("-")[0].casefold() in _GIVEN or _LABEL.search(
            text[max(0, m.start() - 48) : m.start()]
        ):
            yield m.start(1), m.end(2)


def plausible(kind, value):
    if kind == "PERSON":
        return (
            2 <= len(value) <= 100
            and 1 <= len(value.split()) <= 6
            and all(c.isalpha() or c in " .’'-" for c in value)
            and sum(c.isalpha() for c in value) >= 2
        )
    if kind == "PHONE":
        return (
            bool(re.fullmatch(r"[+()0-9 .-]{7,32}", value))
            and 7 <= sum(c.isdigit() for c in value) <= 15
        )
    return bool(re.fullmatch(r"[^\s@,;<>\[\]]+@[^\s@,;<>\[\]]+\.[a-zA-Z]{2,}", value))


def contacts(text):
    schema = {}
    delim = None
    for row in re.finditer(r"[^\r\n]+", text):
        line = row[0]
        sep = next((d for d in ("\t", ";", ",") if d in line), None)
        if sep is None:
            schema = {}
            continue
        fields = list(cells(line, sep))
        names = [
            re.sub(r"[._-]+", " ", line[a:b].casefold()).strip() for a, b in fields
        ]
        header = {
            i: k
            for i, n in enumerate(names)
            for k, labels in _HEADERS.items()
            if n in labels
        }
        if header:
            schema, delim, width, labels = header, sep, len(fields), names
            continue
        if not schema or sep != delim or len(fields) > width:
            schema = {}
            continue
        for i, kind in schema.items():
            if i >= len(fields):
                continue
            a, b = fields[i]
            value = line[a:b].strip()
            if labels[i] == "name" and " " not in value:
                continue
            if plausible(kind, value):
                start = row.start() + a + len(line[a:b]) - len(line[a:b].lstrip())
                yield start, start + len(value), kind
