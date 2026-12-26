"""Generate label forms and refine Russian entities with local morphology."""

import re
import sys
from functools import lru_cache
from pathlib import Path

_local = Path(__file__).resolve().parents[1] / ".deps"
if _local.is_dir() and str(_local) not in sys.path:
    sys.path.append(str(_local))

from pymorphy3 import MorphAnalyzer


@lru_cache(maxsize=1)
def _analyzer():
    return MorphAnalyzer()


@lru_cache(maxsize=4096)
def forms(word: str) -> frozenset[str]:
    if not re.fullmatch("[а-яё]+", word):
        return frozenset([word])
    parsed = _analyzer().parse(word)[0]
    pos = parsed.tag.POS
    if pos not in {"NOUN", "ADJF", "PRTF", "NPRO", "NUMR"}:
        return frozenset([word])
    # Unknown names should not acquire guessed endings. Token is a known
    # product label absent from this dictionary version.
    if not parsed.is_known and word != "токен":
        return frozenset([word])
    return frozenset({word, *(p.word for p in parsed.lexeme if p.tag.POS == pos)})


def is_command(word: str) -> bool:
    """Only inspect a potential initial imperative, without caching user text."""
    if not re.fullmatch("[А-ЯЁа-яё]{2,32}", word):
        return False
    parses = _analyzer().parse(word.lower())
    return (
        parses[0].is_known
        and "impr" in parses[0].tag
        and not any({"Name", "Surn"} & p.tag.grammemes for p in parses)
    )


def role_before_verb(word: str, following: str) -> bool:
    """A standalone job title acting as the subject of a sentence."""
    if word.lower() not in {
        "согласующий",
        "курьер",
        "менеджер",
        "оператор",
        "сотрудник",
        "заказчик",
        "поставщик",
        "руководитель",
    }:
        return False
    verb = re.match(r"[ \t]+([а-яё]{2,32})\b", following)
    if not verb:
        return False
    parsed = _analyzer().parse(verb[1])[0]
    return parsed.is_known and parsed.tag.POS == "VERB"


def person_span(text: str, start: int, end: int) -> tuple[int, int] | None:
    """Refine a model span only. Explicit labelled fields are handled separately."""
    value = text[start:end]
    # Slovnet sometimes appends the next CRM column label to a name.
    label = re.search(
        r"[ \t]*[\r\n]+[ \t]*(?:телефон|тел\.?|email|почта|адрес|номер заказа|номер договора)$",
        value,
        re.IGNORECASE,
    )
    if label and label.start() and re.match(r"[ \t]*[:=]", text[end:]):
        end = start + label.start()
        value = text[start:end]
    # The model can include a command in the same span as its addressee.
    prefix = re.match(r"([А-ЯЁа-яё]{2,32})[ \t]+(?=[А-ЯЁA-Z])", value)
    if prefix and is_command(prefix[1]):
        start += prefix.end()
        value = text[start:end]
    if role_before_verb(value, text[end : end + 48]):
        return None
    # Keep initials, hyphenated names and scripts outside the Russian dictionary.
    if not re.fullmatch(r"[А-ЯЁа-яё]{1,32}(?:[ \t]+[А-ЯЁа-яё]{1,32}){0,3}", value):
        return start, end
    tags = []
    for word in value.split():
        parses = _analyzer().parse(word.lower())
        if not parses[0].is_known or any(
            {"Name", "Surn", "Patr"} & p.tag.grammemes for p in parses
        ):
            return start, end
        tags.append(parses[0].tag.POS)
    # Reject only phrases with positive grammatical evidence of ordinary speech.
    if tags[0] in {"PRCL", "CONJ", "PREP", "NPRO", "INTJ"}:
        return None
    if len(tags) > 1 and (
        tags[0] in {"ADVB", "VERB", "INFN", "PRED", "NUMR"}
        or (tags[0] == "ADJF" and tags[-1] in {"NOUN", "INTJ"})
    ):
        return None
    return start, end


def name_pairs(text: str, *, context=None):
    """Require a known given name and an agreeing surname. Context is cell-local."""
    gap = r" +" if context else r"[ \t]+"
    for match in re.finditer(
        rf"(?<![\w-])(?=([А-ЯЁ][а-яё]{{1,31}}){gap}([А-ЯЁ][а-яё]{{1,31}})(?![\w-]))",
        text,
    ):
        start, end = match.start(1), match.end(2)
        parses = _analyzer().parse(match[1].lower())
        given = parses[0]
        if not given.is_known or "Name" not in given.tag or given.score < 0.7:
            if not context or not context(start, end):
                continue
            # A role or a human action resolves ambiguous names such as Роман.
            given = next((p for p in parses if p.is_known and "Name" in p.tag), None)
            if given is None:
                continue
        if any(
            s.is_known
            and "Surn" in s.tag
            and (s.tag.case, s.tag.gender, s.tag.number)
            == (given.tag.case, given.tag.gender, given.tag.number)
            for s in _analyzer().parse(match[2].lower())
        ):
            yield start, end


def count_predicate(word: str, following: str) -> bool:
    """A short passive participle introducing a numeric tally."""
    if not re.fullmatch(r"[А-ЯЁ][а-яё]{2,31}", word) or not re.match(
        r"[ \t]+\d+[ \t]+[а-яё]", following
    ):
        return False
    parses = _analyzer().parse(word.lower())
    return all(p.is_known and "PRTS" in p.tag and "neut" in p.tag for p in parses)


def full_names(text: str):
    """Three agreeing, dictionary-confirmed components in either common order."""
    word = r"([А-ЯЁ][а-яё]{1,31})"
    pattern = rf"(?<![\w-])(?={word}[ \t]+{word}[ \t]+{word}(?![\w-]))"
    roles = {}
    for m in re.finditer(pattern, text):
        parts = []
        for value in m.groups():
            if value in roles:
                parts.append(roles[value])
                continue
            tags = {}
            for p in _analyzer().parse(value.lower()):
                if p.is_known and p.tag.number == "sing":
                    for role in p.tag.grammemes & {"Surn", "Name", "Patr"}:
                        tags.setdefault(role, set()).add((p.tag.gender, p.tag.case))
            roles[value] = tags
            parts.append(tags)
        for a, b, c in (("Surn", "Name", "Patr"), ("Name", "Patr", "Surn")):
            if parts[0].get(a, set()) & parts[1].get(b, set()) & parts[2].get(c, set()):
                yield m.start(1), m.end(3)
                break
